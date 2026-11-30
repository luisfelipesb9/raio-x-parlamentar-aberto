"""Download dos zips da Receita: sequencial, retomada por Range, retry, zip íntegro. Sem rede real
(httpx.MockTransport)."""
from __future__ import annotations

from datetime import date

import httpx
import pytest

from tests.unit.receita_zips import (
    COMPETENCIA,
    QUALIFICACOES,
    cnpj,
    empresa,
    estab,
    linha,
    socio,
    zip_bytes,
)

BASE = "https://servidor.exemplo.test/public.php/dav/files/TOKEN-SECRETO-123"
A = cnpj("11222333")


def _conteudos(competencia=COMPETENCIA) -> dict[str, bytes]:
    """Os 6 zips (1 partição) de uma competência, por caminho no servidor."""
    arquivos = {
        "Empresas0.zip": [empresa("11222333", "PADARIA LTDA")],
        "Estabelecimentos0.zip": [estab("11222333")],
        "Socios0.zip": [socio("11222333", nome="JOSÉ DA SILVA")],
        "Qualificacoes.zip": [linha(c, d) for c, d in QUALIFICACOES],
        "Municipios.zip": [linha("4123", "MONTES CLAROS")],
    }
    return {f"{competencia}/{n}": zip_bytes(ls) for n, ls in arquivos.items()}


class Servidor:
    """Servidor falso: respeita Range, registra requisições, injeta falhas por caminho."""

    def __init__(self, conteudos, falhas=None, ignora_range=False):
        self.conteudos, self.falhas = dict(conteudos), dict(falhas or {})
        self.ignora_range = ignora_range
        self.pedidos: list[tuple[str, str | None]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        caminho = req.url.path.removeprefix("/public.php/dav/files/TOKEN-SECRETO-123/")
        rng = req.headers.get("range")
        self.pedidos.append((caminho, rng))
        if fila := self.falhas.get(caminho):
            acao = fila.pop(0)
            if acao is not None:
                return acao
        if caminho not in self.conteudos:
            return httpx.Response(404)
        corpo = self.conteudos[caminho]
        if rng and not self.ignora_range:
            ini = int(rng.removeprefix("bytes=").split("-")[0])
            if ini >= len(corpo):
                return httpx.Response(416)
            return httpx.Response(206, content=corpo[ini:], headers={
                "content-range": f"bytes {ini}-{len(corpo) - 1}/{len(corpo)}"})
        return httpx.Response(200, content=corpo)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))


def _prov(tmp_path, servidor, **kw):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    esperas: list[float] = []
    kw.setdefault("competencia", COMPETENCIA)
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", base_url=BASE, client=servidor.client(), particoes=(0,),
        raw_dir=tmp_path / "raw", dormir=esperas.append, pausa=1.5, espera_base=2.0,
        max_tentativas=3, **kw)
    return prov, esperas


def test_baixa_os_zips_que_faltam_e_o_resultado_sai_dos_dados_baixados(tmp_path):
    srv = Servidor(_conteudos())
    prov, _ = _prov(tmp_path, srv)
    res = prov.buscar([A], reusar_raw=False)
    assert [f.chave for f in res.fatos if f.tipo == "empresa"] == [A]
    assert sorted(c for c, _ in srv.pedidos) == sorted(_conteudos())
    assert not list((tmp_path / "zips").rglob("*.part"))  # só renomeia ao fim


def test_zip_ja_completo_no_diretorio_nao_e_baixado_de_novo(tmp_path):
    srv = Servidor(_conteudos())
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Municipios.zip").write_bytes(srv.conteudos[f"{COMPETENCIA}/Municipios.zip"])
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert f"{COMPETENCIA}/Municipios.zip" not in [c for c, _ in srv.pedidos]
    assert len(srv.pedidos) == 4


def test_retoma_o_part_por_range_em_vez_de_recomecar(tmp_path):
    srv = Servidor(_conteudos())
    corpo = srv.conteudos[f"{COMPETENCIA}/Socios0.zip"]
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Socios0.zip.part").write_bytes(corpo[:40])
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert (f"{COMPETENCIA}/Socios0.zip", "bytes=40-") in srv.pedidos
    assert (pasta / "Socios0.zip").read_bytes() == corpo


