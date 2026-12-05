"""A população citada como evidência da R07 sobrevive ao banco público enxuto (ADR-011/012);
a das demais cidades não vai (o arquivo público só leva o que a API lê)."""
from __future__ import annotations

from contracts import Fact
from engine import forward
from engine.factbase import FactBase
from engine.rules import load_rules
from repo.store import Store


def F(tipo, chave, /, **at):
    return Fact(tipo=tipo, chave=chave, atributos=at, fonte="teste", id_oficial=chave,
                url=f"https://exemplo/{tipo}/{chave}")


def test_populacao_citada_pela_r07_vai_para_o_banco_publico_e_a_outra_nao(tmp_path):
    destino, resto = ("3100104", "3100203"), ("3100302", "3100401", "3100500")
    fs = [F("deputado", "1", nome="Dep", partido="X", uf="MG"),
          F("candidatura", "S1", ano=2022, cpf="1", nome="Dep", cargo="Deputado Federal",
            uf="MG", partido="X", deputado_id="1")]
    for m in destino:
        fs += [F("votos_municipio", f"2022:S1:{m}", ano=2022, sq_candidato="S1", municipio_ibge=m,
                 uf="MG", votos=300, votos_validos_municipio=1000),
               F("emenda", f"E{m}", deputado_id="1", ano=2023, valor_empenhado=100000.0,
                 valor_pago=0.0, municipio_ibge=m, tipo="individual")]
    fs += [F("votos_municipio", f"2022:S1:{m}", ano=2022, sq_candidato="S1", municipio_ibge=m,
             uf="MG", votos=10, votos_validos_municipio=1000) for m in resto]
    fs += [F("populacao_municipio", f"2026:{m}", municipio_ibge=m, nome=m, uf="MG", ano=2026,
             populacao=1000) for m in (*destino, resto[0])]
    resultado = forward.run(FactBase(fs), load_rules())
    r07 = next(f for f in resultado.findings if f.regra == "R07")
    assert r07.valores["emendas_por_habitante"] == 100.0

    origem = Store(tmp_path / "origem.duckdb")
    origem.upsert_facts(fs)
    origem.save_findings(resultado.findings, resultado.explanations)
    origem.con.close()
    publico = Store.novo_publico(tmp_path / "publico.duckdb")
    mantidos = publico.copiar_enxuto(tmp_path / "origem.duckdb", tipos_integrais=("deputado",))
    publico.con.close()
    assert mantidos["populacao_municipio"] == 2  # as duas cidades citadas; a de `resto` fica de fora
