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

from contracts import Fact
from publicar import publicar
from repo.store import Store
from scripts import seed_demo, verifica_publico
from scripts.verifica import DIVERGE, NAO_VERIFICADO, OK

HOJE = date(2026, 11, 26)
LIMITES = {"grafo", "vinculos"}  # conferências que o verificador declara não fazer (conteúdo do grafo e dos vínculos)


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
    assert res.divergencias == 0
    assert all(lin.status == OK for lin in res.linhas if lin.verificacao not in LIMITES)
    assert {lin.verificacao for lin in res.linhas} == {
        "origem", "tabelas", "findings", "inferencia", "contagens", "fatos", "cpf"} | LIMITES


def test_o_que_nao_e_conferido_sai_como_limite_declarado_e_nao_como_ok(base):
    res = verifica_publico.verificar(*base)
    limites = [lin for lin in res.linhas if lin.status == NAO_VERIFICADO]
    assert {lin.verificacao for lin in limites} == LIMITES and res.nao_verificados == len(limites) == 2
    assert any("graph_node" in lin.item for lin in limites) and any("entity_link" in lin.item for lin in limites)
    assert "graph_node" in verifica_publico.renderizar_tabela(res)


def test_confere_uma_contagem_por_tipo_de_fato(base):
    res = verifica_publico.verificar(*base)
    itens = {lin.item for lin in res.linhas if lin.verificacao == "contagens"}
    assert {"fatos de deputado", "fatos de votacao", "n_findings", "janela de votos"} <= itens


def test_main_sai_com_0_e_imprime_o_resumo(base, capsys):
    codigo = verifica_publico.main(["--origem", str(base[0]), "--publico", str(base[1])])
    saida = capsys.readouterr().out
    assert codigo == 0 and "0 com divergência" in saida and "2 não verificadas" in saida and "DIVERGE" not in saida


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


CHAVES_DO_META = ["contract_version", "gerado_em", "grafo_em", "origem_sha256", "n_fatos_origem", "contagem_por_tipo",
                  "fatos_publicados_por_tipo", "tipos_integrais", "cobertura_fontes", "janela_votos", "n_deputados",
                  "n_findings", "n_nos", "n_arestas"]


def test_o_meta_do_publicar_traz_todas_as_chaves_que_o_verificador_exige(base):
    con = duckdb.connect(str(base[1]), read_only=True)
    assert {r[0] for r in con.execute("SELECT chave FROM publicacao_meta").fetchall()} == set(CHAVES_DO_META)
    con.close()


@pytest.mark.parametrize("chave", [c for c in CHAVES_DO_META if c != "gerado_em"])
def test_chave_ausente_no_meta_diverge_porque_o_publicar_sempre_a_grava(par, chave):
    sql(par[1], f"DELETE FROM publicacao_meta WHERE chave = '{chave}'")
    res = verifica_publico.verificar(*par)
    assert res.divergencias >= 1 and res.nao_verificados == 2  # só os limites declarados ficam sem conferir
    assert verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])]) == 1


def test_meta_sem_gerado_em_nao_e_publico_gerado_por_publicar(par):
    sql(par[1], "DELETE FROM publicacao_meta WHERE chave = 'gerado_em'")
    assert verifica_publico.verificar(*par).divergencias >= 1


def test_chave_do_meta_com_tipo_errado_diverge_sem_quebrar(par):
    meta(par[1], "contagem_por_tipo", "oops")
    assert "contagens" in por_status(verifica_publico.verificar(*par), DIVERGE)


# ---------- findings e inferência: multiconjunto e conteúdo completo ----------
def test_finding_duplicado_no_publico_diverge(par):
    sql(par[1], "INSERT INTO finding SELECT * FROM finding WHERE id = (SELECT min(id) FROM finding)")
    res = verifica_publico.verificar(*par)
    assert "findings" in por_status(res, DIVERGE)
    assert any("a mais no público" in lin.detalhe for lin in res.linhas if lin.verificacao == "findings")


def test_inferencia_duplicada_diverge(par):
    sql(par[1], "INSERT INTO inferencia SELECT * FROM inferencia WHERE rowid = (SELECT min(rowid) FROM inferencia)")
    assert "inferencia" in por_status(verifica_publico.verificar(*par), DIVERGE)


@pytest.mark.parametrize("campo", ["conclusao", "nivel", "categoria"])
def test_campo_do_payload_da_inferencia_alterado_diverge(par, campo):
    sql(par[1], f"UPDATE inferencia SET payload = json_merge_patch(payload, '{{\"{campo}\": \"adulterado\"}}') "
                "WHERE rowid = (SELECT min(rowid) FROM inferencia)")
    assert "inferencia" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_inferencia_nao_leva_evidencias_de_proposito_e_isso_nao_diverge(base):
    """`publicar` grava a inferência sem as evidências (o regressivo só lê id, regra, deputado e CF)."""
    con = duckdb.connect(str(base[1]), read_only=True)
    assert con.execute("SELECT count(*) FROM inferencia WHERE json_array_length(payload->'evidencias') > 0"
                       ).fetchone()[0] == 0
    con.close()
    assert "inferencia" not in por_status(verifica_publico.verificar(*base), DIVERGE)