def test_servidor_que_ignora_range_faz_recomecar_do_zero_sem_corromper(tmp_path):
    srv = Servidor(_conteudos(), ignora_range=True)
    corpo = srv.conteudos[f"{COMPETENCIA}/Socios0.zip"]
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Socios0.zip.part").write_bytes(corpo[:40])
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert (pasta / "Socios0.zip").read_bytes() == corpo


def test_part_ja_completo_responde_416_e_e_aproveitado(tmp_path):
    srv = Servidor(_conteudos())
    corpo = srv.conteudos[f"{COMPETENCIA}/Socios0.zip"]
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Socios0.zip.part").write_bytes(corpo)
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert (pasta / "Socios0.zip").read_bytes() == corpo


def test_queda_no_meio_do_corpo_retoma_por_range(tmp_path):
    srv = Servidor(_conteudos())
    caminho = f"{COMPETENCIA}/Empresas0.zip"
    corpo = srv.conteudos[caminho]

    class Corta(httpx.SyncByteStream):
        def __iter__(self):
            yield corpo[:30]
            raise httpx.ReadError("conexão caiu")

    srv.falhas[caminho] = [httpx.Response(200, stream=Corta())]
    prov, esperas = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert [r for c, r in srv.pedidos if c == caminho] == [None, "bytes=30-"]
    assert esperas[0] == 2.0  # espera de backoff antes de tentar de novo


def test_503_e_429_sao_retentados_e_retry_after_e_respeitado(tmp_path):
    srv = Servidor(_conteudos())
    srv.falhas[f"{COMPETENCIA}/Empresas0.zip"] = [
        httpx.Response(503), httpx.Response(429, headers={"retry-after": "7"})]
    prov, esperas = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)
    assert esperas[:2] == [2.0, 7.0]


def test_falha_persistente_aborta_sem_vazar_o_token_da_url(tmp_path):
    srv = Servidor(_conteudos())
    srv.falhas[f"{COMPETENCIA}/Empresas0.zip"] = [httpx.Response(503)] * 5
    prov, _ = _prov(tmp_path, srv)
    with pytest.raises(RuntimeError) as e:
        prov.buscar([A], reusar_raw=False)
    assert "Empresas0.zip" in str(e.value) and "TOKEN-SECRETO" not in str(e.value)
    assert "TOKEN-SECRETO" not in repr(e.value.__cause__)


def test_zip_baixado_corrompido_e_recusado_e_o_part_nao_vira_arquivo_final(tmp_path):
    srv = Servidor({**_conteudos(), f"{COMPETENCIA}/Socios0.zip": b"lixo, nao e zip"})
    prov, _ = _prov(tmp_path, srv)
    with pytest.raises(RuntimeError, match="Socios0.zip"):
        prov.buscar([A], reusar_raw=False)
    pasta = tmp_path / "zips" / COMPETENCIA
    assert not (pasta / "Socios0.zip").exists() and not (pasta / "Socios0.zip.part").exists()


def test_zip_corrompido_ja_no_diretorio_nao_e_aceito_como_completo(tmp_path):
    srv = Servidor(_conteudos())
    pasta = tmp_path / "zips" / COMPETENCIA
    pasta.mkdir(parents=True)
    (pasta / "Empresas0.zip").write_bytes(b"truncado")
    prov, _ = _prov(tmp_path, srv)
    prov.buscar([A], reusar_raw=False)  # baixa de novo e substitui
    assert (pasta / "Empresas0.zip").read_bytes() == srv.conteudos[f"{COMPETENCIA}/Empresas0.zip"]


def test_404_diz_qual_arquivo_nao_existe_no_servidor(tmp_path):
    conteudos = _conteudos()
    del conteudos[f"{COMPETENCIA}/Municipios.zip"]
    prov, _ = _prov(tmp_path, Servidor(conteudos))
    with pytest.raises(FileNotFoundError, match="Municipios.zip"):
        prov.buscar([A], reusar_raw=False)


