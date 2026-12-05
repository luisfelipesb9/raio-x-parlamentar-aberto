"""CamaraSource.fetch_presenca_frentes: baixa os arquivos em lote e os lê em streaming.

O cliente é um `httpx.MockTransport` que serve as fixtures `camara_lote_*.csv`; nada toca a rede
nem a pasta real de brutos. Cobre o que a issue #24 exige do plugin: pausa e novas tentativas
(a API já devolveu HTTP 429), arquivo no manifesto e nenhuma chamada à API v2.
"""
from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest

import sources.base
from sources import manifest
from sources.camara.source import CamaraSource

FIX = Path(__file__).parent / "fixtures"
Q1 = {"data_inicio": "2025-01-01", "data_fim": "2025-03-31"}
ARQUIVO_DA_FIXTURE = {
    "eventos": "camara_lote_eventos_2025.csv",
    "eventosOrgaos": "camara_lote_eventos_orgaos_2025.csv",
    "eventosPresencaDeputados": "camara_lote_presenca_2025.csv",
    "frentesDeputados": "camara_lote_frentes_deputados.csv",
}


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.base, "RAW_DIR", tmp_path)
    return tmp_path


class Site:
    """Servidor dos arquivos em lote. `antes` = respostas a devolver ANTES de servir de verdade."""

    def __init__(self, antes: list[httpx.Response] | None = None, anos: tuple[int, ...] = (2025,)):
        self.pedidos: list[httpx.Request] = []
        self.antes = list(antes or [])
        self.anos = anos
        self.client = httpx.Client(transport=httpx.MockTransport(self._handler))

    def _handler(self, req: httpx.Request) -> httpx.Response:
        self.pedidos.append(req)
        m = re.fullmatch(r"/arquivos/(\w+)/csv/\w+?(?:-(\d{4}))?\.csv", req.url.path)
        if not m or m[1] not in ARQUIVO_DA_FIXTURE:
            return httpx.Response(404)
        if self.antes:
            return self.antes.pop(0)
        if m[2] and int(m[2]) not in self.anos:
            return httpx.Response(404)
        return httpx.Response(200, content=(FIX / ARQUIVO_DA_FIXTURE[m[1]]).read_bytes())

    def baixados(self) -> list[str]:
        return [r.url.path for r in self.pedidos if r.url.path.startswith("/arquivos")]


def _fonte(site: Site, dormidos: list[float] | None = None, **kw) -> CamaraSource:
    kw.setdefault("pausa", 0)
    kw.setdefault("max_tentativas", 3)
    return CamaraSource(client=site.client, dormir=(dormidos if dormidos is not None else []).append,
                        **kw)


def test_baixa_os_quatro_arquivos_e_nao_usa_a_api_v2(raw_dir):
    site = Site()
    raw = _fonte(site).fetch_presenca_frentes(**Q1)
    assert sorted(site.baixados()) == [
        "/arquivos/eventos/csv/eventos-2025.csv",
        "/arquivos/eventosOrgaos/csv/eventosOrgaos-2025.csv",
        "/arquivos/eventosPresencaDeputados/csv/eventosPresencaDeputados-2025.csv",
        "/arquivos/frentesDeputados/csv/frentesDeputados.csv"]
    assert not [r for r in site.pedidos if r.url.path.startswith("/api/")]
    assert len(raw["presencas"]) == 4 and len(raw["frentes"]) == 4
    assert raw["descartadas"]["presenca"]["evento_nao_encerrado"] == 2
    assert raw["descartadas"]["frente"]["linha_invalida"] == 1


