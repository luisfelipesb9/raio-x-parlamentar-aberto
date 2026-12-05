"""GET /deputados/{id}/bens (ADR-013): bens declarados como CONTEXTO, nunca como alerta.

Banco de trabalho e banco público enxuto têm de responder igual. O texto é neutro e simples, diz que
é autodeclaração não verificada e a resposta não soma, não compara e não classifica patrimônio.
"""
from __future__ import annotations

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


def cand(sq: str, dep: str, cf: float | None, ano: int = 2022) -> Fact:
    at = {"ano": ano, "nome": "x", "uf": "MG", "deputado_id": dep}
    if cf is not None:
        at["deputado_cf"] = cf
    return F("candidatura", sq, **at)


def fatos() -> list[Fact]:
    return [
        F("deputado", "1", nome="Ana Souza", partido="ABC", uf="MG"),
        F("deputado", "2", nome="Bia Lima", partido="ABC", uf="SP"),
        F("deputado", "3", nome="Caio Reis", partido="XYZ", uf="BA"),
        F("deputado", "4", nome="Duda Melo", partido="XYZ", uf="BA"),
        F("deputado", "5", nome="Eva Lopes", partido="XYZ", uf="BA"),
        F("deputado", "6", nome="Fábio Reis", partido="XYZ", uf="BA"),
        F("deputado", "7", nome="Gil Prado", partido="XYZ", uf="BA"),
        # dep 1: candidatura de 2022 ligada com cf 0,8 (os bens carimbados com outro cf não valem)
        cand("S1", "1", 0.8),
        bem("S1", 2, "Veículo automotor terrestre: caminhão, automóvel, moto, etc.", 45000.0, "1"),
        bem("S1", 1, "Casa", 350000.5, "1", cf=1.0),
        bem("S1", 3, "Depósito bancário em conta corrente no País", None, "1"),
        # dep 2: só tem declaração de 2018, e só 2022 é exposto (ADR-013)
        cand("S9", "2", 1.0, ano=2018),
        bem("S9", 1, "Casa", 10.0, "2", ano=2018),
        bem("S8", 2, "Casa", 20.0, None),  # sem deputado_id: nunca aparece na ficha de ninguém
        # dep 4: 2018 e 2022; só a de 2022 aparece
        cand("S4old", "4", 1.0, ano=2018), bem("S4old", 1, "Casa", 1000.0, "4", ano=2018),
        cand("S4", "4", 1.0), bem("S4", 1, "Casa", 2000.0, "4"),
        # dep 5: o bem foi carimbado com cf 0,8, mas a candidatura de hoje só tem 0,7: não vale
        cand("S5", "5", 0.7), bem("S5", 1, "Casa", 30.0, "5", cf=0.8),
        # dep 6: candidatura sem deputado_cf (dado sensível: cf ausente bloqueia)
        cand("S6", "6", None), bem("S6", 1, "Casa", 40.0, "6"),
        # dep 7: não há candidatura que sustente a ligação
        bem("S7", 1, "Casa", 50.0, "7"),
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
    assert (d["cf"], d["nivel"]) == (0.8, "alta")  # o cf vem da candidatura de hoje, não do carimbo do bem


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
    todos = [i for d in range(1, 8) for dec in client.get(f"/deputados/{d}/bens").json()["declaracoes"]
             for i in dec["itens"]]
    assert 20.0 not in [i["valor"] for i in todos]


def test_so_a_eleicao_de_2022_e_exposta_e_2018_fica_de_fora(client):
    assert client.get("/deputados/2/bens").json()["declaracoes"] == []
    decl = client.get("/deputados/4/bens").json()["declaracoes"]
    assert [(d["ano"], [i["valor"] for i in d["itens"]]) for d in decl] == [(2022, [2000.0])]


@pytest.mark.parametrize("dep", ["5", "6", "7"], ids=["cf-07-hoje", "cf-ausente", "sem-candidatura"])
def test_bem_sem_ligacao_firme_hoje_nao_aparece_mesmo_carimbado_com_cf_alto(client, dep):
    assert client.get(f"/deputados/{dep}/bens").json()["declaracoes"] == []


def test_fonte_na_base_e_verdadeira_quando_ha_bens_ingeridos(client):
    assert client.get("/deputados/3/bens").json()["fonte_na_base"] is True


def test_sem_nenhum_bem_na_base_a_resposta_diz_que_a_fonte_nao_esta_na_base(tmp_path):
    s = Store(tmp_path / "sem_bens.duckdb")
    s.upsert_facts([F("deputado", "1", nome="Ana", partido="A", uf="MG")])
    with TestClient(create_app(store=s)) as c:
        corpo = c.get("/deputados/1/bens").json()
    assert corpo["fonte_na_base"] is False and corpo["declaracoes"] == []


def _chaves(obj) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {c for v in obj.values() for c in _chaves(v)}
    if isinstance(obj, list):
        return {c for v in obj for c in _chaves(v)}
    return set()


def test_resposta_nao_tem_campo_de_soma_nem_de_comparacao(client):
    corpo = client.get("/deputados/1/bens").json()
    assert _chaves(corpo) == {"deputado_id", "declaracoes", "aviso", "fonte_na_base", "ano",
                              "sq_candidato", "itens", "cf", "nivel", "url_fonte", "url_consulta",
                              "ordem", "tipo", "valor"}


def test_deputado_inexistente_e_404(client):
    assert client.get("/deputados/999/bens").status_code == 404


@pytest.mark.parametrize("ruim", ["a b", "x" * 40, "1;drop"])
def test_id_malformado_e_recusado(client, ruim):
    assert client.get(f"/deputados/{ruim}/bens").status_code in (404, 422)


def test_bancos_de_trabalho_e_publico_respondem_igual(bancos):
    respostas = []
    for banco in bancos:
        with TestClient(create_app(banco)) as c:
            respostas.append([c.get(f"/deputados/{d}/bens").json() for d in "1234567"])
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
