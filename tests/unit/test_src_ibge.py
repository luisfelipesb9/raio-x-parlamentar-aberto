"""IbgeSource: população residente estimada por município (API de agregados do IBGE).

Fixture SINTÉTICA (`ibge_agregados_populacao_amostra.json`): tem a forma da resposta real de
`/api/v3/agregados/6579/periodos/{ano}/variaveis/9324?localidades=N6[all]` (conferida em 2026-12-05),
mas municípios e números são inventados ("Cidade Teste ..."). Os marcadores de dado ausente
(`...`, `-`, `X`) seguem a convenção documentada do IBGE; nenhum deles apareceu na resposta real de
2026, então aqui eles são só um caso de borda.
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

import sources.base
from sources import REGISTRY, manifest
from sources.ibge.source import ANO_PADRAO, BASE, FONTE, IbgeSource

FIX = Path(__file__).parent / "fixtures" / "ibge_agregados_populacao_amostra.json"


@pytest.fixture
def agregado() -> list:
    return json.loads(FIX.read_text(encoding="utf-8"))


@pytest.fixture
def fonte() -> IbgeSource:
    return IbgeSource(client=object())  # normalize é puro: não usa o client


def _por_chave(facts):
    return {f.chave: f for f in facts}


# ---------- normalize ----------

def test_municipio_normal_vira_fato_com_atributos_exatos(fonte, agregado):
    f = _por_chave(fonte.normalize({"ano": 2026, "agregado": agregado}))["2026:3100104"]
    assert f.tipo == "populacao_municipio" and f.fonte == FONTE
    assert f.id_oficial == "2026:3100104"
    assert f.url == f"{BASE}/periodos/2026/variaveis/9324?localidades=N6[3100104]"
    assert f.atributos == {"municipio_ibge": "3100104", "nome": "Cidade Teste A", "uf": "MG",
                           "ano": 2026, "populacao": 1000}
    assert isinstance(f.atributos["populacao"], int)


@pytest.mark.parametrize("ibge", ["3100302", "3100401", "3100500", "3100609"])
def test_valor_ausente_ou_zero_nao_vira_fato(fonte, agregado, ibge):
    # "...", "-", "X" (dado não disponível/omitido) e "0": ausência de dado não é população zero
    assert f"2026:{ibge}" not in _por_chave(fonte.normalize({"ano": 2026, "agregado": agregado}))


def test_so_os_municipios_com_valor_valido_entram(fonte, agregado):
    facts = fonte.normalize({"ano": 2026, "agregado": agregado})
    assert sorted(f.chave for f in facts) == ["2026:3100104", "2026:3100203", "2026:3200102",
                                              "2026:3500105"]


def test_nome_sem_sigla_de_uf_fica_com_uf_none(fonte, agregado):
    a = _por_chave(fonte.normalize({"ano": 2026, "agregado": agregado}))["2026:3200102"].atributos
    assert a["uf"] is None and a["nome"] == "Município Teste Sem Sigla" and a["populacao"] == 42


def test_codigo_que_nao_tem_7_digitos_e_ignorado(fonte, agregado):
    # o código IBGE do município tem 7 dígitos (com DV): 6 dígitos não é adivinhado
    chaves = _por_chave(fonte.normalize({"ano": 2026, "agregado": agregado}))
    assert not any("310080" == c.split(":")[1] for c in chaves)


def test_serie_sem_o_ano_pedido_e_ignorada(fonte, agregado):
    assert "2026:3100708" not in _por_chave(fonte.normalize({"ano": 2026, "agregado": agregado}))
    [f] = fonte.normalize({"ano": 2025, "agregado": agregado})
    assert f.chave == "2025:3100708" and f.atributos["populacao"] == 888


def test_todo_fato_tem_fonte_id_oficial_e_url_e_chaves_sao_unicas(fonte, agregado):
    facts = fonte.normalize({"ano": 2026, "agregado": agregado})
    assert facts and all(f.fonte and f.id_oficial and f.url for f in facts)
    assert len({f.chave for f in facts}) == len(facts)


def test_bruto_vazio_ou_sem_resultados_nao_quebra(fonte):
    assert fonte.normalize({}) == []
    assert fonte.normalize({"ano": 2026, "agregado": []}) == []


# ---------- registro ----------

def test_plugin_registrado_e_declara_a_fonte_do_fato():
    assert REGISTRY["ibge"] is IbgeSource
    assert IbgeSource.nome == "ibge" and IbgeSource.fontes_fato == (FONTE,)


# ---------- fetch ----------

@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.base, "RAW_DIR", tmp_path)
    return tmp_path


class Servidor:
    """Fila de respostas (a última se repete); guarda as requisições."""

    def __init__(self, *respostas: httpx.Response | Exception):
        self.respostas = list(respostas)
        self.pedidos: list[httpx.Request] = []

    def client(self) -> httpx.Client:
        def handler(request: httpx.Request) -> httpx.Response:
            self.pedidos.append(request)
            r = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
            if isinstance(r, Exception):
                raise r
            return r
        return httpx.Client(transport=httpx.MockTransport(handler))


def _ibge(servidor: Servidor, **kw) -> tuple[IbgeSource, list[float]]:
    sono: list[float] = []
    kw.setdefault("min_municipios", 1)  # a fixture tem 10 localidades; a resposta real de 2026-12-05 tinha 5.571
    return IbgeSource(client=servidor.client(), dormir=sono.append, **kw), sono


def test_fetch_faz_uma_unica_requisicao_agregada_para_todos_os_municipios(raw_dir, agregado):
    srv = Servidor(httpx.Response(200, json=agregado))
    src, _ = _ibge(srv)
    out = src.fetch(ano=2026)
    assert len(srv.pedidos) == 1
    url = srv.pedidos[0].url
    assert url.path == "/api/v3/agregados/6579/periodos/2026/variaveis/9324"
    assert url.params["localidades"] == "N6[all]"
    assert out["ano"] == 2026 and out["agregado"] == agregado


def test_fetch_grava_o_bruto_e_registra_no_manifesto(raw_dir, agregado):
    src, _ = _ibge(Servidor(httpx.Response(200, json=agregado)))
    src.fetch(ano=2026)
    arquivo = raw_dir / "ibge" / "ibge_populacao_2026.json"
    assert json.loads(arquivo.read_text(encoding="utf-8")) == agregado
    itens = manifest.carregar(raw_dir)["arquivos"]
    assert [(i["fonte"], i["arquivo"]) for i in itens] == [("ibge", "ibge_populacao_2026.json")]
    assert itens[0]["sha256"] == manifest.sha256_arquivo(arquivo)


def test_fetch_usa_o_ano_padrao(raw_dir, agregado):
    srv = Servidor(httpx.Response(200, json=agregado))
    src, _ = _ibge(srv)
    assert src.fetch()["ano"] == ANO_PADRAO
    assert f"/periodos/{ANO_PADRAO}/" in srv.pedidos[0].url.path


def test_fetch_ponta_a_ponta_com_normalize(raw_dir, agregado, fonte):
    src, _ = _ibge(Servidor(httpx.Response(200, json=agregado)))
    assert len(fonte.normalize(src.fetch(ano=2026))) == 4


def test_fetch_tenta_de_novo_em_5xx_e_429_com_espera_exponencial(raw_dir, agregado):
    srv = Servidor(httpx.Response(503), httpx.Response(429), httpx.Response(200, json=agregado))
    src, sono = _ibge(srv, espera_base=2.0)
    src.fetch(ano=2026)
    assert len(srv.pedidos) == 3 and sono == [2.0, 4.0]


def test_fetch_tenta_de_novo_em_erro_de_rede(raw_dir, agregado):
    srv = Servidor(httpx.ConnectTimeout("lento"), httpx.Response(200, json=agregado))
    src, sono = _ibge(srv)
    src.fetch(ano=2026)
    assert len(srv.pedidos) == 2 and len(sono) == 1


def test_fetch_desiste_depois_de_max_tentativas_e_nao_grava_bruto(raw_dir):
    srv = Servidor(httpx.Response(503))
    src, _ = _ibge(srv, max_tentativas=3)
    with pytest.raises(httpx.HTTPStatusError):
        src.fetch(ano=2026)
    assert len(srv.pedidos) == 3
    assert not (raw_dir / "ibge" / "ibge_populacao_2026.json").exists()


def test_fetch_nao_repete_erro_4xx(raw_dir):
    srv = Servidor(httpx.Response(400, json={"message": "periodo invalido"}))
    src, sono = _ibge(srv)
    with pytest.raises(httpx.HTTPStatusError):
        src.fetch(ano=1800)
    assert len(srv.pedidos) == 1 and sono == []


@pytest.mark.parametrize("corpo", [
    {"erro": "x"},  # não é lista
    [],  # sem variável
    [{"id": "93", "resultados": [{"series": []}]}],  # variável errada
    [{"id": "9324", "resultados": []}],  # sem resultados
])
def test_fetch_recusa_resposta_fora_do_formato_e_nao_grava(raw_dir, corpo):
    src, _ = _ibge(Servidor(httpx.Response(200, json=corpo)))
    with pytest.raises(ValueError, match="resposta"):
        src.fetch(ano=2026)
    assert not (raw_dir / "ibge").exists() or not list((raw_dir / "ibge").iterdir())


def test_fetch_recusa_resposta_com_poucos_municipios(raw_dir, agregado):
    # resposta cortada produziria uma base que parece completa e não é
    srv = Servidor(httpx.Response(200, json=agregado))
    src = IbgeSource(client=srv.client(), dormir=lambda s: None)  # mínimo padrão: 5.000
    with pytest.raises(ValueError, match="municípios"):
        src.fetch(ano=2026)


def test_fetch_reusar_raw_le_do_disco_sem_pedir_nada(raw_dir, agregado):
    src, _ = _ibge(Servidor(httpx.Response(200, json=agregado)))
    src.fetch(ano=2026)
    srv2 = Servidor(httpx.Response(500))
    src2, _ = _ibge(srv2)
    out = src2.fetch(ano=2026, reusar_raw=True)
    assert srv2.pedidos == [] and out["agregado"] == agregado


def test_fetch_reusar_raw_com_arquivo_corrompido_pede_de_novo(raw_dir, agregado):
    (raw_dir / "ibge").mkdir()
    (raw_dir / "ibge" / "ibge_populacao_2026.json").write_text("{nao é json", encoding="utf-8")
    srv = Servidor(httpx.Response(200, json=agregado))
    src, _ = _ibge(srv)
    assert src.fetch(ano=2026, reusar_raw=True)["agregado"] == agregado
    assert len(srv.pedidos) == 1