def test_mesmo_json_com_outra_formatacao_nao_e_divergencia(par):
    con = duckdb.connect(str(par[1]))
    antes = con.execute("SELECT payload::VARCHAR FROM finding ORDER BY id LIMIT 1").fetchone()[0]
    novo = antes.replace('","', '", "').replace('":', '": ')
    con.execute("UPDATE finding SET payload = ?::JSON WHERE id = (SELECT min(id) FROM finding)", [novo])
    depois = con.execute("SELECT payload::VARCHAR FROM finding ORDER BY id LIMIT 1").fetchone()[0]
    con.execute("CHECKPOINT")
    con.close()
    assert depois != antes  # o texto mudou de verdade (senão o teste não prova nada)
    assert "findings" not in por_status(verifica_publico.verificar(*par), DIVERGE)


# ---------- conteúdo dos fatos ----------
def test_deputado_apagado_do_publico_diverge_mesmo_com_o_meta_ajustado(par):
    sql(par[1], "DELETE FROM fact WHERE tipo = 'deputado' AND chave = (SELECT min(chave) FROM fact WHERE tipo = 'deputado')")
    publicados = meta_de(par[1], "fatos_publicados_por_tipo")
    publicados["deputado"] -= 1
    meta(par[1], "fatos_publicados_por_tipo", publicados)  # o meta "fecha" com o arquivo adulterado
    res = verifica_publico.verificar(*par)
    assert por_status(res, DIVERGE) == {"fatos"}
    assert verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])]) == 1


def test_nome_de_deputado_trocado_no_publico_diverge(par):
    sql(par[1], "UPDATE fact SET atributos = json_merge_patch(atributos, '{\"nome\": \"Outro Nome\"}') "
                "WHERE tipo = 'deputado' AND chave = (SELECT min(chave) FROM fact WHERE tipo = 'deputado')")
    res = verifica_publico.verificar(*par)
    assert por_status(res, DIVERGE) == {"fatos"}
    assert any("com conteúdo diferente" in lin.detalhe for lin in res.linhas if lin.status == DIVERGE)


def test_fato_integral_a_mais_no_publico_diverge(par):
    sql(par[1], "INSERT INTO fact SELECT tipo, 'extra', atributos, fonte, 'extra', url, coletado_em FROM fact "
                "WHERE tipo = 'votacao' LIMIT 1")
    assert "fatos" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_fato_nao_integral_alterado_no_publico_diverge(par):
    sql(par[1], "UPDATE fact SET atributos = json_merge_patch(atributos, '{\"valor\": 1}') "
                "WHERE tipo = 'despesa_ceap' AND chave = (SELECT min(chave) FROM fact WHERE tipo = 'despesa_ceap')")
    assert "fatos" in por_status(verifica_publico.verificar(*par), DIVERGE)


def test_fato_fora_do_corte_diverge(par):
    """Fato que nenhum finding cita e não é de tipo integral: sobra que a minimização (LGPD) não admite."""
    sql(par[1], "INSERT INTO fact SELECT 'despesa_ceap', 'sobra', atributos, fonte, 'sobra', url, coletado_em "
                "FROM fact WHERE tipo = 'votacao' LIMIT 1")
    res = verifica_publico.verificar(*par)
    assert any("fora do corte" in lin.item for lin in res.linhas if lin.status == DIVERGE)


def test_evidencia_de_finding_sem_o_fato_no_publico_diverge(par):
    con = duckdb.connect(str(par[1]))
    tipo, id_oficial = con.execute(
        "SELECT json_extract_string(e, '$.tipo'), json_extract_string(e, '$.id_oficial') FROM (SELECT unnest("
        "from_json(json_extract(payload, '$.evidencias'), '[\"JSON\"]')) AS e FROM finding) "
        "WHERE json_extract_string(e, '$.tipo') NOT IN ('deputado','votacao','voto','proposicao','autoria',"
        "'candidatura','sancao') LIMIT 1").fetchone()
    con.close()
    sql(par[1], f"DELETE FROM fact WHERE tipo = '{tipo}' AND id_oficial = '{id_oficial}'")
    assert any("evidências" in lin.item for lin in verifica_publico.verificar(*par).linhas if lin.status == DIVERGE)


def test_tipos_integrais_vem_do_meta_e_ausente_diverge(par):
    sql(par[1], "DELETE FROM publicacao_meta WHERE chave = 'tipos_integrais'")
    res = verifica_publico.verificar(*par)
    assert any(lin.verificacao == "fatos" and lin.status == DIVERGE for lin in res.linhas)


