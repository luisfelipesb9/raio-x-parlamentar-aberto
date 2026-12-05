"""publicar/ e os fatos `presenca` e `frente` (issue #24, ADR-014).

Decisão do ADR-014: `frente` vai por inteiro ao banco público (a ficha lista as frentes do
deputado); `presenca` NÃO vai (é o tipo mais volumoso, ~110 mil linhas por ano, e nenhuma regra a
cita como evidência), mas continua contada em `publicacao_meta` e na cobertura. Nenhum dos dois
muda o grafo nem os findings. Origem = banco fictício do seed_demo + fatos sintéticos.
"""
from __future__ import annotations

from datetime import date

import pytest

from contracts import Fact
from engine import forward
from engine.factbase import FactBase
from engine.rules import load_rules
from graph import project, sal_do_ambiente
from publicar import TIPOS_INTEGRAIS, publicar
from repo.store import Store
from scripts import seed_demo, verifica_publico

HOJE = date(2026, 11, 26)


def _fato(tipo: str, chave: str, evento_ou_frente: str, **atributos) -> Fact:
    return Fact(tipo=tipo, chave=chave, fonte="camara_api_v2", id_oficial=evento_ou_frente,
                url=f"https://exemplo/{tipo}/{evento_ou_frente}", atributos=atributos)


@pytest.fixture(scope="module")
def par(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("publicar_lote")
    origem, destino = pasta / "origem.duckdb", pasta / "publico.duckdb"
    seed_demo.gerar(origem)
    store = Store(origem)
    deputados = [f.chave for f in store.facts_by_tipo("deputado")]
    extras = ([_fato("presenca", f"e{e}:{d}", f"e{e}", evento_id=f"e{e}", deputado_id=d,
                     data="2025-03-10", tipo_evento="Reunião Deliberativa", orgaos=["CCJC"])
               for e in range(4) for d in deputados]
              + [_fato("frente", f"f{n}:{d}", f"f{n}", frente_id=f"f{n}", titulo=f"Frente {n}",
                       deputado_id=d, papel="membro", legislatura=57)
                 for n in range(3) for d in deputados])
    store.upsert_facts(extras)
    store.con.close()
    publicar(origem, destino, hoje=HOJE)
    return origem, destino


@pytest.fixture(scope="module")
def so(par):
    s = Store(par[0], read_only=True)
    yield s
    s.con.close()


@pytest.fixture(scope="module")
def pub(par):
    s = Store(par[1], read_only=True)
    yield s
    s.con.close()


def test_frente_e_tipo_integral_e_vai_inteira_ao_publico(so, pub):
    assert "frente" in TIPOS_INTEGRAIS
    n = so.contagem_por_tipo()["frente"]
    assert n > 0 and pub.contagem_por_tipo()["frente"] == n
    assert {f.chave for f in pub.facts_by_tipo("frente")} == {f.chave for f in so.facts_by_tipo("frente")}


def test_presenca_crua_nao_vai_ao_publico(so, pub):
    assert "presenca" not in TIPOS_INTEGRAIS
    assert so.contagem_por_tipo()["presenca"] > 0
    assert "presenca" not in pub.contagem_por_tipo()
    assert pub.facts_by_tipo("presenca") == []


def test_o_que_foi_cortado_continua_contado_no_meta_e_na_cobertura(so, pub):
    meta = pub.load_publicacao_meta()
    assert meta["contagem_por_tipo"]["presenca"] == so.contagem_por_tipo()["presenca"]
    assert "presenca" not in meta["fatos_publicados_por_tipo"]
    assert meta["fatos_publicados_por_tipo"]["frente"] == so.contagem_por_tipo()["frente"]
    camara = next(f for f in meta["cobertura_fontes"] if f["fonte"] == "camara_api_v2")
    assert {"presenca", "frente"} <= set(camara["tipos"])


def test_grafo_e_findings_nao_mudam_com_presenca_e_frentes(so, pub):
    todos = so.load_facts()
    sem_lote = [f for f in todos if f.tipo not in ("presenca", "frente")]
    assert len(sem_lote) < len(todos)
    achados = so.load_findings()
    assert pub.load_graph() == project(sem_lote, achados, sal_id=sal_do_ambiente(), hoje=HOJE)
    com = forward.run(FactBase(todos), load_rules()).findings
    sem = forward.run(FactBase(sem_lote), load_rules()).findings
    assert {f.id: f.cf for f in com} == {f.id: f.cf for f in sem}


def test_verifica_publico_confere_o_arquivo_com_os_tipos_novos(par):
    res = verifica_publico.verificar(*par)
    assert res.divergencias == 0