def test_pausa_entre_downloads_e_nenhuma_depois_do_ultimo(tmp_path):
    prov, esperas = _prov(tmp_path, Servidor(_conteudos()))
    prov.buscar([A], reusar_raw=False)
    assert esperas == [1.5] * 4  # 5 arquivos, 4 intervalos


def test_baixar_sem_endereco_base_pede_a_configuracao(tmp_path, monkeypatch):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    monkeypatch.delenv("RFB_CNPJ_BASE_URL", raising=False)
    prov = ProvedorReceitaMensal(tmp_path / "zips", competencia=COMPETENCIA, particoes=(0,),
                                 raw_dir=tmp_path / "raw")
    with pytest.raises(RuntimeError, match="RFB_CNPJ_BASE_URL"):
        prov.buscar([A], reusar_raw=False)


def test_endereco_base_vem_da_variavel_de_ambiente(tmp_path, monkeypatch):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    monkeypatch.setenv("RFB_CNPJ_BASE_URL", BASE + "/")
    srv = Servidor(_conteudos())
    prov = ProvedorReceitaMensal(tmp_path / "zips", competencia=COMPETENCIA, particoes=(0,),
                                 client=srv.client(), raw_dir=tmp_path / "raw", dormir=lambda s: None)
    assert prov.buscar([A], reusar_raw=False).relatorio["competencia"] == COMPETENCIA


def test_competencia_nao_pedida_recua_do_mes_atual_ate_achar_uma_que_responda(tmp_path):
    srv = Servidor(_conteudos("2026-09"))  # nov e out ainda não publicados
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", base_url=BASE, client=srv.client(), particoes=(0,), hoje=date(2026, 11, 30),
        raw_dir=tmp_path / "raw", dormir=lambda s: None)
    res = prov.buscar([A], reusar_raw=False)
    assert res.relatorio["competencia"] == "2026-09" and prov.competencia_usada == "2026-09"
    assert [f.atributos["competencia"] for f in res.fatos if f.tipo == "empresa"] == ["2026-09"]


def test_nenhuma_das_ultimas_competencias_responde_da_erro_listando_as_tentadas(tmp_path):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", base_url=BASE, client=Servidor({}).client(), particoes=(0,),
        hoje=date(2026, 1, 15), raw_dir=tmp_path / "raw", dormir=lambda s: None)
    with pytest.raises(RuntimeError, match=r"2026-01.*2025-12.*2025-11.*2025-10"):
        prov.buscar([A], reusar_raw=False)


def test_competencia_ja_completa_no_disco_e_usada_sem_tocar_na_rede(tmp_path):
    from sources.rfb.receita_mensal import ProvedorReceitaMensal
    pasta = tmp_path / "zips" / "2026-10"
    pasta.mkdir(parents=True)
    for caminho, corpo in _conteudos("2026-10").items():
        (pasta / caminho.split("/")[1]).write_bytes(corpo)
    srv = Servidor({})
    prov = ProvedorReceitaMensal(
        tmp_path / "zips", base_url=BASE, client=srv.client(), particoes=(0,), hoje=date(2026, 11, 30),
        raw_dir=tmp_path / "raw", dormir=lambda s: None)
    assert prov.buscar([A], reusar_raw=False).relatorio["competencia"] == "2026-10"
    assert srv.pedidos == []


def test_apagar_zips_remove_os_lidos_e_o_padrao_os_mantem(tmp_path):
    prov, _ = _prov(tmp_path, Servidor(_conteudos()))
    prov.buscar([A], reusar_raw=False)
    assert len(list((tmp_path / "zips" / COMPETENCIA).glob("*.zip"))) == 5
    prov2, _ = _prov(tmp_path / "outro", Servidor(_conteudos()), apagar_zips=True)
    prov2.buscar([A], reusar_raw=False)
    assert list((tmp_path / "outro" / "zips" / COMPETENCIA).glob("*.zip")) == []