def test_voto_de_votacao_simbolica_fica_de_fora_do_publico_e_isso_e_esperado(tmp_path):
    origem, publico = tmp_path / "o.duckdb", tmp_path / "p.duckdb"
    seed_demo.gerar(origem)
    s = Store(origem)
    s.upsert_facts([
        Fact(tipo="votacao", chave="SIMB1", atributos={"nominal": False, "data": "2025-03-01"}, fonte="demo_ficticio",
             id_oficial="SIMB1", url="https://demo.invalid/v/SIMB1"),
        Fact(tipo="voto", chave="SIMB1:9900001", atributos={"votacao_id": "SIMB1", "deputado_id": "9900001", "voto": "Sim"},
             fonte="demo_ficticio", id_oficial="SIMB1:9900001", url="https://demo.invalid/voto/SIMB1")])
    s.con.close()
    publicar(origem, publico, hoje=HOJE)
    res = verifica_publico.verificar(origem, publico)
    assert res.divergencias == 0, [(lin.item, lin.detalhe) for lin in res.linhas if lin.status == DIVERGE]
    con = duckdb.connect(str(publico), read_only=True)
    assert con.execute("SELECT count(*) FROM fact WHERE tipo = 'voto' AND chave = 'SIMB1:9900001'").fetchone()[0] == 0
    con.close()


# ---------- tabelas do arquivo ----------
def test_tabela_extra_no_publico_diverge(par):
    sql(par[1], "CREATE TABLE despesa_ceap_crua AS SELECT * FROM fact WHERE false")
    res = verifica_publico.verificar(*par)
    lin = next(lin for lin in res.linhas if lin.verificacao == "tabelas")
    assert lin.status == DIVERGE and "despesa_ceap_crua" in lin.detalhe


def test_tabela_faltando_no_publico_diverge_sem_quebrar(par):
    sql(par[1], "DROP TABLE entity_link")
    res = verifica_publico.verificar(*par)
    lin = next(lin for lin in res.linhas if lin.verificacao == "tabelas")
    assert lin.status == DIVERGE and "entity_link" in lin.detalhe


def test_view_extra_no_publico_diverge(par):
    sql(par[1], "CREATE VIEW v_extra AS SELECT * FROM fact")
    assert "tabelas" in por_status(verifica_publico.verificar(*par), DIVERGE)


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
def test_banco_que_nao_foi_gerado_por_publicar_diverge(base):
    res = verifica_publico.verificar(base[0], base[0])  # a origem não é um banco público
    assert res.divergencias == 1
    assert "make publicar" in next(lin for lin in res.linhas if lin.status == DIVERGE).detalhe


@pytest.mark.parametrize("faltando", ["origem", "publico"])
def test_arquivo_inexistente_e_erro_de_uso(base, tmp_path, faltando, capsys):
    args = {"origem": str(base[0]), "publico": str(base[1])}
    args[faltando] = str(tmp_path / "nao-existe.duckdb")
    with pytest.raises(SystemExit) as e:
        verifica_publico.main(["--origem", args["origem"], "--publico", args["publico"]])
    assert e.value.code == 2 and "nao-existe" in capsys.readouterr().err


def test_id_de_finding_com_cpf_nao_aparece_na_saida(par, capsys):
    cpf = cpf_ok("246813579")
    sql(par[1], f"INSERT INTO finding SELECT 'R01:{cpf}', deputado_id, regra, cf, payload, explanation "
                "FROM finding LIMIT 1")
    res = verifica_publico.verificar(*par)
    assert "findings" in por_status(res, DIVERGE)
    codigo = verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])])
    saida = capsys.readouterr()
    formatado = f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"
    assert codigo == 1 and "mascarado" in saida.out
    assert cpf not in saida.out + saida.err + repr(res.linhas) and formatado not in saida.out


def test_chave_de_fato_com_cpf_nao_aparece_na_saida(par, capsys):
    cpf = cpf_ok("135792468")
    sql(par[1], "INSERT INTO fact SELECT tipo, '" + cpf + "', atributos, fonte, id_oficial, url, coletado_em "
                "FROM fact WHERE tipo = 'votacao' LIMIT 1")
    res = verifica_publico.verificar(*par)
    verifica_publico.main(["--origem", str(par[0]), "--publico", str(par[1])])
    assert cpf not in capsys.readouterr().out + repr(res.linhas)


def test_arquivo_que_nao_e_duckdb_e_erro_de_uso_com_mensagem_clara(base, tmp_path, capsys):
    lixo = tmp_path / "lixo.duckdb"
    lixo.write_bytes(b"isto nao e um banco duckdb" * 100)
    for origem, publico, quem in ((base[0], lixo, "público"), (lixo, base[1], "origem")):
        with pytest.raises(SystemExit) as e:
            verifica_publico.main(["--origem", str(origem), "--publico", str(publico)])
        err = capsys.readouterr().err
        assert e.value.code == 2 and "DuckDB" in err and quem in err and "Traceback" not in err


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
