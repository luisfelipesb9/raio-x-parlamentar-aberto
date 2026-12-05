"""Pipeline: presença em eventos e frentes parlamentares (issue #24, ADR-014).

Sem rede: a fonte da Câmara é um dublê que devolve linhas no formato do bruto e registra o
pedido. O mapeamento arquivo -> fato está em `test_camara_lote*.py`; aqui se confere a
orquestração: opt-in, escopo, idempotência e relatório.
"""
from __future__ import annotations

from typing import ClassVar

import pytest

from contracts import Fact
from ingest.pipeline import Opcoes, Pipeline, opcoes_da_cli
from repo.store import Store
from sources.base import Source
from sources.camara.source import CamaraSource

JANELA = ("2025-01-01", "2025-03-31")


def _pres(evento: str, dep: str, data: str = "2025-03-10") -> dict:
    return {"idEvento": evento, "uriEvento": f"https://x/eventos/{evento}", "idDeputado": dep,
            "dataHoraInicio": f"{data}T10:00:00", "tipoEvento": "Reunião Deliberativa",
            "orgaos": ["CCJC"]}


def _frente(frente: str, dep: str, cargo: str = "Membro") -> dict:
    return {"id": frente, "uri": f"https://x/frentes/{frente}", "titulo": f"Frente {frente}",
            "deputado_id": dep, "cargo": cargo, "legislatura": 57}


class CamaraFalsa(Source):
    nome = "camara"
    chamadas: ClassVar[list[dict]] = []
    # o que a próxima chamada devolve (o teste troca para simular outra coleta)
    presencas: ClassVar[list[dict]] = []
    frentes: ClassVar[list[dict]] = []
    extra_presenca: ClassVar[dict] = {}  # acrescenta chaves a descartadas["presenca"]

    def fetch(self, legislatura=57, data_inicio="x", data_fim="y", max_votacoes=None):
        return {"deputados": [{"id": 1}, {"id": 2}, {"id": 3}]}

    def fetch_presenca_frentes(self, data_inicio, data_fim, legislatura=57, incluir_presenca=True,
                               incluir_frentes=True, deputado_ids=None, reusar_dumps=False):
        self.chamadas.append({"janela": (data_inicio, data_fim), "legislatura": legislatura,
                              "presenca": incluir_presenca, "frentes": incluir_frentes,
                              "deputado_ids": None if deputado_ids is None else sorted(deputado_ids),
                              "reusar_dumps": reusar_dumps})
        raw: dict = {"descartadas": {}}
        if incluir_presenca:
            raw["presencas"] = list(self.presencas)
            raw["descartadas"]["presenca"] = {"evento_nao_encerrado": 3, **self.extra_presenca}
        if incluir_frentes:
            raw["frentes"] = list(self.frentes)
            raw["descartadas"]["frente"] = {"linha_invalida": 1}
        return raw

    def normalize(self, raw):
        fatos = [Fact(tipo="deputado", chave=str(d["id"]), fonte="camara_api_v2",
                      id_oficial=str(d["id"]), url="u",
                      atributos={"nome": f"Dep {d['id']}", "uf": "MG" if d["id"] < 3 else "SP",
                                 "partido": "X"}) for d in raw.get("deputados", [])]
        return fatos + CamaraSource(client=object()).normalize(
            {k: v for k, v in raw.items() if k in ("presencas", "frentes")})


@pytest.fixture(autouse=True)
def _limpa():
    CamaraFalsa.chamadas = []
    CamaraFalsa.extra_presenca = {}
    CamaraFalsa.presencas = [_pres("e1", "1"), _pres("e1", "2"), _pres("e1", "3"),
                             _pres("e2", "1"), _pres("e9", "999")]  # 999 não é deputado conhecido
    CamaraFalsa.frentes = [_frente("f1", "1"), _frente("f1", "2", "Coordenador"),
                           _frente("f2", "3"), _frente("f3", "999")]


def _rodar(store: Store | None = None, log=None, **kw):
    store = store or Store(":memory:")
    rel = Pipeline(store, Opcoes(fontes=("camara",), janela_inicio=JANELA[0], janela_fim=JANELA[1],
                                 **kw), registry={"camara": CamaraFalsa},
                   log=log or (lambda _: None)).executar()
    return store, rel


