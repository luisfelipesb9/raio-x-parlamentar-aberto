"""Provedor `ProvedorReceitaMensal`: lê os zips mensais do cadastro aberto de CNPJ da Receita em
streaming e devolve `empresa` e `socio` só dos CNPJs pedidos. Sem rede: zips sintéticos."""
from __future__ import annotations

import zipfile

import pytest

from tests.unit.receita_zips import (
    COMPETENCIA,
    cnpj,
    cpf_valido,
    empresa,
    estab,
    montar_competencia,
    socio,
)

BASE_A, BASE_B, BASE_ALFA, BASE_OUTRO = "11222333", "44555666", "A1B2C3D4", "99887766"
A, A2, B, ALFA, OUTRO = cnpj(BASE_A), cnpj(BASE_A, "0002"), cnpj(BASE_B), cnpj(BASE_ALFA), cnpj(BASE_OUTRO)
AUSENTE = cnpj("55667788")


def _pasta(tmp_path, **extra):
    """Duas partições de cada arquivo, com dados espalhados entre elas."""
    return montar_competencia(
        tmp_path / "zips" / COMPETENCIA,
        empresas=[[empresa(BASE_A, "PADARIA JOSÉ & FILHOS LTDA"), empresa(BASE_OUTRO, "OUTRA SA")],
                  [empresa(BASE_B, "AÇOUGUE \"BOM CORTE\" ME"), empresa(BASE_ALFA, "STARTUP ALFA LTDA")]],
        estabs=[[estab(BASE_A, "0001", "1", fantasia="PÃO QUENTE", situacao="2", municipio="4123"),
                 estab(BASE_A, "0002", "2", situacao="08", inicio="00000000"),
                 estab(BASE_OUTRO, "0001")],
                [estab(BASE_B, "0001", "1", situacao="4", municipio="7107", inicio="20010101"),
                 estab(BASE_ALFA, "0001", "1", cnae="6201501", uf="SP", situacao="3")]],
        socios=[[socio(BASE_A, "2", "JOSÉ DA SILVA", "***581507**", "49", "20150620"),
                 socio(BASE_A, "2", "JOSÉ DA SILVA", "***581507**", "22", "20160101"),
                 socio(BASE_OUTRO, "2", "NINGUÉM PEDIU")],
                [socio(BASE_B, "1", "HOLDING DO NORTE S/A", cnpj("12345678"), "22", "20000101"),
                 socio(BASE_B, "3", "JOHN SMITH", "00000000000", "99", "20180202"),
                 socio(BASE_ALFA, "2", "ANA LÚCIA", "***123456**", "05", "00000000")]],
        **extra)


def _prov(tmp_path, **kw):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    kw.setdefault("competencia", COMPETENCIA)
    kw.setdefault("baixar", False)
    kw.setdefault("particoes", (0, 1))
    kw.setdefault("raw_dir", tmp_path / "raw")
    return ProvedorReceitaMensal(tmp_path / "zips", **kw)


def _por(res, tipo):
    return [f for f in res.fatos if f.tipo == tipo]


def test_so_os_cnpjs_pedidos_viram_empresa_e_a_marca_em_massa():
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    assert ProvedorReceitaMensal.em_massa is True


def test_empresa_traz_os_atributos_no_mesmo_formato_da_brasilapi(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, B], reusar_raw=False)
    emp = {f.chave: f for f in _por(res, "empresa")}
    assert set(emp) == {A, B}  # OUTRO existe nos zips mas não foi pedido
    a = emp[A]
    assert a.atributos == {
        "razao_social": "PADARIA JOSÉ & FILHOS LTDA", "situacao": "ATIVA", "cnae": "4711301",
        "municipio_ibge": None, "municipio_nome": "MONTES CLAROS", "nome_fantasia": "PÃO QUENTE",
        "uf": "MG", "abertura": "2010-03-15", "matriz": True, "competencia": COMPETENCIA}
    assert (a.fonte, a.id_oficial) == ("receita_dados_abertos_cnpj", A)
    assert a.url == ("https://www.gov.br/receitafederal/pt-br/assuntos/orientacao-tributaria/"
                     "cadastros/consultas/dados-publicos-cnpj")
    b = emp[B].atributos
    assert b["razao_social"] == 'AÇOUGUE "BOM CORTE" ME'  # latin-1 e aspas escapadas
    assert b["situacao"] == "INAPTA" and b["municipio_nome"] == "SÃO PAULO"
    assert b["nome_fantasia"] is None


