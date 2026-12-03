"""scripts/verifica_publico.py: confere o banco público enxuto contra a origem pseudonimizada (ADR-011).

Tudo sintético: a origem é o banco fictício do seed_demo (nenhum CPF real) e o público sai de `publicar`.
Cada caso de divergência estraga uma cópia do público (ou da origem) e espera código 1.
"""
from __future__ import annotations

import ast
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest

from publicar import publicar
from scripts import seed_demo, verifica_publico
from scripts.verifica import DIVERGE, NAO_VERIFICADO, OK

HOJE = date(2026, 11, 26)


def cpf_ok(base9: str) -> str:
    """CPF com dígitos verificadores válidos, gerado em tempo de execução (não há CPF no código)."""
    n = [int(c) for c in base9]
    for _ in range(2):
        n.append((sum(d * p for d, p in zip(n, range(len(n) + 1, 1, -1), strict=True)) * 10 % 11) % 10)
    return "".join(map(str, n))


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("verifica_publico")
    origem, publico = pasta / "origem.duckdb", pasta / "publico.duckdb"
    seed_demo.gerar(origem)
    publicar(origem, publico, hoje=HOJE)
    return origem, publico


@pytest.fixture
def par(base, tmp_path):
    """Cópias descartáveis: o teste pode estragar à vontade sem afetar os demais."""
    origem, publico = tmp_path / "origem.duckdb", tmp_path / "publico.duckdb"
    shutil.copy(base[0], origem)
    shutil.copy(base[1], publico)
    return origem, publico


def sql(arquivo: Path, *comandos: str) -> None:
    con = duckdb.connect(str(arquivo))
    try:
        for c in comandos:
            con.execute(c)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def meta(publico: Path, chave: str, valor) -> None:
    con = duckdb.connect(str(publico))
    try:
        con.execute("UPDATE publicacao_meta SET valor = ?::JSON WHERE chave = ?",
                    [json.dumps(valor), chave])
        con.execute("CHECKPOINT")
    finally:
        con.close()


def meta_de(publico: Path, chave: str):
    con = duckdb.connect(str(publico), read_only=True)
    try:
        return json.loads(con.execute("SELECT valor::VARCHAR FROM publicacao_meta WHERE chave = ?",
                                      [chave]).fetchone()[0])
    finally:
        con.close()


def por_status(res, status: str) -> set[str]:
    return {lin.verificacao for lin in res.linhas if lin.status == status}


# ---------- o caso que bate ----------
def test_publico_que_bate_com_a_origem_nao_tem_divergencia(base):
    res = verifica_publico.verificar(*base)
    assert res.divergencias == 0 and res.nao_verificados == 0
    assert all(lin.status == OK for lin in res.linhas)
    assert {lin.verificacao for lin in res.linhas} == {"origem", "findings", "inferencia", "contagens", "cpf"}


def test_confere_uma_contagem_por_tipo_de_fato(base):
    res = verifica_publico.verificar(*base)
    itens = {lin.item for lin in res.linhas if lin.verificacao == "contagens"}
    assert {"fatos de deputado", "fatos de votacao", "n_findings", "janela de votos"} <= itens


def test_main_sai_com_0_e_imprime_o_resumo(base, capsys):
    codigo = verifica_publico.main(["--origem", str(base[0]), "--publico", str(base[1])])
    saida = capsys.readouterr().out
    assert codigo == 0 and "0 com divergência" in saida and "DIVERGE" not in saida


# ---------- hash da origem ----------
def test_hash_errado_no_meta_diverge(par):
    meta(par[1], "origem_sha256", "0" * 64)
    res = verifica_publico.verificar(*par)
    assert por_status(res, DIVERGE) == {"origem"}


def test_origem_alterada_depois_de_publicar_diverge_no_hash_e_nas_contagens(par):
    sql(par[0], "DELETE FROM fact WHERE tipo = 'votacao' AND chave = (SELECT min(chave) FROM fact WHERE tipo = 'votacao')")
    res = verifica_publico.verificar(*par)
    assert {"origem", "contagens"} <= por_status(res, DIVERGE)
    assert verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])]) == 1


def test_hash_confere_com_o_sha256_do_arquivo_de_origem(base):
    res = verifica_publico.verificar(*base)
    lin = next(lin for lin in res.linhas if lin.verificacao == "origem")
    assert lin.esperado == lin.obtido == hashlib.sha256(base[0].read_bytes()).hexdigest()


# ---------- findings ----------
def test_finding_a_menos_no_publico_diverge(par):
    sql(par[1], "DELETE FROM finding WHERE id = (SELECT min(id) FROM finding)")
    res = verifica_publico.verificar(*par)
    assert "findings" in por_status(res, DIVERGE)
    lin = next(lin for lin in res.linhas if lin.status == DIVERGE and lin.verificacao == "findings")
    assert "faltam no público" in lin.detalhe


def test_finding_a_mais_no_publico_diverge(par):
    sql(par[1], "INSERT INTO finding SELECT 'extra-' || id, deputado_id, regra, cf, payload, explanation "
                "FROM finding LIMIT 1")
    res = verifica_publico.verificar(*par)
    lin = next(lin for lin in res.linhas if lin.status == DIVERGE and lin.verificacao == "findings")
    assert "a mais no público" in lin.detalhe


def test_finding_com_cf_diferente_diverge(par):
    sql(par[1], "UPDATE finding SET cf = cf / 2 WHERE id = (SELECT min(id) FROM finding)")
    res = verifica_publico.verificar(*par)
    lin = next(lin for lin in res.linhas if lin.status == DIVERGE and lin.verificacao == "findings")
    assert "conteúdo diferente" in lin.detalhe