def test_arquivos_ficam_em_raw_camara_dumps_e_entram_no_manifesto(raw_dir):
    _fonte(Site()).fetch_presenca_frentes(**Q1)
    pasta = raw_dir / "camara" / "dumps"
    assert sorted(p.name for p in pasta.iterdir()) == [
        "eventos-2025.csv", "eventosOrgaos-2025.csv", "eventosPresencaDeputados-2025.csv",
        "frentesDeputados.csv"]
    assert (pasta / "frentesDeputados.csv").read_bytes() == (
        FIX / "camara_lote_frentes_deputados.csv").read_bytes()
    registrados = {i["arquivo"] for i in manifest.carregar(raw_dir)["arquivos"]}
    assert {"dumps/eventos-2025.csv", "dumps/frentesDeputados.csv"} <= registrados
    assert manifest.verificar(raw_dir) == []  # nenhum .part sobrando, hash confere


def test_429_com_retry_after_espera_e_tenta_de_novo_ate_dar_certo(raw_dir):
    site = Site(antes=[httpx.Response(429, headers={"Retry-After": "7"})])
    dormidos: list[float] = []
    raw = _fonte(site, dormidos).fetch_presenca_frentes(incluir_frentes=False, **Q1)
    assert 7.0 in dormidos
    assert len(raw["presencas"]) == 4
    # o primeiro pedido (eventos-2025) foi repetido; os outros dois vieram uma vez só
    caminhos = site.baixados()
    assert caminhos.count("/arquivos/eventos/csv/eventos-2025.csv") == 2 and len(caminhos) == 4


def test_5xx_espera_exponencial_e_o_arquivo_nao_fica_pela_metade(raw_dir):
    site = Site(antes=[httpx.Response(503), httpx.Response(502)])
    dormidos: list[float] = []
    _fonte(site, dormidos, espera_base=2.0).fetch_presenca_frentes(incluir_presenca=False, **Q1)
    assert [d for d in dormidos if d > 0] == [2.0, 4.0]
    assert not list((raw_dir / "camara" / "dumps").glob("*.part"))


def test_esgotadas_as_tentativas_o_erro_sobe_sem_deixar_arquivo(raw_dir):
    site = Site(antes=[httpx.Response(429)] * 5)
    with pytest.raises(httpx.HTTPStatusError, match="429"):
        _fonte(site, max_tentativas=3).fetch_presenca_frentes(**Q1)
    assert len(site.pedidos) == 3  # sem laço infinito
    assert not list((raw_dir / "camara").rglob("*.csv*"))


def test_arquivo_que_nao_existe_e_404_e_sobe_na_hora(raw_dir):
    with pytest.raises(httpx.HTTPStatusError, match="404"):
        _fonte(Site(anos=(2024,))).fetch_presenca_frentes(**Q1)


def test_pausa_entre_downloads(raw_dir):
    dormidos: list[float] = []
    _fonte(Site(), dormidos, pausa=0.2).fetch_presenca_frentes(**Q1)
    assert dormidos.count(0.2) == 4  # uma pausa por arquivo baixado


def test_so_frentes_baixa_um_arquivo_so(raw_dir):
    site = Site()
    raw = _fonte(site).fetch_presenca_frentes(incluir_presenca=False, **Q1)
    assert site.baixados() == ["/arquivos/frentesDeputados/csv/frentesDeputados.csv"]
    assert "presencas" not in raw and len(raw["frentes"]) == 4


def test_janela_que_cruza_o_ano_baixa_os_arquivos_dos_dois_anos(raw_dir):
    site = Site(anos=(2024, 2025))
    _fonte(site).fetch_presenca_frentes("2024-11-01", "2025-02-28", incluir_frentes=False)
    anos = {re.search(r"-(\d{4})\.csv", p)[1] for p in site.baixados()}
    assert anos == {"2024", "2025"} and len(site.baixados()) == 6


def test_reusar_dumps_nao_baixa_de_novo(raw_dir):
    _fonte(Site()).fetch_presenca_frentes(**Q1)
    site = Site()
    raw = _fonte(site).fetch_presenca_frentes(reusar_dumps=True, **Q1)
    assert site.baixados() == [] and len(raw["presencas"]) == 4


def test_sem_reusar_o_dump_do_dia_substitui_o_do_disco(raw_dir):
    _fonte(Site()).fetch_presenca_frentes(**Q1)
    site = Site()
    _fonte(site).fetch_presenca_frentes(**Q1)
    assert len(site.baixados()) == 4  # o dump muda todo dia


