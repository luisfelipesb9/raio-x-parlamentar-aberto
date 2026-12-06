"""RFB em massa: cadastro aberto de CNPJ da Receita (arquivos mensais), filtrado em streaming.

Alternativa à BrasilAPI (`sources/rfb/source.py`) para listas grandes: em vez de uma consulta por
CNPJ, lê os zips mensais da Receita (Empresas0-9, Estabelecimentos0-9, Socios0-9, mais
Qualificacoes e Municipios) e guarda só as linhas dos CNPJs pedidos e só as colunas necessárias.
Devolve os MESMOS tipos de fato da BrasilAPI (`empresa` e `socio`).

Cada zip tem UM csv, sem cabeçalho, separador `;`, tudo entre aspas e codificação latin-1. A leitura
é em streaming (`ZipFile.open` + `csv`): o arquivo nunca é descompactado em disco nem carregado
inteiro na memória (os zips de estabelecimentos têm ~360 MB cada, ~2 GB de csv).

O filtrado fica em `<raw>/rfb/receita/<competencia>/{empresas,estabelecimentos,socios}.jsonl` com
um `manifest.json` (competência, nome, tamanho e sha256 de cada zip lido, contagens). Com
`reusar_raw`, um conjunto de CNPJs já coberto por esse manifesto é montado do disco sem reler zip.
(`Fact` não tem campo de hash: a proveniência do bruto é o `manifest.json` desta pasta.)

Servidor lento e instável: download sequencial, com retomada por `Range` (`.part`), retry com espera
(respeita `Retry-After`) e pausa entre arquivos. O endereço base (que inclui o token público do
compartilhamento) vem da configuração `RFB_CNPJ_BASE_URL`; ele nunca é gravado nem aparece em
mensagem de erro.

LGPD: só ficam razão social, situação, CNAE, município, UF, abertura e o quadro societário (nome,
tipo, qualificação, entrada). Não se grava endereço, telefone, e-mail, faixa etária nem CPF/nome do
representante legal. O CPF de sócio já vem mascarado pela Receita (`***581507**`) e, se algum vier
inteiro, é mascarado antes de gravar.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from contracts import Fact
from contracts.cnpj import normalizar_cnpj
from sources import manifest as manifesto_bruto
from sources.rfb.resultado import ResultadoCnpj
from sources.rfb.source import _nome_norm

FONTE = "receita_dados_abertos_cnpj"
URL_FONTE = ("https://www.gov.br/receitafederal/pt-br/assuntos/orientacao-tributaria/cadastros/"
             "consultas/dados-publicos-cnpj")
VAR_BASE_URL = "RFB_CNPJ_BASE_URL"
SITUACAO = {"1": "NULA", "2": "ATIVA", "3": "SUSPENSA", "4": "INAPTA", "8": "BAIXADA"}
TIPO_SOCIO = {"1": "PJ", "2": "PF", "3": "estrangeiro"}
_COLUNAS = {"empresas": 7, "estabelecimentos": 30, "socios": 11, "dominio": 2}
_MAX_TORTAS = 1000
_ESPERA_MAX = 60.0
_VERSAO_RAW = 1
_TABELAS = ("empresas", "estabelecimentos", "socios")
_log = logging.getLogger(__name__)


def diretorio_padrao() -> Path:
    """Base padrão dos zips: `receita/` ao lado da pasta dos brutos (`$RAIO_X_RAW` ou data/raw, ou
    seja, `data/receita`). Fica fora de `raw/` de propósito: são gigabytes que o manifesto do bruto
    (hash de tudo sob `raw/<fonte>/`) não deve varrer."""
    return manifesto_bruto.raw_dir_padrao().parent / "receita"


def _competencias_recentes(hoje: date, n: int = 4) -> list[str]:
    """AAAA-MM do mês de `hoje` e dos `n-1` anteriores, do mais recente ao mais antigo."""
    ano, mes = hoje.year, hoje.month
    saida = []
    for _ in range(n):
        saida.append(f"{ano:04d}-{mes:02d}")
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
    return saida


def _iso(aaaammdd: str) -> str | None:
    """'20100315' -> '2010-03-15'; '00000000', vazio ou data impossível -> None."""
    s = aaaammdd.strip()
    if not re.fullmatch(r"\d{8}", s) or s == "00000000":
        return None
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:])).isoformat()
    except ValueError:
        return None


def _cod(codigo: str) -> str:
    """Código de domínio sem zeros à esquerda ('05' e '5' são o mesmo código)."""
    return codigo.strip().lstrip("0") or "0"


def _documento_socio(tipo: str, doc: str) -> str | None:
    """PF: CPF sempre no formato `***NNNNNN**` (os 6 dígitos do meio; um CPF inteiro é mascarado
    aqui); PJ: CNPJ de 14 posições; estrangeiro e qualquer outra coisa: None."""
    s = re.sub(r"[.\-/\s]", "", doc or "")
    if tipo == "2" and re.fullmatch(r"[\d*]{11}", s) and s[3:9].isdigit():
        return f"***{s[3:9]}**"  # sempre só os 6 dígitos do meio, venha mascarado ou inteiro
    if tipo == "1":
        return normalizar_cnpj(s)
    return None


class ZipNaoPublicado(FileNotFoundError):
    """O servidor não tem o arquivo da competência (404): ela pode estar publicada pela metade."""


def _sem_nul(linhas: Iterable[str]) -> Iterator[str]:
    """Linhas do csv sem BOM no início (UTF-8 lido como latin-1 vira `ï»¿`) e sem NUL."""
    primeira = True
    for ln in linhas:
        if primeira:
            ln = ln.removeprefix("\ufeff").removeprefix("\u00ef\u00bb\u00bf")
            primeira = False
        yield ln.replace("\x00", "") if "\x00" in ln else ln


class ProvedorReceitaMensal:
    """`ProvedorCnpj` em massa sobre os arquivos mensais da Receita (ver o docstring do módulo).

    `diretorio`: base dos zips; os de uma competência ficam em `<diretorio>/<AAAA-MM>/`. Zip já
    completo ali não é baixado de novo. `competencia`: a pedida ou, se None, a mais recente que
    estiver no disco ou responder (mês atual e até 3 anteriores). `baixar=False`: nunca usa a rede
    (zip ausente é erro). `apagar_zips=True` remove cada zip depois de lido (padrão: o usuário
    apaga). `raw_dir`: pasta dos brutos do projeto (padrão `$RAIO_X_RAW` ou `data/raw`).
    """

    em_massa = True
    fonte_fato: str | None = FONTE

    def __init__(self, diretorio: str | Path | None = None, competencia: str | None = None,
                 base_url: str | None = None, client: httpx.Client | None = None,
                 baixar: bool = True, apagar_zips: bool = False, raw_dir: str | Path | None = None,
                 particoes: Sequence[int] = tuple(range(10)), pausa: float = 2.0,
                 max_tentativas: int = 5, espera_base: float = 2.0,
                 dormir: Callable[[float], None] = time.sleep,
                 max_linhas_tortas: int = _MAX_TORTAS, hoje: date | None = None,
                 log: Callable[[str], None] | None = None):
        if competencia is not None and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", competencia):
            raise ValueError(f"competência deve ser AAAA-MM, recebi {competencia!r}")
        self.diretorio = Path(diretorio) if diretorio else diretorio_padrao()
        self.competencia = competencia
        self.base_url = (base_url or os.environ.get(VAR_BASE_URL) or "").rstrip("/") or None
        self.client = client
        self.baixar = baixar
        self.apagar_zips = apagar_zips
        self.raw_dir = Path(raw_dir) if raw_dir else manifesto_bruto.raw_dir_padrao()
        self.particoes = tuple(particoes)
        self.pausa, self.max_tentativas, self.espera_base = pausa, max_tentativas, espera_base
        self._dormir = dormir
        self.max_linhas_tortas = max_linhas_tortas
        self.hoje = hoje or datetime.now(UTC).date()
        self.competencia_usada: str | None = None
        self._tortas = 0
        self._baixou = False
        self._zips: dict[str, dict[str, Any]] = {}
        self._anteriores: dict[str, dict[str, Any]] = {}
        self._sem_razao = 0
        self.log = log or _log.info
        for nome in ("httpx", "httpcore"):  # o log deles traz a URL, e a URL traz o token
            logging.getLogger(nome).setLevel(logging.WARNING)

    # ---------- nomes ----------

    def _nomes_zip(self) -> list[str]:
        return ([f"{base}{i}.zip" for base in ("Empresas", "Estabelecimentos", "Socios")
                 for i in self.particoes] + ["Qualificacoes.zip", "Municipios.zip"])

    def _pasta_zips(self, competencia: str) -> Path:
        return self.diretorio / competencia

    # ---------- leitura em streaming ----------

    def _linhas(self, caminho: Path, tipo: str) -> Iterator[list[str]]:
        """Linhas do ÚNICO csv do zip, uma a uma. Linha com número errado de colunas é contada e
        pulada; passando de `max_linhas_tortas`, a rodada aborta (arquivo no layout errado)."""
        esperado = _COLUNAS[tipo]
        with zipfile.ZipFile(caminho) as z:
            entradas = [i for i in z.infolist() if not i.is_dir()]
            if len(entradas) != 1:
                raise RuntimeError(f"{caminho.name}: esperava um csv só, achei {len(entradas)}")
            with z.open(entradas[0]) as bruto:
                texto = io.TextIOWrapper(bruto, encoding="latin-1", newline="")
                for cols in csv.reader(_sem_nul(texto), delimiter=";", quotechar='"'):
                    if not cols:
                        continue
                    if len(cols) != esperado:
                        self._tortas += 1
                        if self._tortas > self.max_linhas_tortas:
                            raise RuntimeError(
                                f"{caminho.name}: mais de {self.max_linhas_tortas} linhas com "
                                f"número de colunas diferente de {esperado}; layout mudou?")
                        _log.warning("receita: %s com %d colunas (esperava %d); linha ignorada",
                                     caminho.name, len(cols), esperado)
                        continue
                    yield cols

    def _dominio(self, caminho: Path) -> dict[str, str]:
        return {_cod(c[0]): c[1].strip() for c in self._linhas(caminho, "dominio")}

    def _filtrar(self, pasta: Path, completos: set[str], basicos: set[str]) -> dict[str, Any]:
        """Lê todos os zips de `pasta` uma vez e devolve as linhas pedidas, só com as colunas
        necessárias e com qualificação e município já traduzidos."""
        qualificacao = self._dominio(pasta / "Qualificacoes.zip")
        municipio = self._dominio(pasta / "Municipios.zip")
        empresas: list[dict] = []
        estabs: list[dict] = []
        socios: list[dict] = []
        for i in self.particoes:
            for c in self._linhas(pasta / f"Empresas{i}.zip", "empresas"):
                if c[0].strip().upper() in basicos:
                    empresas.append({"basico": c[0].strip().upper(), "razao_social": c[1].strip()})
        for i in self.particoes:
            for c in self._linhas(pasta / f"Estabelecimentos{i}.zip", "estabelecimentos"):
                cnpj = (c[0] + c[1] + c[2]).strip().upper()
                if cnpj in completos:
                    estabs.append({
                        "cnpj": cnpj, "matriz": c[3].strip() == "1",
                        "nome_fantasia": c[4].strip() or None,
                        "situacao": c[5].strip().lstrip("0") or c[5].strip(),
                        "abertura": c[10].strip(), "cnae": c[11].strip(), "uf": c[19].strip() or None,
                        "municipio_nome": municipio.get(_cod(c[20]))})
        for i in self.particoes:
            for c in self._linhas(pasta / f"Socios{i}.zip", "socios"):
                if c[0].strip().upper() in basicos:
                    cod = c[4].strip()
                    socios.append({
                        "basico": c[0].strip().upper(), "tipo": c[1].strip(),
                        "nome": re.sub(r"\s+", " ", c[2]).strip(),
                        "documento": _documento_socio(c[1].strip(), c[3]),
                        "qualificacao": qualificacao.get(_cod(cod), cod),
                        "entrada": _iso(c[5])})
        return {"empresas": empresas, "estabelecimentos": estabs, "socios": socios}

    # ---------- fatos ----------

    def _fatos(self, dados: dict[str, Any], pedidos: Sequence[str], competencia: str) -> list[Fact]:
        razao = {e["basico"]: e["razao_social"] for e in dados["empresas"]}
        estab = {e["cnpj"]: e for e in dados["estabelecimentos"]}
        socios_por_basico: dict[str, list[dict]] = {}
        for s in dados["socios"]:
            socios_por_basico.setdefault(s["basico"], []).append(s)
        fatos: list[Fact] = []
        for cnpj in pedidos:
            e = estab.get(cnpj)
            if e is None:
                continue
            cnae = re.sub(r"\D", "", e["cnae"])
            if not razao.get(cnpj[:8]):
                self._sem_razao += 1
            fatos.append(Fact(
                tipo="empresa", chave=cnpj, fonte=FONTE, id_oficial=cnpj, url=URL_FONTE,
                atributos={
                    "razao_social": razao.get(cnpj[:8]) or None,  # ausente: None, não se inventa
                    "situacao": SITUACAO.get(e["situacao"]), "cnae": cnae.zfill(7) if cnae else None,
                    "municipio_ibge": None,  # os arquivos trazem código TOM/SIAFI, não IBGE
                    "municipio_nome": e["municipio_nome"], "nome_fantasia": e["nome_fantasia"],
                    "uf": e["uf"], "abertura": _iso(e["abertura"]), "matriz": e["matriz"],
                    "competencia": competencia}))
            vistos: Counter[str] = Counter()
            for s in socios_por_basico.get(cnpj[:8], []):
                if not s["nome"]:
                    continue
                base = f"{cnpj}:{_nome_norm(s['nome'])}"
                vistos[base] += 1
                fatos.append(Fact(
                    tipo="socio", chave=base if vistos[base] == 1 else f"{base}#{vistos[base]}",
                    fonte=FONTE, id_oficial=cnpj, url=URL_FONTE,
                    atributos={"cnpj": cnpj, "nome": s["nome"], "cpf_cnpj": s["documento"],
                               "qualificacao": s["qualificacao"],
                               "tipo_socio": TIPO_SOCIO.get(s["tipo"]), "entrada": s["entrada"]}))
        return fatos

    # ---------- download ----------

    def _espera(self, r: httpx.Response | None, tentativa: int) -> float:
        retry_after = r.headers.get("retry-after", "") if r is not None else ""
        if re.fullmatch(r"\d+(\.\d+)?", retry_after.strip()):
            return min(float(retry_after), _ESPERA_MAX)
        return min(self.espera_base * 2 ** (tentativa - 1), _ESPERA_MAX)

    def _http(self) -> httpx.Client:
        if self.client is None:
            self.client = httpx.Client(timeout=httpx.Timeout(60.0, read=120.0), follow_redirects=True)
        return self.client

    def _url(self, competencia: str, nome: str) -> str:
        if not self.base_url:
            raise RuntimeError(
                f"falta o endereço do cadastro aberto de CNPJ da Receita: defina {VAR_BASE_URL} "
                "(ou passe base_url); é o WebDAV público da Receita, com o token do compartilhamento")
        return f"{self.base_url}/{competencia}/{nome}"

    @staticmethod
    def _modo_de_gravacao(r: httpx.Response, inicio: int) -> tuple[str | None, int | None]:
        """("ab" anexa ao .part | "wb" recomeça | None descarta o .part, total esperado do arquivo).
        O Nextcloud da Receita responde 206 com o arquivo INTEIRO (`bytes 0-N/N+1`) a um `Range` com
        início K: anexar isso corromperia o zip, então o início do Content-Range decide."""
        if r.status_code == 206:
            m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", r.headers.get("content-range", "").strip())
            if m is None:
                return None, None
            total = int(m[3]) if m[3].isdigit() else None
            if int(m[1]) == inicio:
                return "ab", total
            return ("wb", total) if int(m[1]) == 0 else (None, total)
        tamanho = r.headers.get("content-length", "")
        sem_codificacao = not r.headers.get("content-encoding")
        return "wb", int(tamanho) if tamanho.isdigit() and sem_codificacao else None

    def _baixar_zip(self, competencia: str, nome: str, destino: Path) -> str:
        """Baixa `nome` para `destino` (via `.part`, com retomada por Range), conferindo tamanho e que o
        zip está íntegro antes de renomear; devolve o sha256, calculado durante o download. Nenhuma
        mensagem leva a URL (ela contém o token). O contador de falhas zera quando um ciclo avança."""
        url = self._url(competencia, nome)
        part = destino.with_name(destino.name + ".part")
        destino.parent.mkdir(parents=True, exist_ok=True)
        rotulo = f"{competencia}/{nome}"
        falhas = 0
        while True:
            inicio = part.stat().st_size if part.exists() else 0
            resposta: httpx.Response | None = None
            motivo = None  # só preenchido se o ciclo falhou
            progrediu = False
            try:
                with self._http().stream(
                        "GET", url, headers={"Range": f"bytes={inicio}-"} if inicio else {}) as r:
                    resposta = r
                    if r.status_code == 404:
                        raise ZipNaoPublicado(f"{rotulo} não existe no servidor da Receita (404)")
                    if r.status_code == 416:  # o .part já tem o arquivo inteiro (ou é lixo)
                        if zipfile.is_zipfile(part):
                            return self._finalizar(part, destino, None)
                        part.unlink(missing_ok=True)
                        motivo = "416 sobre um .part que não é zip"
                    elif r.status_code == 429 or r.status_code >= 500:
                        motivo = f"HTTP {r.status_code}"
                    elif r.status_code >= 400:
                        raise RuntimeError(f"{rotulo}: servidor da Receita respondeu {r.status_code}")
                    else:
                        modo, total = self._modo_de_gravacao(r, inicio)
                        if modo is None:
                            part.unlink(missing_ok=True)
                            motivo = "Content-Range que não bate com o que já foi baixado"
                        else:
                            h = hashlib.sha256()
                            if modo == "ab":
                                with part.open("rb") as antigo:
                                    while pedaco := antigo.read(1 << 20):
                                        h.update(pedaco)
                            with part.open(modo) as f:
                                for pedaco in r.iter_bytes():
                                    f.write(pedaco)
                                    h.update(pedaco)
                            tamanho = part.stat().st_size
                            progrediu = tamanho > inicio  # recomeçar do zero e chegar ao mesmo ponto não é avanço
                            if total is not None and tamanho < total:
                                motivo = f"veio {tamanho} de {total} bytes"
                            elif total is not None and tamanho > total:
                                part.unlink(missing_ok=True)
                                motivo, progrediu = f"veio {tamanho} bytes, esperava {total}", False
                            elif zipfile.is_zipfile(part):
                                return self._finalizar(part, destino, h.hexdigest())
                            else:
                                part.unlink(missing_ok=True)  # inteiro e não é zip: recomeça do zero
                                motivo, progrediu = "o arquivo recebido não é um zip", False
            except httpx.TransportError as e:
                motivo = f"sem resposta ({type(e).__name__})"
                progrediu = part.exists() and part.stat().st_size > inicio
            falhas = 1 if progrediu else falhas + 1
            if falhas >= self.max_tentativas:
                if "não é um zip" in motivo:
                    raise RuntimeError(f"zip da Receita corrompido ou incompleto: {rotulo} ({motivo})")
                raise RuntimeError(f"{rotulo}: não consegui baixar em {falhas} tentativas ({motivo})")
            self._dormir(self._espera(resposta if (resposta is not None and resposta.status_code in (
                429, 503)) else None, falhas))

    @staticmethod
    def _finalizar(part: Path, destino: Path, sha: str | None) -> str:
        sha = sha or manifesto_bruto.sha256_arquivo(part)
        os.replace(part, destino)
        return sha

    def _anotar_zip(self, caminho: Path, sha: str | None = None) -> None:
        """Registra nome, tamanho, mtime e sha256 do zip. Sem `sha` (zip que já estava no disco), reaproveita
        o do manifesto anterior se tamanho e mtime não mudaram; senão calcula."""
        st = caminho.stat()
        if sha is None:
            ant = self._anteriores.get(caminho.name, {})
            if ant.get("bytes") == st.st_size and ant.get("mtime_ns") == st.st_mtime_ns:
                sha = ant["sha256"]
            else:
                sha = manifesto_bruto.sha256_arquivo(caminho)
        self._zips[caminho.name] = {"arquivo": caminho.name, "bytes": st.st_size,
                                    "mtime_ns": st.st_mtime_ns, "sha256": sha}

    def _garantir_zip(self, competencia: str, nome: str, n: int = 0, de: int = 0) -> Path:
        """Caminho do zip íntegro: o do diretório, se completo; senão baixa (se permitido)."""
        destino = self._pasta_zips(competencia) / nome
        if destino.is_file():
            if zipfile.is_zipfile(destino):
                self._anotar_zip(destino)
                return destino
            if not self.baixar:
                raise RuntimeError(f"zip da Receita corrompido ou incompleto: {competencia}/{nome}")
            destino.unlink()
        elif not self.baixar:
            raise FileNotFoundError(
                f"zip da Receita ausente: {competencia}/{nome} (rode sem --receita-sem-baixar ou "
                f"coloque o arquivo em {destino.parent})")
        if self._baixou:
            self._dormir(self.pausa)  # servidor lento e instável: não martelar
        self.log(f"    receita: baixando {competencia}/{nome} ({n}/{de})")
        sha = self._baixar_zip(competencia, nome, destino)
        self._baixou = True
        self._anotar_zip(destino, sha)
        return destino

    def _completa_no_disco(self, competencia: str) -> bool:
        pasta = self._pasta_zips(competencia)
        return all((pasta / n).is_file() and zipfile.is_zipfile(pasta / n) for n in self._nomes_zip())

    def competencias_completas_no_disco(self) -> list[str]:
        """Competências (AAAA-MM, em ordem crescente) com todos os zips íntegros em `diretorio`. API pública
        usada pelo workflow `atualiza-dados` para saber o que guardar no cache; sem rede."""
        if not self.diretorio.is_dir():
            return []
        return sorted(d.name for d in self.diretorio.iterdir()
                      if d.is_dir() and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", d.name)
                      and self._completa_no_disco(d.name))

    def _responde(self, competencia: str) -> bool:
        """A competência existe no servidor? Pede o primeiro byte de Qualificacoes.zip."""
        try:
            with self._http().stream("GET", self._url(competencia, "Qualificacoes.zip"),
                                     headers={"Range": "bytes=0-0"}) as r:
                return r.status_code in (200, 206)
        except httpx.TransportError:
            return False

    def _candidatas(self) -> Iterator[str]:
        """Competências a tentar, da preferida à menos: a pedida; ou as completas no disco (sem rede)
        e depois as que respondem no servidor. É gerador para só sondar a rede se for preciso."""
        if self.competencia:
            yield self.competencia
            return
        recentes = _competencias_recentes(self.hoje)
        dadas: list[str] = []
        for c in recentes:
            if self._completa_no_disco(c):
                dadas.append(c)
                yield c
        if not self.baixar:
            if (ex := [c for c in recentes if c not in dadas and self._pasta_zips(c).is_dir()]):
                yield ex[0]  # o erro de zip ausente diz qual falta
            return
        for c in recentes:
            if c not in dadas and self._responde(c):
                yield c

    def verificar_pre_requisitos(self, reusar_raw: bool = False) -> None:
        """Falha cedo (antes de coletar qualquer fonte): com download ligado, sem `RFB_CNPJ_BASE_URL`
        e sem zips completos (nem filtrado reaproveitável com `reusar_raw`) não há como obter os dados."""
        if not self.baixar or self.base_url:
            return
        competencias = [self.competencia] if self.competencia else _competencias_recentes(self.hoje)
        if any(self._completa_no_disco(c) for c in competencias):
            return
        if reusar_raw and any((self._pasta_raw(c) / "manifest.json").is_file() for c in competencias):
            return
        raise RuntimeError(
            f"--rfb-fonte receita: defina {VAR_BASE_URL} (endereço do WebDAV público da Receita) ou "
            f"coloque os zips completos em {self.diretorio}/<AAAA-MM>/ (ou use --receita-sem-baixar com "
            "eles); sem isso não há de onde ler os dados, e a rodada falharia só no passo da Receita")

    # ---------- bruto filtrado (JSON Lines + manifesto) ----------

    def _pasta_raw(self, competencia: str) -> Path:
        return self.raw_dir / "rfb" / "receita" / competencia

    def _manifesto(self, competencia: str) -> dict[str, Any] | None:
        try:
            m = json.loads((self._pasta_raw(competencia) / "manifest.json").read_text("utf-8"))
            ok = (m["competencia"] == competencia and m["versao"] == _VERSAO_RAW
                  and m["particoes"] == list(self.particoes) and isinstance(m["cnpjs_pedidos"], list))
            return m if ok else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _ler_filtrado(self, competencia: str, pedidos: set[str]) -> dict[str, Any] | None:
        """O filtrado gravado de `competencia`, se existir, estiver íntegro, for do mesmo conjunto de
        partições e cobrir `pedidos`; senão None."""
        m = self._manifesto(competencia)
        if m is None or not pedidos <= set(m["cnpjs_pedidos"]):
            return None
        pasta = self._pasta_raw(competencia)
        try:
            return {k: [json.loads(ln) for ln in
                        (pasta / f"{k}.jsonl").read_text(encoding="utf-8").splitlines()]
                    for k in _TABELAS}
        except (OSError, ValueError):
            return None

    def _gravar_filtrado(self, competencia: str, dados: dict[str, Any], pedidos: set[str]) -> None:
        pasta = self._pasta_raw(competencia)
        pasta.mkdir(parents=True, exist_ok=True)
        for k in _TABELAS:
            tmp = pasta / f"{k}.jsonl.tmp"
            with tmp.open("w", encoding="utf-8") as f:
                for ln in dados[k]:
                    f.write(json.dumps(ln, ensure_ascii=False) + "\n")
            os.replace(tmp, pasta / f"{k}.jsonl")
        corpo = {
            "versao": _VERSAO_RAW, "competencia": competencia,
            "gerado_em": datetime.now(UTC).isoformat(), "particoes": list(self.particoes),
            "zips": [self._zips[n] for n in sorted(self._zips)],
            "contagens": {**{k: len(dados[k]) for k in _TABELAS}, "linhas_tortas": self._tortas},
            "cnpjs_pedidos": sorted(pedidos)}
        tmp = pasta / "manifest.json.tmp"
        tmp.write_text(json.dumps(corpo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, pasta / "manifest.json")
        for nome in [f"{k}.jsonl" for k in _TABELAS] + ["manifest.json"]:
            manifesto_bruto.registrar(self.raw_dir, "rfb", f"receita/{competencia}/{nome}")

    # ---------- buscar ----------

    def _resultado(self, dados: dict[str, Any], pedidos: list[str], competencia: str,
                   zips_lidos: int, do_disco: bool) -> ResultadoCnpj:
        self._sem_razao = 0
        fatos = self._fatos(dados, pedidos, competencia)
        achados = {f.chave for f in fatos if f.tipo == "empresa"}
        return ResultadoCnpj(
            fatos=fatos, nao_encontrados=[c for c in pedidos if c not in achados],
            relatorio={"competencia": competencia, "cnpjs_pedidos": len(pedidos),
                       "zips_lidos": zips_lidos, "linhas_tortas": self._tortas,
                       "empresas_sem_razao_social": self._sem_razao, "reusado_do_disco": do_disco})

    def buscar(self, cnpjs: Sequence[str], reusar_raw: bool) -> ResultadoCnpj:
        """`empresa` e `socio` dos CNPJs (14 posições, numérico ou alfanumérico, com ou sem
        máscara; inválido de forma é ignorado). Com `reusar_raw`, um filtrado já gravado que cobre
        o pedido é usado sem tocar nos zips; senão lê os zips (baixando o que faltar) e grava o
        filtrado da união do que já estava coberto com o pedido.

        Competência não pedida e publicada pela metade (404 num arquivo): como todos os zips são
        garantidos ANTES de ler qualquer um, recua para o mês anterior sem ter lido nada. Com a
        competência pedida, é erro claro."""
        pedidos = list(dict.fromkeys(n for c in cnpjs if (n := normalizar_cnpj(c)) is not None))
        conjunto = set(pedidos)
        self._tortas = 0
        self._baixou = False
        self._zips = {}
        if reusar_raw:
            for c in [self.competencia] if self.competencia else _competencias_recentes(self.hoje):
                if (dados := self._ler_filtrado(c, conjunto)) is not None:
                    self.competencia_usada = c
                    return self._resultado(dados, pedidos, c, 0, True)
        nomes = self._nomes_zip()
        competencia = None
        for c in self._candidatas():
            self._anteriores = {z["arquivo"]: z for z in (self._manifesto(c) or {}).get("zips", [])}
            try:
                for n, nome in enumerate(nomes, 1):
                    self._garantir_zip(c, nome, n, len(nomes))
            except ZipNaoPublicado:
                if self.competencia:
                    raise
                self.log(f"    receita: {c} está publicada pela metade; recuando para o mês anterior")
                self._zips, self._baixou = {}, False
                continue
            competencia = c
            break
        if competencia is None:
            tentadas = ", ".join(_competencias_recentes(self.hoje))
            if not self.baixar:
                raise FileNotFoundError(f"nenhuma competência de {tentadas} em {self.diretorio} e a "
                                        "rede está desligada (--receita-sem-baixar)")
            raise RuntimeError("nenhuma competência respondeu completa no servidor da Receita (tentei "
                               f"{tentadas}); informe --receita-competencia AAAA-MM")
        self.competencia_usada = competencia
        pasta = self._pasta_zips(competencia)
        todos = conjunto | set((self._manifesto(competencia) or {}).get("cnpjs_pedidos", []))
        self.log(f"    receita: lendo {len(nomes)} zips de {competencia} para {len(todos)} CNPJs")
        dados = self._filtrar(pasta, todos, {c[:8] for c in todos})
        self._gravar_filtrado(competencia, dados, todos)
        if self.apagar_zips:
            for nome in nomes:
                (pasta / nome).unlink(missing_ok=True)
        return self._resultado(dados, pedidos, competencia, len(nomes), False)