def test_finding_com_explicacao_diferente_diverge(par):
    sql(par[1], "UPDATE finding SET explanation = '{}'::JSON WHERE id = (SELECT min(id) FROM finding)")
    assert "findings" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_inferencia_sem_uma_linha_diverge(par):
    sql(par[1], "DELETE FROM inferencia WHERE rowid = (SELECT min(rowid) FROM inferencia)")
    assert "inferencia" in por_status(verifica_publico.verificar(*par), DIVERGE)


# ---------- contagens de publicacao_meta ----------
def test_contagem_de_fatos_por_tipo_errada_no_meta_diverge(par):
    contagem = meta_de(par[1], "contagem_por_tipo")
    contagem["deputado"] += 1
    meta(par[1], "contagem_por_tipo", contagem)
    res = verifica_publico.verificar(*par)
    ruins = [lin for lin in res.linhas if lin.status == DIVERGE]
    assert [(lin.verificacao, lin.item, lin.obtido, lin.esperado) for lin in ruins] == [
        ("contagens", "fatos de deputado", str(contagem["deputado"]), str(contagem["deputado"] - 1))]


def test_n_findings_errado_no_meta_diverge(par):
    meta(par[1], "n_findings", meta_de(par[1], "n_findings") + 5)
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_n_fatos_origem_errado_no_meta_diverge(par):
    meta(par[1], "n_fatos_origem", 1)
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_fatos_publicados_que_nao_batem_com_o_arquivo_divergem(par):
    publicados = meta_de(par[1], "fatos_publicados_por_tipo")
    publicados["votacao"] -= 1
    meta(par[1], "fatos_publicados_por_tipo", publicados)
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_janela_de_votos_errada_no_meta_diverge(par):
    janela = meta_de(par[1], "janela_votos")
    janela["n_votacoes"] += 3
    meta(par[1], "janela_votos", janela)
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_cobertura_por_fonte_errada_no_meta_diverge(par):
    cobertura = meta_de(par[1], "cobertura_fontes")
    cobertura[0]["n_fatos"] += 1
    meta(par[1], "cobertura_fontes", cobertura)
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_n_nos_e_n_arestas_conferem_com_o_grafo_do_arquivo(par):
    meta(par[1], "n_nos", meta_de(par[1], "n_nos") + 1)
    res = verifica_publico.verificar(*par)
    assert [lin.item for lin in res.linhas if lin.status == DIVERGE] == ["n_nos"]


def test_chave_ausente_no_meta_e_nao_verificado_e_nao_reprova(par):
    sql(par[1], "DELETE FROM publicacao_meta WHERE chave = 'janela_votos'")
    res = verifica_publico.verificar(*par)
    assert res.divergencias == 0 and por_status(res, NAO_VERIFICADO) == {"contagens"}
    assert verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])]) == 0


def test_hash_ausente_no_meta_e_nao_verificado(par):
    sql(par[1], "DELETE FROM publicacao_meta WHERE chave = 'origem_sha256'")
    res = verifica_publico.verificar(*par)
    assert por_status(res, NAO_VERIFICADO) == {"origem"} and res.divergencias == 0


# ---------- CPF íntegro ----------
def test_cpf_integro_plantado_no_publico_diverge_sem_imprimir_o_valor(par, capsys):
    cpf = cpf_ok("123456789")
    sql(par[1], "INSERT INTO fact SELECT tipo, 'plantado', "
                f"json_object('descricao', 'parecer {cpf}'), fonte, 'plantado', url, coletado_em "
                "FROM fact WHERE tipo = 'votacao' LIMIT 1")
    res = verifica_publico.verificar(*par)
    assert "cpf" in por_status(res, DIVERGE)
    codigo = verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])])
    saida = capsys.readouterr()
    assert codigo == 1 and "CPF" in saida.out
    assert cpf not in saida.out + saida.err and cpf not in repr(res.linhas)


def test_cpf_integro_numa_tabela_materializada_tambem_diverge(par):
    cpf = cpf_ok("987654321")
    sql(par[1], f"INSERT INTO graph_node VALUES ('pessoa:x', '{{\"rotulo\": \"{cpf}\"}}')")
    assert "cpf" in por_status(verifica_publico.verificar(*par), DIVERGE)


# ---------- entradas ruins ----------
def test_banco_que_nao_foi_gerado_por_publicar_diverge_numa_unica_linha(base):
    res = verifica_publico.verificar(base[0], base[0])  # a origem não é um banco público
    assert res.divergencias == 1 and len(res.linhas) == 1
    assert "make publicar" in res.linhas[0].detalhe


@pytest.mark.parametrize("faltando", ["origem", "publico"])
def test_arquivo_inexistente_e_erro_de_uso(base, tmp_path, faltando, capsys):
    args = {"origem": str(base[0]), "publico": str(base[1])}
    args[faltando] = str(tmp_path / "nao-existe.duckdb")
    with pytest.raises(SystemExit) as e:
        verifica_publico.main(["--origem", args["origem"], "--publico", args["publico"]])
    assert e.value.code == 2 and "nao-existe" in capsys.readouterr().err


def test_verificacao_nao_altera_a_origem_nem_o_publico(par):
    antes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in par]
    verifica_publico.verificar(*par)
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in par] == antes


def test_modulo_nao_importa_camada_a_direita_nem_o_motor():
    """scripts/ pode ler repo/ e ingest/; a conferência não usa engine, graph, api nem publicar
    (senão deixaria de ser independente do código que gerou o arquivo)."""
    arvore = ast.parse(Path(verifica_publico.__file__).read_text(encoding="utf-8"))
    importados = {n.module.split(".")[0] for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom) and n.module}
    importados |= {a.name.split(".")[0] for n in ast.walk(arvore) if isinstance(n, ast.Import) for a in n.names}
    assert not importados & {"engine", "graph", "api", "publicar", "web"}