def test_deputado_ids_restringe_presenca_e_frentes(raw_dir):
    raw = _fonte(Site()).fetch_presenca_frentes(deputado_ids=[204351], **Q1)
    assert {p["idDeputado"] for p in raw["presencas"]} == {"204351"}
    assert {f["deputado_id"] for f in raw["frentes"]} == {"204351"}


def test_janela_invertida_e_recusada_antes_de_baixar(raw_dir):
    site = Site()
    with pytest.raises(ValueError, match="depois do fim"):
        _fonte(site).fetch_presenca_frentes("2025-12-31", "2025-01-01")
    assert site.pedidos == []


def test_do_download_ao_fato_rastreavel(raw_dir):
    fonte = _fonte(Site())
    fatos = fonte.normalize(fonte.fetch_presenca_frentes(**Q1))
    assert {f.tipo for f in fatos} == {"presenca", "frente"} and len(fatos) == 8
    assert all(f.fonte == "camara_api_v2" and f.id_oficial and f.url for f in fatos)


# ---------- download que cai no meio: nada de .part nem de arquivo pela metade ----------

class _CorpoQueCai(httpx.SyncByteStream):
    """Entrega um pedaço e então falha, como uma conexão que cai no meio do arquivo."""

    def __init__(self, erro: Exception):
        self.erro = erro

    def __iter__(self):
        yield b'"id";"uri"\n"1";"x"\n'
        raise self.erro


def _site_que_cai(erro: Exception, quedas: int) -> Site:
    site = Site()
    original = site._handler
    restantes = [quedas]

    def handler(req: httpx.Request) -> httpx.Response:
        if restantes[0] > 0 and req.url.path.endswith("frentesDeputados.csv"):
            restantes[0] -= 1
            site.pedidos.append(req)
            return httpx.Response(200, stream=_CorpoQueCai(erro))
        return original(req)

    site.client = httpx.Client(transport=httpx.MockTransport(handler))
    return site


def _sobras(raw_dir: Path) -> list[Path]:
    return sorted((raw_dir / "camara" / "dumps").glob("frentesDeputados.csv*")) if (
        raw_dir / "camara" / "dumps").exists() else []


def test_queda_no_meio_esgota_as_tentativas_e_nao_deixa_part_nem_arquivo(raw_dir):
    erro = httpx.ReadError("conexão caiu")
    site = _site_que_cai(erro, quedas=9)
    with pytest.raises(httpx.ReadError):
        _fonte(site, max_tentativas=2).fetch_presenca_frentes(incluir_presenca=False, **Q1)
    assert len(site.pedidos) == 2
    assert _sobras(raw_dir) == []
    assert all(i["arquivo"] != "dumps/frentesDeputados.csv"
               for i in manifest.carregar(raw_dir)["arquivos"])


def test_queda_no_meio_e_retentada_e_o_arquivo_final_e_o_completo(raw_dir):
    site = _site_que_cai(httpx.ReadError("conexão caiu"), quedas=1)
    raw = _fonte(site).fetch_presenca_frentes(incluir_presenca=False, **Q1)
    assert len(raw["frentes"]) == 4
    assert [p.name for p in _sobras(raw_dir)] == ["frentesDeputados.csv"]  # sem .part
    assert (raw_dir / "camara" / "dumps" / "frentesDeputados.csv").read_bytes() == (
        FIX / "camara_lote_frentes_deputados.csv").read_bytes()
    assert manifest.verificar(raw_dir) == []


def test_interrupcao_que_nao_e_de_rede_tambem_limpa_o_part(raw_dir):
    site = _site_que_cai(RuntimeError("Ctrl+C simulado"), quedas=1)
    with pytest.raises(RuntimeError, match="Ctrl"):
        _fonte(site).fetch_presenca_frentes(incluir_presenca=False, **Q1)
    assert _sobras(raw_dir) == []
