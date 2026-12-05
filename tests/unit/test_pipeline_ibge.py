"""Passo `ibge` do pipeline: população por município, sem deputado e sem rede (fetch dublê)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import httpx
import pytest

from ingest.pipeline import ORDEM, Opcoes, Pipeline, opcoes_da_cli
from repo.store import Store
from sources.base import Source
from sources.ibge.source import ANO_PADRAO, IbgeSource

FIX = Path(__file__).parent / "fixtures" / "ibge_agregados_populacao_amostra.json"


class IbgeFalsa(IbgeSource):
    """A fonte real, só sem rede: `fetch` devolve a fixture e registra o que recebeu."""

    chamadas: ClassVar[list[dict]] = []
    agregado: ClassVar[list] = []
    erro: ClassVar[Exception | None] = None

    def __init__(self):
        super().__init__(client=object())

    def fetch(self, ano: int = ANO_PADRAO, reusar_raw: bool = False) -> dict:
        self.chamadas.append({"ano": ano, "reusar_raw": reusar_raw})
        if self.erro:
            raise self.erro
        return {"ano": ano, "agregado": self.agregado}


@pytest.fixture(autouse=True)
def _dubles():
    IbgeFalsa.chamadas = []
    IbgeFalsa.erro = None
    IbgeFalsa.agregado = json.loads(FIX.read_text(encoding="utf-8"))


def _rodar(store: Store | None = None, **kw):
    store = store or Store(":memory:")
    rel = Pipeline(store, Opcoes(fontes=("ibge",), ano_populacao=2026, **kw),
                   registry={"ibge": IbgeFalsa}, log=lambda _: None).executar()
    return store, rel


def test_ibge_esta_na_ordem_de_execucao_e_na_cli():
    assert "ibge" in ORDEM
    o, _ = opcoes_da_cli(["--fontes", "camara,ibge", "--ano-populacao", "2025"])
    assert o.fontes == ("camara", "ibge") and o.ano_populacao == 2025
    assert opcoes_da_cli(["--fontes", "ibge"])[0].ano_populacao == ANO_PADRAO


def test_passo_grava_a_populacao_e_relata():
    store, rel = _rodar()
    fatos = store.facts_by_tipo("populacao_municipio")
    assert sorted(f.chave for f in fatos) == ["2026:3100104", "2026:3100203", "2026:3200102",
                                              "2026:3500105"]
    assert rel["ibge"] == {"ano": 2026, "municipios": 4, "populacao_total": 326542}


def test_ano_e_reusar_raw_chegam_ao_fetch():
    _rodar(reusar_raw=True)
    assert IbgeFalsa.chamadas == [{"ano": 2026, "reusar_raw": True}]


def test_com_uf_so_grava_os_municipios_da_uf():
    store, rel = _rodar(uf="mg")
    assert {f.atributos["uf"] for f in store.facts_by_tipo("populacao_municipio")} == {"MG"}
    assert rel["ibge"]["municipios"] == 2


def test_repetir_a_rodada_nao_duplica_e_tira_o_que_sumiu():
    store, _ = _rodar()
    IbgeFalsa.agregado[0]["resultados"][0]["series"] = IbgeFalsa.agregado[0]["resultados"][0][
        "series"][:2]  # só A e B
    _rodar(store)
    assert sorted(f.chave for f in store.facts_by_tipo("populacao_municipio")) == [
        "2026:3100104", "2026:3100203"]


def test_outro_ano_nao_apaga_o_ano_ja_gravado():
    store, _ = _rodar()
    IbgeFalsa.agregado[0]["resultados"][0]["series"] = [
        s for s in IbgeFalsa.agregado[0]["resultados"][0]["series"]
        if "2025" in s["serie"]]
    Pipeline(store, Opcoes(fontes=("ibge",), ano_populacao=2025), registry={"ibge": IbgeFalsa},
             log=lambda _: None).executar()
    chaves = {f.chave for f in store.facts_by_tipo("populacao_municipio")}
    assert "2025:3100708" in chaves and "2026:3100104" in chaves


# ---------- IBGE indisponível não derruba a rodada ----------

def _403() -> httpx.HTTPStatusError:
    req = httpx.Request("GET", "https://servicodados.ibge.gov.br/api/v3/agregados/6579")
    return httpx.HTTPStatusError("403 Forbidden", request=req, response=httpx.Response(403, request=req))


@pytest.mark.parametrize("erro, trecho", [
    (_403(), "403"),
    (ValueError("IBGE: resposta com só 12 municípios (mínimo 5000); provavelmente cortada"),
     "resposta com só 12 municípios"),
    (httpx.ConnectTimeout("lento"), "lento"),
])
def test_falha_do_ibge_vira_aviso_e_relatorio_e_a_rodada_segue(erro, trecho):
    store, _ = _rodar()  # população do ano anterior da rodada já gravada
    antes = sorted(f.chave for f in store.facts_by_tipo("populacao_municipio"))
    IbgeFalsa.erro = erro
    avisos: list[str] = []
    rel = Pipeline(store, Opcoes(fontes=("ibge",), ano_populacao=2026), registry={"ibge": IbgeFalsa},
                   log=avisos.append).executar()
    assert trecho in rel["ibge"]["indisponivel"]
    assert set(rel["ibge"]) == {"indisponivel"}
    assert "escopo_deputados" in rel  # o fim da rodada (ligação de CNPJ e relatório) não foi pulado
    assert any("ATENÇÃO" in a and "IBGE" in a for a in avisos)
    assert sorted(f.chave for f in store.facts_by_tipo("populacao_municipio")) == antes  # mantém


def test_falha_do_ibge_nao_pula_a_ligacao_de_cnpj_do_fim_da_rodada():
    class OutraFalsa(Source):
        nome = "outra"

        def fetch(self):
            return {}

        def normalize(self, raw):
            return []

    IbgeFalsa.erro = _403()
    rel = Pipeline(Store(":memory:"), Opcoes(fontes=("ibge", "rfb")),
                   registry={"ibge": IbgeFalsa, "rfb": OutraFalsa}, log=lambda _: None).executar()
    assert "indisponivel" in rel["ibge"] and rel["rfb"] == {"consultados": 0}
    assert "links_cnpj" in rel


def test_erro_de_programacao_nao_e_engolido():
    IbgeFalsa.erro = KeyError("bug")
    with pytest.raises(KeyError):
        _rodar()
