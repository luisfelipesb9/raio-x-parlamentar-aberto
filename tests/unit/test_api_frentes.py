"""GET /deputados/{id}/frentes: frentes parlamentares de que o deputado participa (issue #24, ADR-014).

Contexto neutro na ficha: a lista diz de quais frentes o deputado consta como membro ou
coordenador, e nada mais. Não pontua, não compara e não gera achado. Origem = banco fictício do
seed_demo + fatos `frente` sintéticos; o mesmo pedido é feito ao banco de trabalho e ao público.
"""
from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from api.main import create_app
from contracts import Fact
from publicar import publicar
from repo.store import Store
from scripts import seed_demo


def _frente(n: int, dep: str, papel: str = "membro", titulo: str | None = None) -> Fact:
    return Fact(tipo="frente", chave=f"{n}:{dep}", fonte="camara_api_v2", id_oficial=str(n),
                url=f"https://dadosabertos.camara.leg.br/api/v2/frentes/{n}",
                atributos={"frente_id": str(n), "titulo": titulo or f"Frente {n:03d}",
                           "deputado_id": dep, "papel": papel, "legislatura": 57})


@pytest.fixture(scope="module")
def bancos(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("api_frentes")
    origem, destino = pasta / "origem.duckdb", pasta / "publico.duckdb"
    seed_demo.gerar(origem)
    s = Store(origem)
    deps = [f.chave for f in s.facts_by_tipo("deputado")]
    com, outro, sem, acentos = deps[0], deps[1], deps[2], deps[3]
    s.upsert_facts([_frente(n, com) for n in range(120, 0, -1)]  # 120: mais de uma página
                   + [_frente(500, com, "coordenador", "Frente Acentuada Ç")]
                   + [_frente(1, outro)]
                   + [_frente(n, acentos, titulo=t) for n, t in
                      enumerate(["Zeta", "Beta", "alfa", "Ágata", "Ébano"], start=700)])
    s.con.close()
    publicar(origem, destino, hoje=date.today())
    return {"origem": origem, "publico": destino, "com": com, "outro": outro, "sem": sem,
            "acentos": acentos}


@pytest.fixture(params=["origem", "publico"])
def client(request, bancos):
    with TestClient(create_app(bancos[request.param])) as c:
        yield c


def test_lista_as_frentes_do_deputado_com_papel_e_link_da_fonte(client, bancos):
    r = client.get(f"/deputados/{bancos['outro']}/frentes")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["deputado_id"] == bancos["outro"] and corpo["total"] == 1
    assert corpo["items"] == [{"frente_id": "1", "titulo": "Frente 001", "papel": "membro",
                               "legislatura": 57,
                               "url": "https://dadosabertos.camara.leg.br/api/v2/frentes/1"}]


def test_so_as_frentes_do_proprio_deputado(client, bancos):
    ids = {i["frente_id"] for i in client.get(f"/deputados/{bancos['outro']}/frentes").json()["items"]}
    assert ids == {"1"}


def test_deputado_sem_frente_devolve_lista_vazia_e_nao_404(client, bancos):
    r = client.get(f"/deputados/{bancos['sem']}/frentes")
    assert r.status_code == 200
    assert r.json()["items"] == [] and r.json()["total"] == 0


def test_deputado_inexistente_e_404_em_problem_json(client):
    r = client.get("/deputados/999999/frentes")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")


def test_id_malformado_e_422(client):
    assert client.get("/deputados/a%20b/frentes").status_code in (404, 422)
    assert client.get("/deputados/" + "9" * 40 + "/frentes").status_code == 422


def test_paginacao_ordem_por_titulo_e_total(client, bancos):
    dep = bancos["com"]
    p1 = client.get(f"/deputados/{dep}/frentes", params={"page_size": 100}).json()
    p2 = client.get(f"/deputados/{dep}/frentes", params={"page_size": 100, "page": 2}).json()
    assert p1["total"] == p2["total"] == 121
    assert (len(p1["items"]), len(p2["items"])) == (100, 21)
    titulos = [i["titulo"] for i in p1["items"] + p2["items"]]
    assert titulos == sorted(titulos)
    assert titulos[0] == "Frente 001" and titulos[-1] == "Frente Acentuada Ç"
    coordenadas = [i for i in p2["items"] if i["papel"] == "coordenador"]
    assert [i["frente_id"] for i in coordenadas] == ["500"]


def test_ordem_por_titulo_ignora_acento_e_caixa_como_a_lista_de_deputados(client, bancos):
    titulos = [i["titulo"] for i in client.get(f"/deputados/{bancos['acentos']}/frentes").json()["items"]]
    assert titulos == ["Ágata", "alfa", "Beta", "Ébano", "Zeta"]  # em ordem binária seria Beta, Zeta, alfa, ...


def test_page_size_acima_do_limite_e_422(client, bancos):
    assert client.get(f"/deputados/{bancos['com']}/frentes", params={"page_size": 101}).status_code == 422


def test_banco_de_trabalho_e_banco_publico_respondem_igual(bancos):
    respostas = []
    for chave in ("origem", "publico"):
        with TestClient(create_app(bancos[chave])) as c:
            respostas.append([c.get(f"/deputados/{bancos[d]}/frentes", params={"page_size": 100}).json()
                              for d in ("com", "outro", "sem")])
    assert respostas[0] == respostas[1]


def test_a_resposta_traz_a_nota_de_que_constar_numa_frente_nao_mede_atuacao(client, bancos):
    nota = client.get(f"/deputados/{bancos['outro']}/frentes").json()["nota"]
    assert "não mede" in nota and "Câmara dos Deputados" in nota


def test_nao_existe_rota_de_presenca_na_api(client, bancos):
    assert client.get(f"/deputados/{bancos['com']}/presencas").status_code == 404
    assert client.get(f"/deputados/{bancos['com']}/presenca").status_code == 404
