"""Persistência do filtrado (JSON Lines + manifesto) e `reusar_raw` sem reler os zips."""
from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest

from tests.unit.receita_zips import COMPETENCIA, cnpj, empresa, estab, montar_competencia, socio
from tests.unit.test_receita_mensal import (
    A2,
    AUSENTE,
    BASE_A,
    BASE_B,
    OUTRO,
    A,
    B,
    _pasta,
    _por,
    _prov,
)


def _pasta_raw(tmp_path):
    return tmp_path / "raw" / "rfb" / "receita" / COMPETENCIA


def _jsonl(caminho):
    return [json.loads(ln) for ln in caminho.read_text(encoding="utf-8").splitlines()]


def test_grava_o_filtrado_em_jsonl_so_com_as_colunas_necessarias(tmp_path):
    _pasta(tmp_path)
    _prov(tmp_path).buscar([A, B], reusar_raw=False)
    raw = _pasta_raw(tmp_path)
    emp = _jsonl(raw / "empresas.jsonl")
    assert {e["basico"] for e in emp} == {BASE_A, BASE_B}  # OUTRO existe nos zips, não foi pedido
    est = _jsonl(raw / "estabelecimentos.jsonl")
    assert {e["cnpj"] for e in est} == {A, B}
    texto = "".join((raw / n).read_text(encoding="utf-8")
                    for n in ("empresas.jsonl", "estabelecimentos.jsonl", "socios.jsonl"))
    for proibido in ("contato@exemplo.test", "32211234", "DAS FLORES", "REPRESENTANTE SECRETO"):
        assert proibido not in texto
    assert OUTRO not in texto and "NINGUÉM PEDIU" not in texto and "NINGU\\u00c9M" not in texto


def test_manifesto_do_filtrado_traz_competencia_zips_com_sha256_contagens_e_data(tmp_path):
    pasta = _pasta(tmp_path)
    _prov(tmp_path).buscar([A, B], reusar_raw=False)
    m = json.loads((_pasta_raw(tmp_path) / "manifest.json").read_text(encoding="utf-8"))
    assert m["competencia"] == COMPETENCIA and m["gerado_em"]
    zips = {z["arquivo"]: z for z in m["zips"]}
    assert set(zips) == {"Empresas0.zip", "Empresas1.zip", "Estabelecimentos0.zip",
                         "Estabelecimentos1.zip", "Socios0.zip", "Socios1.zip",
                         "Qualificacoes.zip", "Municipios.zip"}
    z = zips["Socios1.zip"]
    assert z["sha256"] == hashlib.sha256((pasta / "Socios1.zip").read_bytes()).hexdigest()
    assert z["bytes"] == (pasta / "Socios1.zip").stat().st_size
    assert m["contagens"] == {"empresas": 2, "estabelecimentos": 2, "socios": 4, "linhas_tortas": 0}
    assert sorted(m["cnpjs_pedidos"]) == sorted([A, B])


def test_o_manifesto_nao_guarda_o_endereco_com_token(tmp_path):
    _pasta(tmp_path)
    _prov(tmp_path, base_url="https://x.test/TOKEN-SECRETO").buscar([A], reusar_raw=False)
    assert "TOKEN-SECRETO" not in (_pasta_raw(tmp_path) / "manifest.json").read_text(encoding="utf-8")


def test_arquivos_do_filtrado_entram_no_manifesto_geral_do_bruto(tmp_path):
    _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    geral = json.loads((tmp_path / "raw" / "manifest.json").read_text(encoding="utf-8"))
    achados = {(i["fonte"], i["arquivo"]) for i in geral["arquivos"]}
    assert ("rfb", f"receita/{COMPETENCIA}/empresas.jsonl") in achados


