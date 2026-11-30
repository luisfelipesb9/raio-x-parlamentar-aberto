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
import io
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
_log = logging.getLogger(__name__)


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
    """PF: CPF mascarado como veio (um CPF inteiro é mascarado aqui); PJ: CNPJ de 14 posições;
    estrangeiro e qualquer outra coisa: None."""
    s = re.sub(r"[.\-/\s]", "", doc or "")
    if tipo == "2" and re.fullmatch(r"[\d*]{11}", s) and s.strip("*"):
        return f"***{s[3:9]}**" if s.isdigit() else s
    if tipo == "1":
        return normalizar_cnpj(s)
    return None


class ProvedorReceitaMensal:
    """`ProvedorCnpj` em massa sobre os arquivos mensais da Receita (ver o docstring do módulo).

    `diretorio`: base dos zips; os de uma competência ficam em `<diretorio>/<AAAA-MM>/`. Zip já
    completo ali não é baixado de novo. `competencia`: a pedida ou, se None, a mais recente que
    estiver no disco ou responder (mês atual e até 3 anteriores). `baixar=False`: nunca usa a rede
    (zip ausente é erro). `apagar_zips=True` remove cada zip depois de lido (padrão: o usuário
    apaga). `raw_dir`: pasta dos brutos do projeto (padrão `$RAIO_X_RAW` ou `data/raw`).
    """

    em_massa = True
    fonte_fato = FONTE

    def __init__(self, diretorio: str | Path, competencia: str | None = None,
                 base_url: str | None = None, client: httpx.Client | None = None,
                 baixar: bool = True, apagar_zips: bool = False, raw_dir: str | Path | None = None,
                 particoes: Sequence[int] = tuple(range(10)), pausa: float = 2.0,
                 max_tentativas: int = 5, espera_base: float = 2.0,
                 dormir: Callable[[float], None] = time.sleep,
                 max_linhas_tortas: int = _MAX_TORTAS, hoje: date | None = None):
        if competencia is not None and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", competencia):
            raise ValueError(f"competência deve ser AAAA-MM, recebi {competencia!r}")
        self.diretorio = Path(diretorio)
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
                for cols in csv.reader(texto, delimiter=";", quotechar='"'):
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
            fatos.append(Fact(
                tipo="empresa", chave=cnpj, fonte=FONTE, id_oficial=cnpj, url=URL_FONTE,
                atributos={
                    "razao_social": razao.get(cnpj[:8], ""),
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

    # ---------- buscar ----------

    def _pedidos(self, cnpjs: Iterable[str]) -> list[str]:
        vistos: dict[str, None] = {}
        for c in cnpjs:
            if (n := normalizar_cnpj(c)) is not None:
                vistos[n] = None
        return list(vistos)

    def buscar(self, cnpjs: Sequence[str], reusar_raw: bool) -> ResultadoCnpj:
        pedidos = self._pedidos(cnpjs)
        competencia = self.competencia or self._competencias_recentes_()[0]
        self.competencia_usada = competencia
        self._tortas = 0
        pasta = self._pasta_zips(competencia)
        for nome in self._nomes_zip():
            if not (pasta / nome).is_file():
                raise FileNotFoundError(
                    f"zip da Receita ausente: {competencia}/{nome} (rode sem --receita-sem-baixar "
                    f"ou coloque o arquivo em {pasta})")
            if not zipfile.is_zipfile(pasta / nome):
                raise RuntimeError(f"zip da Receita corrompido ou incompleto: {competencia}/{nome}")
        dados = self._filtrar(pasta, set(pedidos), {c[:8] for c in pedidos})
        fatos = self._fatos(dados, pedidos, competencia)
        achados = {f.chave for f in fatos if f.tipo == "empresa"}
        return ResultadoCnpj(
            fatos=fatos, nao_encontrados=[c for c in pedidos if c not in achados],
            relatorio={"competencia": competencia, "cnpjs_pedidos": len(pedidos),
                       "zips_lidos": len(self._nomes_zip()), "linhas_tortas": self._tortas,
                       "reusado_do_disco": False})

    def _competencias_recentes_(self) -> list[str]:
        return _competencias_recentes(self.hoje)
