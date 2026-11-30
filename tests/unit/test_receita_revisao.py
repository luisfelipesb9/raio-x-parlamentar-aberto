"""Achados da revisão do PR da Receita em massa: Range do Nextcloud, tentativas, tamanho final, log sem
token, CPF sempre mascarado, BOM/NUL, razão social ausente, cache de sha256, recuo de competência."""
from __future__ import annotations

import hashlib
import json
import logging

import httpx
import pytest

from tests.unit.receita_zips import (
    COMPETENCIA,
    cnpj,
    cpf_valido,
    empresa,
    estab,
    montar_competencia,
    socio,
    zip_com,
)
from tests.unit.test_receita_download import BASE, Servidor, _conteudos, _prov

A = cnpj("11222333")


def _manifest(tmp_path):
    return json.loads((tmp_path / "raw" / "rfb" / "receita" / COMPETENCIA / "manifest.json")
                      .read_text(encoding="utf-8"))


def test_206_com_o_arquivo_inteiro_a_partir_do_byte_zero_reabre_o_part_do_zero(tmp_path):
    """O Nextcloud real responde 206 `bytes 0-N/N+1` (arquivo todo) a `Range: bytes=K-`."""
    class Nextcloud(Servidor):
        def __call__(self, req):
            self.pedidos.append((req.url.path.rsplit("/", 1)[1], req.headers.get("range")))
            corpo = self.conteudos[req.url.path.split("/public.php/dav/files/TOKEN-SECRETO-123/")[1]]
            if req.headers.get("range"):
                return httpx.Response(206, content=corpo, headers={
                    "content-range": f"bytes 0-{len(corpo) - 1}/{len(corpo)}"})
            return httpx.Response(200, content=corpo)

    srv = Nextcloud(_conteudos())
    corpo = srv.conteudos[f"{COMPETENCIA}/Socios0.zip"]
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Socios0.zip.part").write_bytes(corpo[:40])
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert (pasta / "Socios0.zip").read_bytes() == corpo  # idêntico ao oficial, sem lixo no meio
    z = next(z for z in _manifest(tmp_path)["zips"] if z["arquivo"] == "Socios0.zip")
    assert z["sha256"] == hashlib.sha256(corpo).hexdigest()


def test_content_range_que_nao_bate_com_o_part_descarta_o_part_e_tenta_de_novo(tmp_path):
    srv = Servidor(_conteudos())
    caminho = f"{COMPETENCIA}/Socios0.zip"
    corpo = srv.conteudos[caminho]
    srv.falhas[caminho] = [httpx.Response(206, content=corpo[10:], headers={
        "content-range": f"bytes 10-{len(corpo) - 1}/{len(corpo)}"})]
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Socios0.zip.part").write_bytes(corpo[:40])
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert (pasta / "Socios0.zip").read_bytes() == corpo
    assert [r for c, r in srv.pedidos if c == caminho] == ["bytes=40-", None]


def test_tamanho_final_diferente_do_anunciado_nao_e_renomeado(tmp_path):
    srv = Servidor(_conteudos())
    caminho = f"{COMPETENCIA}/Socios0.zip"
    corpo = srv.conteudos[caminho]
    srv.falhas[caminho] = [httpx.Response(200, content=corpo, headers={
        "content-length": str(len(corpo) + 7)}) for _ in range(6)]
    prov, _ = _prov(tmp_path, srv)
    with pytest.raises(RuntimeError, match="Socios0.zip"):
        prov.buscar([A], reusar_raw=False)
    assert not (tmp_path / "zips" / COMPETENCIA / "Socios0.zip").exists()


def test_o_contador_de_tentativas_zera_quando_ha_progresso(tmp_path):
    srv = Servidor(_conteudos())
    caminho = f"{COMPETENCIA}/Estabelecimentos0.zip"
    corpo = srv.conteudos[caminho]
    original = srv.__call__
    quedas = {"n": 0}

    class Pedaco(httpx.SyncByteStream):
        def __init__(self, dados):
            self.dados = dados

        def __iter__(self):
            yield self.dados
            raise httpx.ReadError("caiu")

    def handler(req):
        if req.url.path.endswith("Estabelecimentos0.zip") and quedas["n"] < 5:
            quedas["n"] += 1
            ini = int(req.headers["range"][6:-1]) if req.headers.get("range") else 0
            srv.pedidos.append((caminho, req.headers.get("range")))
            return httpx.Response(206 if ini else 200, stream=Pedaco(corpo[ini:ini + 8]), headers={
                "content-range": f"bytes {ini}-{len(corpo) - 1}/{len(corpo)}"} if ini else {})
        return original(req)

    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", competencia=COMPETENCIA, base_url=BASE, particoes=(0,),
        client=httpx.Client(transport=httpx.MockTransport(handler)), raw_dir=tmp_path / "raw",
        dormir=lambda s: None, max_tentativas=3)
    prov.buscar([A], reusar_raw=False)  # 5 quedas seguidas, mas cada uma com progresso: não aborta
    assert (tmp_path / "zips" / COMPETENCIA / "Estabelecimentos0.zip").read_bytes() == corpo


def test_progresso_vai_ao_log_do_pipeline_e_o_token_nunca_aparece_em_log(tmp_path, caplog):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    linhas: list[str] = []
    srv = Servidor(_conteudos())
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", competencia=COMPETENCIA, base_url=BASE, particoes=(0,),
        client=srv.client(), raw_dir=tmp_path / "raw", dormir=lambda s: None, log=linhas.append)
    with caplog.at_level(logging.DEBUG):
        prov.buscar([A], reusar_raw=False)
    assert any("Empresas0.zip" in ln for ln in linhas)
    tudo = "\n".join(linhas) + caplog.text + "".join(r.getMessage() for r in caplog.records)
    assert "TOKEN-SECRETO" not in tudo


