"""O motor não carrega `presenca` (ADR-014): nenhuma regra a usa e são ~110 mil fatos por ano.

Sem mudar o resultado: os findings de `engine.run` com presença no banco são os mesmos de sempre.
Se uma regra de assiduidade vier a usar `presenca`, o teste do guarda manda tirar o tipo de
`TIPOS_FORA_DO_MOTOR`.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from contracts import Fact
from engine import forward
from engine import run as engine_run
from engine.factbase import TIPOS_FORA_DO_MOTOR, FactBase
from engine.rules import load_rules
from repo.store import Store
from scripts import seed_demo

RAIZ = Path(__file__).resolve().parent.parent.parent


def _presenca(n: int, dep: str) -> Fact:
    return Fact(tipo="presenca", chave=f"e{n}:{dep}", fonte="camara_api_v2", id_oficial=f"e{n}",
                url="u", atributos={"evento_id": f"e{n}", "deputado_id": dep, "data": "2025-03-10",
                                    "tipo_evento": "Sessão Deliberativa", "orgaos": ["PLEN"]})


@pytest.fixture
def banco(tmp_path):
    db = tmp_path / "origem.duckdb"
    seed_demo.gerar(db)
    s = Store(db)
    esperado = forward.run(FactBase(s.load_facts()), load_rules()).findings
    deps = [f.chave for f in s.facts_by_tipo("deputado")]
    s.upsert_facts([_presenca(n, d) for n in range(5) for d in deps])
    s.con.close()
    return db, esperado


def test_presenca_esta_fora_do_motor():
    assert TIPOS_FORA_DO_MOTOR == ("presenca",)


def test_load_facts_pode_excluir_tipos():
    s = Store(":memory:")
    s.upsert_facts([_presenca(1, "1"), Fact(tipo="deputado", chave="1", fonte="x", id_oficial="1",
                                            atributos={})])
    assert {f.tipo for f in s.load_facts()} == {"presenca", "deputado"}
    assert {f.tipo for f in s.load_facts(excluir_tipos=("presenca",))} == {"deputado"}


def test_engine_run_nao_carrega_presenca_e_os_findings_nao_mudam(banco, tmp_path, capsys):
    db, esperado = banco
    carregados: list[set[str]] = []
    original = Store.load_facts

    def espiao(self, *a, **kw):
        fatos = original(self, *a, **kw)
        carregados.append({f.tipo for f in fatos})
        return fatos

    Store.load_facts = espiao  # type: ignore[method-assign]
    try:
        engine_run.main(["--db", str(db), "--raw", str(tmp_path / "raw")])
    finally:
        Store.load_facts = original  # type: ignore[method-assign]
    assert carregados and "presenca" not in carregados[0]
    gravados = Store(db, read_only=True)
    assert {f.id: f.cf for f in gravados.load_findings()} == {f.id: f.cf for f in esperado}
    assert gravados.contagem_por_tipo()["presenca"] == 30  # 5 eventos x 6 deputados do seed; continua no banco, só não vai ao motor
    gravados.con.close()


def test_nenhuma_regra_nem_predicado_usa_presenca_ainda():
    achados = [str(p.relative_to(RAIZ)) for pasta, padrao in
               ((RAIZ / "engine", "**/*.py"), (RAIZ / "knowledge" / "rules", "*.yaml"))
               for p in pasta.glob(padrao)
               if "presenca" in p.read_text(encoding="utf-8").lower()
               and p.name != "factbase.py"]
    assert achados == [], (f"{achados} usam `presenca`: tire o tipo de TIPOS_FORA_DO_MOTOR "
                           "(engine/factbase.py) e dos carregamentos que o usam")