def test_reusar_raw_monta_os_fatos_do_disco_sem_os_zips(tmp_path):
    pasta = _pasta(tmp_path)
    antes = _prov(tmp_path).buscar([A, A2, B, AUSENTE], reusar_raw=False)
    for z in pasta.glob("*.zip"):  # o usuário apagou os zips: o filtrado basta
        z.unlink()
    res = _prov(tmp_path).buscar([A, B, AUSENTE], reusar_raw=True)
    assert res.relatorio["reusado_do_disco"] is True and res.relatorio["zips_lidos"] == 0
    assert res.nao_encontrados == [AUSENTE]
    esperado = {(f.tipo, f.chave) for f in antes.fatos if f.id_oficial != A2}
    assert {(f.tipo, f.chave) for f in res.fatos} == esperado
    a_antes = next(f for f in antes.fatos if f.chave == A)
    assert next(f for f in res.fatos if f.chave == A).atributos == a_antes.atributos


def test_sem_reusar_raw_os_zips_sao_relidos_mesmo_com_filtrado_no_disco(tmp_path):
    pasta = _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    for z in pasta.glob("*.zip"):
        z.unlink()
    with pytest.raises(FileNotFoundError):
        _prov(tmp_path).buscar([A], reusar_raw=False)


def test_pedido_maior_que_o_coberto_volta_aos_zips_e_passa_a_cobrir_a_uniao(tmp_path):
    pasta = _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    res = _prov(tmp_path).buscar([B], reusar_raw=True)  # B não estava coberto: relê os zips
    assert res.relatorio["reusado_do_disco"] is False and [f.chave for f in _por(res, "empresa")] == [B]
    for z in pasta.glob("*.zip"):
        z.unlink()
    assert _prov(tmp_path).buscar([A, B], reusar_raw=True).relatorio["reusado_do_disco"] is True


def test_pedido_maior_que_o_coberto_sem_zips_e_erro_claro(tmp_path):
    pasta = _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    for z in pasta.glob("*.zip"):
        z.unlink()
    with pytest.raises(FileNotFoundError, match="ausente"):
        _prov(tmp_path).buscar([B], reusar_raw=True)


def test_filtrado_corrompido_cai_para_a_leitura_dos_zips(tmp_path):
    _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    (_pasta_raw(tmp_path) / "empresas.jsonl").write_text("{isto nao e json\n", encoding="utf-8")
    res = _prov(tmp_path).buscar([A], reusar_raw=True)
    assert res.relatorio["reusado_do_disco"] is False and [f.chave for f in _por(res, "empresa")] == [A]


def test_manifesto_ilegivel_cai_para_a_leitura_dos_zips(tmp_path):
    _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    (_pasta_raw(tmp_path) / "manifest.json").write_text("[]", encoding="utf-8")
    assert _prov(tmp_path).buscar([A], reusar_raw=True).relatorio["reusado_do_disco"] is False


def test_competencia_nao_pedida_reaproveita_a_mais_recente_com_filtrado_que_cobre(tmp_path):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    pasta = _pasta(tmp_path)
    _prov(tmp_path).buscar([A], reusar_raw=False)
    for z in pasta.glob("*.zip"):
        z.unlink()
    prov = ProvedorReceitaMensal(tmp_path / "zips", baixar=False, particoes=(0, 1),
                                 raw_dir=tmp_path / "raw", hoje=date(2026, 12, 3))
    res = prov.buscar([A], reusar_raw=True)  # dez/2026 não existe; nov/2026 tem o filtrado
    assert res.relatorio["competencia"] == COMPETENCIA and res.relatorio["reusado_do_disco"] is True


def test_nada_de_cnpj_numerico_vira_alfanumerico_no_disco_e_a_ordem_dos_pedidos_nao_importa(tmp_path):
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA, empresas=[[empresa(BASE_A, "X")], []],
        estabs=[[estab(BASE_A)], []], socios=[[socio(BASE_A)], []])
    _prov(tmp_path).buscar([A], reusar_raw=False)
    res = _prov(tmp_path).buscar([cnpj(BASE_A).lower()], reusar_raw=True)
    assert [f.chave for f in _por(res, "empresa")] == [A]