def test_cpf_de_socio_e_sempre_gravado_como_asteriscos_e_seis_digitos_do_meio(tmp_path):
    cpf = cpf_valido("987654321")
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA, empresas=[[empresa("11222333", "X")], []],
        estabs=[[estab("11222333")], []],
        socios=[[socio("11222333", "2", "UM", "***581507**"), socio("11222333", "2", "DOIS", cpf),
                 socio("11222333", "2", "TRES", "***58150***"),
                 socio("11222333", "2", "QUATRO", "***********")], []])
    from tests.unit.test_receita_mensal import _prov as prov_
    res = prov_(tmp_path).buscar([A], reusar_raw=False)
    docs = {f.atributos["nome"]: f.atributos["cpf_cnpj"] for f in res.fatos if f.tipo == "socio"}
    assert docs == {"UM": "***581507**", "DOIS": "***" + cpf[3:9] + "**", "TRES": None, "QUATRO": None}


def test_bom_e_nul_no_csv_sao_descartados(tmp_path):
    pasta = tmp_path / "zips" / COMPETENCIA
    montar_competencia(pasta, empresas=[[], []], estabs=[[estab("11222333")], []],
                       socios=[[], []])
    zip_com(pasta / "Empresas0.zip", ["ï»¿" + empresa("11222333", "COM\x00 BOM LTDA")])
    from tests.unit.test_receita_mensal import _prov as prov_
    res = prov_(tmp_path).buscar([A], reusar_raw=False)
    e = next(f for f in res.fatos if f.tipo == "empresa")
    assert e.atributos["razao_social"] == "COM BOM LTDA"


def test_empresa_sem_razao_social_grava_none_e_conta_no_relatorio(tmp_path):
    montar_competencia(
        tmp_path / "zips" / COMPETENCIA, empresas=[[], []], estabs=[[estab("11222333")], []],
        socios=[[], []])
    from tests.unit.test_receita_mensal import _prov as prov_
    res = prov_(tmp_path).buscar([A], reusar_raw=False)
    e = next(f for f in res.fatos if f.tipo == "empresa")
    assert e.atributos["razao_social"] is None
    assert res.relatorio["empresas_sem_razao_social"] == 1


def test_filtrado_gravado_com_outras_particoes_nao_e_reaproveitado(tmp_path):
    from tests.unit.test_receita_mensal import _pasta
    from tests.unit.test_receita_mensal import _prov as prov_
    _pasta(tmp_path)
    prov_(tmp_path).buscar([A], reusar_raw=False)
    res = prov_(tmp_path, particoes=(0,)).buscar([A], reusar_raw=True)
    assert res.relatorio["reusado_do_disco"] is False


def test_sha256_de_zip_baixado_sai_do_download_e_o_de_zip_no_disco_e_cacheado(tmp_path, monkeypatch):
    from sources import manifest as m
    chamadas: list[str] = []
    real = m.sha256_arquivo
    monkeypatch.setattr(m, "sha256_arquivo", lambda c: chamadas.append(c.name) or real(c))
    prov, _ = _prov(tmp_path, Servidor(_conteudos()))
    prov.buscar([A], reusar_raw=False)
    assert [c for c in chamadas if c.endswith(".zip")] == []  # baixou: hash veio do próprio download
    z = next(z for z in _manifest(tmp_path)["zips"] if z["arquivo"] == "Empresas0.zip")
    assert z["sha256"] == hashlib.sha256(
        (tmp_path / "zips" / COMPETENCIA / "Empresas0.zip").read_bytes()).hexdigest()
    # zips já no disco, mesma (tamanho, mtime): o hash vem do manifesto anterior, sem reler
    prov2, _ = _prov(tmp_path, Servidor({}), baixar=False)
    prov2.buscar([A], reusar_raw=False)
    assert [c for c in chamadas if c.endswith(".zip")] == []


def test_zip_no_disco_sem_cache_tem_o_hash_calculado(tmp_path, monkeypatch):
    from sources import manifest as m
    chamadas: list[str] = []
    real = m.sha256_arquivo
    monkeypatch.setattr(m, "sha256_arquivo", lambda c: chamadas.append(c.name) or real(c))
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    for caminho, corpo in _conteudos().items():
        (pasta / caminho.split("/")[1]).write_bytes(corpo)
    prov, _ = _prov(tmp_path, Servidor({}), baixar=False)
    prov.buscar([A], reusar_raw=False)
    assert sorted(c for c in chamadas if c.endswith(".zip")) == sorted(
        n for n in (p.name for p in pasta.glob("*.zip")))


def test_competencia_publicada_pela_metade_recua_para_o_mes_anterior(tmp_path):
    from datetime import date

    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    nov = {k: v for k, v in _conteudos("2026-11").items() if k.endswith("Qualificacoes.zip")}
    srv = Servidor({**nov, **_conteudos("2026-10")})  # nov só tem Qualificacoes; o resto dá 404
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", base_url=BASE, client=srv.client(), particoes=(0,),
        hoje=date(2026, 11, 30), raw_dir=tmp_path / "raw", dormir=lambda s: None)
    res = prov.buscar([A], reusar_raw=False)
    assert res.relatorio["competencia"] == "2026-10"


def test_competencia_pedida_publicada_pela_metade_nao_recua_e_da_erro(tmp_path):
    nov = {k: v for k, v in _conteudos().items() if k.endswith("Qualificacoes.zip")}
    prov, _ = _prov(tmp_path, Servidor(nov))
    with pytest.raises(FileNotFoundError, match="Empresas0.zip"):
        prov.buscar([A], reusar_raw=False)

