"""Passo `ibge` do pipeline: população por município, sem deputado e sem rede (fetch dublê)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import pytest

from ingest.pipeline import ORDEM, Opcoes, Pipeline, opcoes_da_cli
from repo.store import Store
from sources.ibge.source import ANO_PADRAO, IbgeSource

FIX = Path(__file__).parent / "fixtures" / "ibge_agregados_populacao_amostra.json"


class IbgeFalsa(IbgeSource):
    """A fonte real, só sem rede: `fetch` devolve a fixture e registra o que recebeu."""

    chamadas: ClassVar[list[dict]] = []
    agregado: ClassVar[list] = []

    def __init__(self):
        super().__init__(client=object())

    def fetch(self, ano: int = ANO_PADRAO, reusar_raw: bool = False) -> dict:
        self.chamadas.append({"ano": ano, "reusar_raw": reusar_raw})
        return {"ano": ano, "agregado": self.agregado}


@pytest.fixture(autouse=True)
def _dubles():
    IbgeFalsa.chamadas = []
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
