"""IBGE: população residente estimada por município (API de agregados, SIDRA tabela 6579).

Uma única requisição traz todos os municípios:
GET https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/{ano}/variaveis/9324?localidades=N6[all]
(tabela 6579 "Estimativas de População", variável 9324 "População residente estimada", nível N6 =
município). Formato conferido em 2026-12-05: lista com um objeto de `resultados[0].series`, cada
item `{"localidade": {"id": "<código IBGE de 7 dígitos>", "nome": "<Município - UF>"},
"serie": {"<ano>": "<pessoas>"}}`. Valor ausente vem como texto: `...` (não disponível), `-` (zero
absoluto) ou `X` (omitido); nenhum deles vira fato (falta de dado não é população zero).

O que NÃO é: a estimativa é calculada pelo IBGE para 1º de julho do ano; não é o Censo (2022, tabelas
4714/9514). Serve de denominador para "emendas por habitante" (R07, ADR-012), com a ressalva de que o
ano da população pode diferir do ano da emenda. Termos de uso da API: ver DATA_LICENSES.md.
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from contracts import Fact
from sources.base import Source

BASE = "https://servicodados.ibge.gov.br/api/v3/agregados/6579"
VARIAVEL = "9324"
FONTE = "ibge_agregados_populacao"
ANO_PADRAO = 2026  # última estimativa publicada na consulta de 2026-12-05
_CODIGO = re.compile(r"\d{7}")
_UF = re.compile(r"(.+) - ([A-Z]{2})")
_ESPERA_MAX = 60.0


def _populacao(valor: Any) -> int | None:
    """Pessoas como int; `...`, `-`, `X`, vazio, zero ou lixo viram None (sem dado)."""
    texto = str(valor if valor is not None else "").strip()
    if not texto.isascii() or not texto.isdigit():
        return None
    n = int(texto)
    return n if n > 0 else None


def _series(agregado: Any) -> list[dict] | None:
    """`resultados[0].series` da variável 9324, ou None se a resposta não tem essa forma."""
    try:
        [variavel] = [v for v in agregado if v.get("id") == VARIAVEL]
        series = variavel["resultados"][0]["series"]
    except (TypeError, AttributeError, ValueError, KeyError, IndexError):
        return None
    return series if isinstance(series, list) else None


class IbgeSource(Source):
    nome = "ibge"
    fontes_fato = (FONTE,)

    def __init__(self, client: httpx.Client | None = None, max_tentativas: int = 5,
                 espera_base: float = 2.0, dormir: Callable[[float], None] = time.sleep,
                 min_municipios: int = 5000):
        self.client = client or httpx.Client(timeout=60, headers={"Accept": "application/json"})
        self.max_tentativas, self.espera_base, self._dormir = max_tentativas, espera_base, dormir
        self.min_municipios = min_municipios  # folga abaixo das 5.571 entradas N6 que a API devolveu em 2026-12-05; menos que isso é resposta cortada

    # ---------- fetch ----------

    def _espera(self, r: httpx.Response | None, tentativa: int) -> float:
        retry_after = r.headers.get("retry-after", "") if r is not None else ""
        if re.fullmatch(r"\d+(\.\d+)?", retry_after.strip()):
            return min(float(retry_after), _ESPERA_MAX)
        return min(self.espera_base * 2 ** (tentativa - 1), _ESPERA_MAX)

    def _baixar(self, ano: int) -> Any:
        """GET único de todos os municípios. 429, 5xx e erro de rede: tenta de novo com espera;
        outro 4xx é pedido errado e aborta na hora."""
        url = f"{BASE}/periodos/{ano}/variaveis/{VARIAVEL}"
        for tentativa in range(1, self.max_tentativas + 1):
            try:
                r = self.client.get(url, params={"localidades": "N6[all]"}, follow_redirects=True)
            except httpx.TransportError:
                if tentativa == self.max_tentativas:
                    raise
                self._dormir(self._espera(None, tentativa))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if tentativa == self.max_tentativas:
                    r.raise_for_status()
                self._dormir(self._espera(r, tentativa))
                continue
            r.raise_for_status()
            return r.json()
        raise AssertionError("inalcançável")  # pragma: no cover

    def _validar(self, agregado: Any, ano: int) -> None:
        series = _series(agregado)
        if series is None:
            raise ValueError(f"IBGE: resposta fora do formato esperado (variável {VARIAVEL} "
                             f"da tabela 6579, ano {ano})")
        if len(series) < self.min_municipios:
            raise ValueError(f"IBGE: resposta com só {len(series)} municípios (mínimo "
                             f"{self.min_municipios}); provavelmente cortada")

    def _ler_raw(self, arquivo: str, ano: int) -> Any | None:
        try:
            agregado = json.loads(self.raw_path(arquivo).read_text(encoding="utf-8"))
            self._validar(agregado, ano)
        except (OSError, ValueError):
            return None
        return agregado

    def fetch(self, ano: int = ANO_PADRAO, reusar_raw: bool = False) -> dict:
        """Baixa a população estimada de todos os municípios em UMA requisição, guarda a resposta
        intacta em data/raw/ibge/ibge_populacao_{ano}.json (com hash no manifesto) e devolve
        {"ano": ano, "agregado": <resposta da API>}. Com `reusar_raw`, usa o arquivo já gravado se
        estiver legível e completo; senão baixa de novo. Resposta fora do formato ou cortada é erro
        (e nada é gravado)."""
        arquivo = f"ibge_populacao_{ano}.json"
        if reusar_raw and (agregado := self._ler_raw(arquivo, ano)) is not None:
            return {"ano": ano, "agregado": agregado}
        agregado = self._baixar(ano)
        self._validar(agregado, ano)
        self.save_raw(arquivo, agregado)
        return {"ano": ano, "agregado": agregado}

    # ---------- normalize ----------

    def normalize(self, raw: dict) -> list[Fact]:
        """Um `populacao_municipio` por município com população válida no ano pedido. Código que
        não tem 7 dígitos e valor ausente (`...`, `-`, `X`, zero) ficam de fora."""
        ano = raw.get("ano")
        facts: list[Fact] = []
        for item in _series(raw.get("agregado") or []) or []:
            loc, serie = item.get("localidade") or {}, item.get("serie") or {}
            codigo = str(loc.get("id") or "")
            populacao = _populacao(serie.get(str(ano)))
            if not _CODIGO.fullmatch(codigo) or populacao is None:
                continue
            nome = str(loc.get("nome") or "").strip()
            m = _UF.fullmatch(nome)
            chave = f"{ano}:{codigo}"
            facts.append(Fact(
                tipo="populacao_municipio", chave=chave, fonte=FONTE, id_oficial=chave,
                url=f"{BASE}/periodos/{ano}/variaveis/{VARIAVEL}?localidades=N6[{codigo}]",
                atributos={"municipio_ibge": codigo, "nome": m[1] if m else nome,
                           "uf": m[2] if m else None, "ano": ano, "populacao": populacao}))
        return facts
