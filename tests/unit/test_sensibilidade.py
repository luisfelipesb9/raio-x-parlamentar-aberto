"""scripts/sensibilidade.py: contas puras da análise de sensibilidade (issue #18). Dados fictícios."""
from __future__ import annotations

import json

import pytest

from engine.rules import load_rules
from scripts import sensibilidade as sen


def test_conta_por_limiar_respeita_maior_ou_igual_e_estrito():
    vals = [0.5, 0.7, 0.7, 0.9]
    assert sen.conta_por_limiar(vals, [0.6, 0.7, 0.8]) == {0.6: 3, 0.7: 3, 0.8: 1}
    assert sen.conta_por_limiar(vals, [0.7], estrito=True) == {0.7: 1}  # R04 usa `>`


def test_na_fronteira_conta_os_dois_lados_sem_incluir_o_teto():
    assert sen.na_fronteira([0.64, 0.65, 0.69, 0.7, 0.74, 0.75], 0.7, 0.05) == (2, 2)


def test_resumo_devolve_quartis_e_trata_lista_vazia_e_unitaria():
    assert sen.resumo([]) is None
    assert sen.resumo([4.0]) == {"n": 1, "min": 4.0, "q1": 4.0, "mediana": 4.0, "q3": 4.0, "max": 4.0}
    r = sen.resumo([1, 2, 3, 4, 5])
    assert (r["min"], r["q1"], r["mediana"], r["q3"], r["max"]) == (1, 2, 3, 4, 5)


def test_nivel_usa_os_cortes_do_contrato():
    assert [sen.nivel(c) for c in (0.7, 0.699, 0.4, 0.399, 0.2, 0.199)] == [
        "alta", "media", "media", "indicio", "indicio", "inconclusivo"]


def test_cf_base_menor_rebaixa_o_nivel_na_mesma_proporcao():
    # R04 hoje: 0,5 x 0,8 (desvio moderado) = 0,4, exatamente no corte de "media"
    assert sen.niveis_com_outro_cf_base([0.4, 0.5], 0.5, 0.5) == {"media": 2}
    assert sen.niveis_com_outro_cf_base([0.4, 0.5], 0.5, 0.45) == {"indicio": 1, "media": 1}


def test_combinacao_mycin_de_duas_regras_e_r09():
    comb, r09 = sen.combinacao_risco({"R03": 0.9, "R04": 0.4, "R01": 0.95}, 0.8)  # R01 não é de risco
    assert comb == pytest.approx(0.94)
    assert r09 == pytest.approx(0.752)
    assert sen.combinacao_risco({"R01": 0.95}, 0.8) == (0.0, 0.0)


def test_relatorio_nacional_le_o_cache_e_nao_cita_deputado(tmp_path):
    def grava(nome, dado):
        (tmp_path / f"{nome}.json").write_text(json.dumps(dado), encoding="utf-8")

    grava("deputados_p1", {"items": [{"id": "901", "nome": "Fulana Fictícia"},
                                     {"id": "902", "nome": "Beltrano Fictício"}], "total": 2})
    grava("findings_901", [
        {"regra": "R01", "cf": 0.95, "nivel": "alta", "valores": {"taxa_governismo": 0.8, "n_votacoes": 50}},
        {"regra": "R04", "cf": 0.4, "nivel": "media", "valores": {"z_max": 3.8, "vezes_mediana": 4.0}},
        {"regra": "R03", "cf": 0.9, "nivel": "alta", "valores": {"n_despesas": 2, "valor_total": 100.0}}])
    grava("findings_902", [])
    grava("perg_gov_902", {"trilha": [{"diagnostico": {
        "motivo": "abaixo_do_limiar", "detalhes": {"taxa": 0.66, "n_votos_validos": 40}}}]})
    d = sen.ler_cache(tmp_path)
    assert sorted(d["r01"]) == [(0.66, 40), (0.8, 50)]
    assert d["sem_resposta"] == 0
    texto = sen.relatorio_nacional(tmp_path)
    assert "| **0,7 (atual)** | **1** |" in texto
    assert "1 logo abaixo, 0 logo acima" in texto
    assert "Fictíci" not in texto and "901" not in texto and "902" not in texto


def test_grades_incluem_o_valor_atual_das_regras():
    r = {x.id: x for x in load_rules()}
    assert r["R01"].parametros["limiar"] in sen.GRADE_TAXA
    assert r["R01"].parametros["minimo_votacoes"] in sen.GRADE_MIN_VOTOS
    assert r["R04"].parametros["z_limiar"] in sen.GRADE_Z_APERTAR
    assert r["R07"].parametros["razao_minima"] in sen.GRADE_RAZAO_APERTAR
