"""GET /deputados/{id}/bens (ADR-013): bens declarados como CONTEXTO, nunca como alerta.

Banco de trabalho e banco público enxuto têm de responder igual. O texto é neutro e simples, diz que
é autodeclaração não verificada e a resposta não soma, não compara e não classifica patrimônio.
"""
from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from api.main import create_app
from contracts import Fact
from engine import forward
from engine.factbase import FactBase
from engine.rules import load_rules
from publicar import TIPOS_INTEGRAIS, publicar
from repo.store import Store

URL_ZIP = "https://cdn.tse.jus.br/estatistica/sead/odsele/bem_candidato/bem_candidato_2022.zip"


def F(tipo, chave, **at):
    return Fact(tipo=tipo, chave=chave, atributos=at, fonte="teste", id_oficial=chave,
                url=f"https://exemplo/{tipo}/{chave}")


def bem(sq: str, ordem: int, tipo: str, valor: float | None, dep: str | None, ano: int = 2022,
        cf: float = 1.0) -> Fact:
    at = {"ano": ano, "sq_candidato": sq, "ordem": ordem, "tipo_bem_codigo": 12, "tipo_bem": tipo,
          "valor": valor}
    if dep:
        at.update(deputado_id=dep, deputado_cf=cf)
    return Fact(tipo="bem_declarado", chave=f"{ano}:{sq}:{ordem}", fonte="tse_bem_candidato",
                id_oficial=f"{sq}:{ordem}", url=URL_ZIP, atributos=at)


def fatos() -> list[Fact]:
    return [
        F("deputado", "1", nome="Ana Souza", partido="ABC", uf="MG"),
        F("deputado", "2", nome="Bia Lima", partido="ABC", uf="SP"),
        F("deputado", "3", nome="Caio Reis", partido="XYZ", uf="BA"),
        F("deputado", "4", nome="Duda Melo", partido="XYZ", uf="BA"),
        bem("S4", 1, "Casa", 1000.0, "4", ano=2018),
        bem("S4", 1, "Casa", 2000.0, "4"),
        bem("S1", 2, "Veículo automotor terrestre: caminhão, automóvel, moto, etc.", 45000.0, "1"),
        bem("S1", 1, "Casa", 350000.5, "1", cf=0.8),
        bem("S1", 3, "Depósito bancário em conta corrente no País", None, "1"),
        bem("S9", 1, "Casa", 10.0, "2", ano=2018),
        bem("S9", 2, "Casa", 20.0, None),  # sem deputado_id: nunca aparece na ficha de ninguém
    ]


@pytest.fixture(scope="module")
def bancos(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("api_bens")
    origem, destino = pasta / "origem.duckdb", pasta / "publico.duckdb"
    s = Store(origem)
    fs = fatos()
    s.upsert_facts(fs)
    res = forward.run(FactBase(fs), load_rules())
    s.save_findings(res.findings, res.explanations)
    s.con.close()
    publicar(origem, destino)
    return origem, destino


@pytest.fixture(params=["trabalho", "publico"])
def client(request, bancos):
    banco = bancos[0 if request.param == "trabalho" else 1]
    with TestClient(create_app(banco)) as c:
        yield c


def test_bens_do_deputado_vem_so_com_categoria_e_valor_na_ordem_do_tse(client):
    r = client.get("/deputados/1/bens")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["deputado_id"] == "1"
    [d] = corpo["declaracoes"]
    assert d["ano"] == 2022 and d["sq_candidato"] == "S1"
    assert d["itens"] == [
        {"ordem": 1, "tipo": "Casa", "valor": 350000.5},
        {"ordem": 2, "tipo": "Veículo automotor terrestre: caminhão, automóvel, moto, etc.",
         "valor": 45000.0},
        {"ordem": 3, "tipo": "Depósito bancário em conta corrente no País", "valor": None}]


def test_declaracao_traz_fonte_link_e_nivel_de_certeza_da_identidade(client):
    [d] = client.get("/deputados/1/bens").json()["declaracoes"]
    assert d["url_fonte"] == URL_ZIP
    assert d["url_consulta"].startswith("https://divulgacandcontas.tse.jus.br")
    assert (d["cf"], d["nivel"]) == (0.8, "alta")  # o menor cf entre os itens da declaração


def test_aviso_e_neutro_diz_autodeclaracao_e_nao_acusa(client):
    aviso = client.get("/deputados/1/bens").json()["aviso"]
    assert aviso.startswith("Bens declarados à Justiça Eleitoral")
    assert "autodeclaração" in aviso and "não é verificada" in aviso
    assert "Não indica irregularidade" in aviso
    for proibida in ("enriquec", "suspeit", "ilícit", "evolução", "alerta", "risco"):
        assert proibida not in aviso.lower()


def test_deputado_sem_bens_responde_200_com_lista_vazia_e_o_mesmo_aviso(client):
    corpo = client.get("/deputados/3/bens").json()
    assert corpo["declaracoes"] == [] and corpo["aviso"]


def test_bem_sem_deputado_id_nao_aparece_na_ficha_de_ninguem(client):
    todos = [i for d in (1, 2, 3) for dec in client.get(f"/deputados/{d}/bens").json()["declaracoes"]
             for i in dec["itens"]]
    assert 20.0 not in [i["valor"] for i in todos]


def _chaves(obj) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {c for v in obj.values() for c in _chaves(v)}
    if isinstance(obj, list):
        return {c for v in obj for c in _chaves(v)}
    return set()


def test_varias_eleicoes_ficam_separadas_por_ano_sem_soma_nem_comparacao(client):
    corpo = client.get("/deputados/2/bens").json()
    assert [d["ano"] for d in corpo["declaracoes"]] == [2018]
    assert _chaves(corpo) == {"deputado_id", "declaracoes", "aviso", "ano", "sq_candidato", "itens",
                              "cf", "nivel", "url_fonte", "url_consulta", "ordem", "tipo", "valor"}


def test_duas_eleicoes_vem_a_mais_recente_primeiro_cada_uma_com_os_seus_itens(client):
    decl = client.get("/deputados/4/bens").json()["declaracoes"]
    assert [(d["ano"], [i["valor"] for i in d["itens"]]) for d in decl] == [
        (2022, [2000.0]), (2018, [1000.0])]


def test_deputado_inexistente_e_404(client):
    assert client.get("/deputados/999/bens").status_code == 404


@pytest.mark.parametrize("ruim", ["a b", "x" * 40, "1;drop"])
def test_id_malformado_e_recusado(client, ruim):
    assert client.get(f"/deputados/{ruim}/bens").status_code in (404, 422)


def test_bancos_de_trabalho_e_publico_respondem_igual(bancos):
    respostas = []
    for banco in bancos:
        with TestClient(create_app(banco)) as c:
            respostas.append([c.get(f"/deputados/{d}/bens").json() for d in ("1", "2", "3")])
    assert respostas[0] == respostas[1]


def test_bem_declarado_e_tipo_integral_da_publicacao():
    assert "bem_declarado" in TIPOS_INTEGRAIS


def test_bens_nao_geram_finding_nem_no_no_grafo(bancos):
    s = Store(bancos[0], read_only=True)
    assert all("bem" not in f.regra.lower() and "bem_declarado" not in {e.tipo for e in f.evidencias}
               for f in s.load_findings())
    with TestClient(create_app(bancos[0])) as c:
        nos = c.get("/grafo", params={"centro": "deputado:1", "profundidade": 2}).json()["nodes"]
    assert all(n["tipo"] != "bem_declarado" for n in nos)