def test_cnpj_alfanumerico_e_filial_sao_chaveados_pelo_cnpj_completo(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([ALFA, A, A2], reusar_raw=False)
    emp = {f.chave: f.atributos for f in _por(res, "empresa")}
    assert set(emp) == {ALFA, A, A2}
    assert emp[ALFA]["razao_social"] == "STARTUP ALFA LTDA" and emp[ALFA]["cnae"] == "6201501"
    assert emp[ALFA]["situacao"] == "SUSPENSA" and emp[ALFA]["uf"] == "SP"
    assert emp[A]["matriz"] is True and emp[A2]["matriz"] is False
    assert emp[A2]["situacao"] == "BAIXADA" and emp[A2]["abertura"] is None  # 00000000
    assert emp[A2]["razao_social"] == "PADARIA JOSÉ & FILHOS LTDA"  # razão social é da raiz


def test_cnpj_pedido_em_minusculas_e_com_mascara_e_aceito(tmp_path):
    _pasta(tmp_path)
    mascarado = f"{ALFA[:2]}.{ALFA[2:5]}.{ALFA[5:8]}/{ALFA[8:12]}-{ALFA[12:]}".lower()
    res = _prov(tmp_path).buscar([mascarado], reusar_raw=False)
    assert [f.chave for f in _por(res, "empresa")] == [ALFA]


def test_cnpj_que_nao_esta_nos_arquivos_vai_para_nao_encontrados_sem_fato_nem_erro(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, AUSENTE], reusar_raw=False)
    assert res.nao_encontrados == [AUSENTE] and res.indisponiveis == []
    assert {f.id_oficial for f in res.fatos} == {A}


def test_socios_pf_pj_estrangeiro_e_repetidos(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, B, ALFA], reusar_raw=False)
    s = {f.chave: f for f in _por(res, "socio")}
    assert set(s) == {f"{A}:JOSE DA SILVA", f"{A}:JOSE DA SILVA#2",
                      f"{B}:HOLDING DO NORTE S/A", f"{B}:JOHN SMITH", f"{ALFA}:ANA LUCIA"}
    jose, jose2 = s[f"{A}:JOSE DA SILVA"], s[f"{A}:JOSE DA SILVA#2"]
    assert jose.atributos == {
        "cnpj": A, "nome": "JOSÉ DA SILVA", "cpf_cnpj": "***581507**",
        "qualificacao": "Sócio-Administrador", "tipo_socio": "PF", "entrada": "2015-06-20"}
    assert jose2.atributos["qualificacao"] == "Sócio" and jose.id_oficial == A
    pj = s[f"{B}:HOLDING DO NORTE S/A"].atributos
    assert pj["tipo_socio"] == "PJ" and pj["cpf_cnpj"] == cnpj("12345678")
    est = s[f"{B}:JOHN SMITH"].atributos
    assert est["tipo_socio"] == "estrangeiro" and est["cpf_cnpj"] is None
    assert est["qualificacao"] == "99"  # código ausente de Qualificacoes.zip: fica o código
    assert s[f"{ALFA}:ANA LUCIA"].atributos["entrada"] is None  # 00000000


def test_socio_da_raiz_aparece_para_cada_estabelecimento_pedido(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, A2], reusar_raw=False)
    assert {f.chave for f in _por(res, "socio")} == {
        f"{c}:JOSE DA SILVA{suf}" for c in (A, A2) for suf in ("", "#2")}


def test_cpf_de_socio_sem_mascara_e_mascarado_antes_de_gravar(tmp_path):
    cpf = cpf_valido("123456789")
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA, empresas=[[empresa(BASE_A, "X")], []],
        estabs=[[estab(BASE_A)], []], socios=[[socio(BASE_A, "2", "FULANO", cpf)], []])
    res = _prov(tmp_path).buscar([A], reusar_raw=False)
    doc = _por(res, "socio")[0].atributos["cpf_cnpj"]
    assert doc == "***" + cpf[3:9] + "**" and cpf not in doc