# ---------- flags da CLI ----------

def test_padrao_da_cli_nao_coleta_presenca_nem_frentes():
    o, _ = opcoes_da_cli(["--fontes", "camara"])
    assert (o.incluir_presenca, o.incluir_frentes) == (False, False)


def test_flags_da_cli_chegam_nas_opcoes():
    o, _ = opcoes_da_cli(["--incluir-presenca", "--incluir-frentes"])
    assert (o.incluir_presenca, o.incluir_frentes) == (True, True)


# ---------- opt-in ----------

def test_sem_as_flags_nada_e_pedido_nem_gravado():
    store, rel = _rodar()
    assert CamaraFalsa.chamadas == []
    assert store.facts_by_tipo(["presenca", "frente"]) == []
    assert "presencas" not in rel["camara"]


def test_so_frentes_nao_pede_presenca():
    store, rel = _rodar(incluir_frentes=True)
    assert CamaraFalsa.chamadas[0]["presenca"] is False
    assert store.facts_by_tipo("presenca") == []
    assert rel["camara"]["frentes"] == 3


def test_fonte_sem_o_metodo_e_erro_explicito_antes_de_coletar():
    class SemLote(CamaraFalsa):
        fetch_presenca_frentes = None  # type: ignore[assignment]

    with pytest.raises(ValueError, match="fetch_presenca_frentes"):
        Pipeline(Store(":memory:"), Opcoes(fontes=("camara",), incluir_presenca=True),
                 registry={"camara": SemLote}, log=lambda _: None).executar()


# ---------- escopo ----------

def test_grava_so_de_deputado_conhecido_e_o_relatorio_diz_quanto_ficou_de_fora():
    store, rel = _rodar(incluir_presenca=True, incluir_frentes=True)
    assert {f.chave for f in store.facts_by_tipo("presenca")} == {"e1:1", "e1:2", "e1:3", "e2:1"}
    assert {f.chave for f in store.facts_by_tipo("frente")} == {"f1:1", "f1:2", "f2:3"}
    assert rel["camara"]["presencas"] == 4 and rel["camara"]["frentes"] == 3
    assert rel["camara"]["lote_descartadas"] == {"presenca": {"evento_nao_encerrado": 3},
                                                 "frente": {"linha_invalida": 1}}


def test_escopo_da_amostra_vai_para_a_fonte_e_so_ele_e_gravado():
    store, _ = _rodar(uf="MG", incluir_presenca=True, incluir_frentes=True)
    c = CamaraFalsa.chamadas[0]
    assert c["deputado_ids"] == ["1", "2"] and c["janela"] == JANELA and c["legislatura"] == 57
    assert {f.atributos["deputado_id"] for f in store.facts_by_tipo(["presenca", "frente"])} == {
        "1", "2"}


def test_nacional_pede_os_deputados_conhecidos_e_reusar_dumps_chega_a_fonte():
    _rodar(nacional=True, incluir_presenca=True, reusar_dumps=True)
    c = CamaraFalsa.chamadas[0]
    assert c["deputado_ids"] == ["1", "2", "3"] and c["reusar_dumps"] is True


# ---------- idempotência: repetir a rodada não duplica nem deixa sobra ----------

def test_repetir_a_rodada_nao_duplica():
    store, _ = _rodar(incluir_presenca=True, incluir_frentes=True)
    _rodar(store, incluir_presenca=True, incluir_frentes=True)
    assert len(store.facts_by_tipo("presenca")) == 4 and len(store.facts_by_tipo("frente")) == 3


def test_o_que_saiu_do_arquivo_sai_do_banco_na_proxima_rodada():
    store, _ = _rodar(incluir_presenca=True, incluir_frentes=True)
    CamaraFalsa.presencas = [_pres("e1", "1")]
    CamaraFalsa.frentes = [_frente("f1", "1")]
    _rodar(store, incluir_presenca=True, incluir_frentes=True)
    assert [f.chave for f in store.facts_by_tipo("presenca")] == ["e1:1"]
    assert [f.chave for f in store.facts_by_tipo("frente")] == ["f1:1"]


def test_recarregar_um_periodo_preserva_a_presenca_dos_outros():
    store = Store(":memory:")
    store.upsert_facts([Fact(tipo="presenca", chave="velho:1", fonte="camara_api_v2",
                             id_oficial="velho", url="u",
                             atributos={"deputado_id": "1", "evento_id": "velho",
                                        "data": "2024-06-01"})])
    _rodar(store, incluir_presenca=True)
    assert "velho:1" in {f.chave for f in store.facts_by_tipo("presenca")}


def test_frente_de_outra_legislatura_e_preservada():
    store = Store(":memory:")
    store.upsert_facts([Fact(tipo="frente", chave="f0:1", fonte="camara_api_v2", id_oficial="f0",
                             url="u", atributos={"deputado_id": "1", "legislatura": 56,
                                                 "frente_id": "f0", "titulo": "Antiga"})])
    _rodar(store, incluir_frentes=True)
    assert "f0:1" in {f.chave for f in store.facts_by_tipo("frente")}


def test_presenca_de_outra_fonte_nao_e_apagada():
    store = Store(":memory:")
    store.upsert_facts([Fact(tipo="presenca", chave="x:1", fonte="outra", id_oficial="x", url="u",
                             atributos={"deputado_id": "1", "data": "2025-03-10"})])
    _rodar(store, incluir_presenca=True)
    assert "x:1" in {f.chave for f in store.facts_by_tipo("presenca")}


# ---------- resultado vazio que não é legítimo: não apaga o que já estava no banco ----------

def _com_dados_antigos() -> Store:
    store, _ = _rodar(incluir_presenca=True, incluir_frentes=True)
    return store


def test_frentes_vazias_nao_apagam_as_que_ja_estavam_e_o_relatorio_avisa():
    store = _com_dados_antigos()
    CamaraFalsa.frentes = []  # ex.: a Câmara mudou a coluna da legislatura e nada casou
    logs: list[str] = []
    _, rel = _rodar(store, log=logs.append, incluir_frentes=True)
    assert {f.chave for f in store.facts_by_tipo("frente")} == {"f1:1", "f1:2", "f2:3"}
    assert any("ATENÇÃO" in ln and "frentes" in ln for ln in logs)
    assert rel["camara"]["frentes"] == 0
    assert any("frentes" in a for a in rel["camara"]["lote_alertas"])


def test_frentes_que_nao_casam_com_nenhum_deputado_do_escopo_tambem_nao_apagam():
    store = _com_dados_antigos()
    CamaraFalsa.frentes = [_frente("f9", "999")]  # só gente fora do escopo
    _, rel = _rodar(store, incluir_frentes=True)
    assert len(store.facts_by_tipo("frente")) == 3
    assert rel["camara"]["lote_alertas"]


def test_janela_com_eventos_encerrados_e_zero_presencas_nao_apaga_nem_passa_batido():
    store = _com_dados_antigos()
    CamaraFalsa.presencas = []
    CamaraFalsa.extra_presenca = {"eventos_encerrados_na_janela": 40}
    logs: list[str] = []
    _, rel = _rodar(store, log=logs.append, incluir_presenca=True)
    assert len(store.facts_by_tipo("presenca")) == 4
    assert any("ATENÇÃO" in ln and "presença" in ln for ln in logs)
    assert any("presença" in a for a in rel["camara"]["lote_alertas"])


def test_janela_sem_nenhum_evento_encerrado_e_vazia_de_verdade_e_apaga_o_velho():
    store = _com_dados_antigos()
    CamaraFalsa.presencas = []
    CamaraFalsa.extra_presenca = {"eventos_encerrados_na_janela": 0}  # ex.: recesso
    _, rel = _rodar(store, incluir_presenca=True)
    assert store.facts_by_tipo("presenca") == []
    assert rel["camara"]["lote_alertas"] == []


def test_rodada_normal_nao_gera_alerta():
    _, rel = _rodar(incluir_presenca=True, incluir_frentes=True)
    assert rel["camara"]["lote_alertas"] == []