def test_nada_de_endereco_telefone_email_representante_ou_faixa_etaria(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, B], reusar_raw=False)
    proibidos = ("contato@exemplo.test", "32211234", "DAS FLORES", "39400000", "REPRESENTANTE SECRETO",
                 "***000000**")
    blob = " ".join(f.model_dump_json() for f in res.fatos)
    assert not any(p in blob for p in proibidos)
    assert set(_por(res, "socio")[0].atributos) == {
        "cnpj", "nome", "cpf_cnpj", "qualificacao", "tipo_socio", "entrada"}


def test_o_csv_e_lido_em_streaming_nunca_com_zipfile_read(tmp_path, monkeypatch):
    _pasta(tmp_path)

    def proibido(*a, **k):
        raise AssertionError("ZipFile.read carrega a entrada inteira na memória")

    monkeypatch.setattr(zipfile.ZipFile, "read", proibido)
    res = _prov(tmp_path).buscar([A], reusar_raw=False)
    assert [f.chave for f in _por(res, "empresa")] == [A]


def test_linha_com_numero_errado_de_colunas_nao_derruba_a_rodada_e_e_contada(tmp_path):
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA,
        empresas=[[empresa(BASE_A, "OK LTDA"), '"11222333";"so duas colunas"'], []],
        estabs=[[estab(BASE_A), '"1";"2"'], []], socios=[[socio(BASE_A), '"x"'], []])
    res = _prov(tmp_path).buscar([A], reusar_raw=False)
    assert [f.chave for f in _por(res, "empresa")] == [A]
    assert res.relatorio["linhas_tortas"] == 3


def test_linhas_tortas_demais_abortam_a_rodada(tmp_path):
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA, empresas=[['"a";"b"'] * 6, []],
        estabs=[[estab(BASE_A)], []], socios=[[], []])
    with pytest.raises(RuntimeError, match="linhas"):
        _prov(tmp_path, max_linhas_tortas=5).buscar([A], reusar_raw=False)


def test_zip_ausente_sem_baixar_da_erro_claro_com_o_nome_do_arquivo(tmp_path):
    pasta = _pasta(tmp_path)
    (pasta / "Socios1.zip").unlink()
    with pytest.raises(FileNotFoundError, match="Socios1.zip"):
        _prov(tmp_path).buscar([A], reusar_raw=False)


def test_zip_corrompido_da_erro_claro(tmp_path):
    pasta = _pasta(tmp_path)
    (pasta / "Empresas0.zip").write_bytes(b"isto nao e um zip")
    with pytest.raises(RuntimeError, match="Empresas0.zip"):
        _prov(tmp_path).buscar([A], reusar_raw=False)


def test_relatorio_do_provedor_conta_pedidos_zips_e_competencia(tmp_path):
    _pasta(tmp_path)
    res = _prov(tmp_path).buscar([A, B, AUSENTE], reusar_raw=False)
    assert res.relatorio["competencia"] == COMPETENCIA
    assert res.relatorio["cnpjs_pedidos"] == 3
    assert res.relatorio["zips_lidos"] == 8  # 2+2+2 partições + Qualificacoes + Municipios
    assert res.relatorio["reusado_do_disco"] is False


def test_competencias_completas_no_disco_ignora_pasta_incompleta_ou_com_outro_nome(tmp_path):
    _pasta(tmp_path)
    incompleta = tmp_path / "zips" / "2026-12"
    incompleta.mkdir()
    (incompleta / "Qualificacoes.zip").write_bytes(b"")  # zip vazio/inválido
    (tmp_path / "zips" / "lixo").mkdir()
    assert _prov(tmp_path).competencias_completas_no_disco() == [COMPETENCIA]
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    assert ProvedorReceitaMensal(tmp_path / "nao-existe", baixar=False).competencias_completas_no_disco() == []
