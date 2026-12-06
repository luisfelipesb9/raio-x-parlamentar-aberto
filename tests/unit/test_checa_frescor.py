"""scripts/checa_frescor.py: dentro do prazo, vencido, resposta inválida e API fora do ar, sem rede."""
import http.client
import io
import json
import urllib.error
from datetime import UTC, datetime

import pytest

from scripts import checa_frescor as cf

AGORA = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _cobertura(**datas):
    return {"contract_version": "0.2.0", "n_deputados": 513, "n_findings": 1253,
            "fontes": [{"fonte": f, "tipos": ["x"], "n_fatos": 1, "coletado_em_min": d,
                        "coletado_em_max": d} for f, d in datas.items()]}


class _Resp(io.BytesIO):
    def __init__(self, corpo: bytes, status: int = 200):
        super().__init__(corpo)
        self.status = status


def _abrir_com(corpo, status=200):
    def abrir(req, timeout):
        assert req.full_url.endswith("/cobertura")
        assert timeout > 0
        return _Resp(corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode(), status)
    return abrir


def _abrir_erro(exc):
    def abrir(req, timeout):
        raise exc
    return abrir


# ---------------------------------------------------------------- avaliar (puro)

def test_dentro_do_prazo():
    res = cf.avaliar(_cobertura(camara_api_v2="2026-12-01T03:00:00Z",
                                camara_ceap="2026-11-30T12:00:00.123456Z"), AGORA)
    assert res.codigo == cf.OK
    assert [f.idade_dias for f in res.fontes] == pytest.approx([4.375, 5.0])


def test_uma_fonte_vencida_reprova_mesmo_com_outra_fresca():
    res = cf.avaliar(_cobertura(camara_api_v2="2026-12-05T00:00:00Z",
                                camara_ceap="2026-11-27T19:59:59Z"), AGORA)
    assert res.codigo == cf.VENCIDO
    assert [f.fonte for f in res.vencidas] == ["camara_ceap"]


def test_limite_por_fonte_e_borda():
    cob = _cobertura(receita_dados_abertos_cnpj="2026-11-05T12:00:00Z",
                     camara_api_v2="2026-11-28T12:00:00Z")  # exatamente 7 dias: ainda ok
    res = cf.avaliar(cob, AGORA, 7, {"receita_dados_abertos_cnpj": 31})
    assert res.codigo == cf.OK
    assert cf.avaliar(cob, AGORA, 7).codigo == cf.VENCIDO


def test_fonte_sem_data_conta_como_vencida():
    res = cf.avaliar(_cobertura(camara_api_v2=None), AGORA)
    assert res.codigo == cf.VENCIDO and res.fontes[0].idade_dias is None


def test_data_sem_fuso_e_tratada_como_utc():
    res = cf.avaliar(_cobertura(x="2026-12-04T12:00:00"), AGORA)
    assert res.fontes[0].idade_dias == pytest.approx(1.0)


@pytest.mark.parametrize("cob", [
    None, [], {}, {"fontes": None}, {"fontes": []}, {"fontes": [{"tipos": []}]},
    {"fontes": [{"fonte": "x", "coletado_em_max": 123}]},
    {"fontes": [{"fonte": "x", "coletado_em_max": "ontem"}]},
])
def test_resposta_invalida(cob):
    with pytest.raises(cf.ErroCobertura):
        cf.avaliar(cob, AGORA)


# ---------------------------------------------------------------- main (rede simulada)

def test_main_dentro_do_prazo(capsys):
    abrir = _abrir_com(_cobertura(camara_api_v2="2026-12-04T00:00:00Z"))
    assert cf.main(["--url", "https://api.exemplo.test/"], abrir, AGORA) == cf.OK
    assert "OK      camara_api_v2" in capsys.readouterr().out


def test_main_vencido_falha_e_anota(capsys, tmp_path, monkeypatch):
    resumo = tmp_path / "resumo.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumo))
    abrir = _abrir_com(_cobertura(camara_api_v2="2026-11-27T19:00:00Z"))
    assert cf.main(["--url", "https://api.exemplo.test", "--anotar-github"], abrir, AGORA) == cf.VENCIDO
    out = capsys.readouterr().out
    assert "::error::Base publicada fora do limite de frescor: camara_api_v2" in out
    texto = resumo.read_text("utf-8")
    assert "1 fonte(s) fora do limite" in texto and "| camara_api_v2 | 27/11/2026 19:00 UTC |" in texto


def test_main_so_avisar_sai_zero_com_warning(capsys):
    abrir = _abrir_com(_cobertura(camara_api_v2="2026-11-01T00:00:00Z"))
    assert cf.main(["--so-avisar", "--anotar-github"], abrir, AGORA) == cf.OK
    assert "::warning::" in capsys.readouterr().out


def test_main_max_dias_e_limite_da_cli():
    abrir = _abrir_com(_cobertura(camara_api_v2="2026-11-27T12:00:00Z",
                                  receita_dados_abertos_cnpj="2026-11-01T12:00:00Z"))
    args = ["--max-dias", "9", "--limite", "receita_dados_abertos_cnpj=40"]
    assert cf.main(args, abrir, AGORA) == cf.OK


@pytest.mark.parametrize("corpo,status", [(b"<html>erro</html>", 200), (b"{}", 200), (b"[]", 200)])
def test_main_resposta_invalida(corpo, status, capsys):
    assert cf.main([], _abrir_com(corpo, status), AGORA) == cf.INVALIDO
    assert "FALHA:" in capsys.readouterr().out


@pytest.mark.parametrize("exc", [
    urllib.error.URLError("Name or service not known"),
    TimeoutError("timed out"),
    ConnectionRefusedError(61, "Connection refused"),
    urllib.error.HTTPError("https://api.exemplo.test/cobertura", 503, "Service Unavailable", {}, None),
])
def test_main_api_fora_do_ar(exc, capsys, tmp_path, monkeypatch):
    resumo = tmp_path / "resumo.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumo))
    assert cf.main(["--url", "https://api.exemplo.test", "--anotar-github"], _abrir_erro(exc), AGORA) == cf.INVALIDO
    out = capsys.readouterr().out
    assert "::error::Frescor não avaliado" in out
    assert "Não foi possível avaliar" in resumo.read_text("utf-8")


def test_main_api_fora_do_ar_com_so_avisar_sai_zero():
    assert cf.main(["--so-avisar"], _abrir_erro(urllib.error.URLError("down")), AGORA) == cf.OK


def test_status_diferente_de_200_e_invalido():
    with pytest.raises(cf.ErroCobertura, match="HTTP 204"):
        cf.buscar("https://api.exemplo.test", abrir=_abrir_com(b"", 204))


@pytest.mark.parametrize("arg", ["x", "x=", "=3", "x=0", "x=abc"])
def test_limite_mal_formado_e_erro_de_uso(arg):
    with pytest.raises(SystemExit) as e:
        cf.main(["--limite", arg], _abrir_com(_cobertura()), AGORA)
    assert e.value.code == 2


# ---------------------------------------------------------------- revisão: uso, rede torta e datas no futuro

@pytest.mark.parametrize("url", ["raio-x-parlamentar-api.vercel.app", "http://api.exemplo.test", "ftp://x.test",
                                 "https://", "https://api.exemplo.test/?a=1", "nada"])
def test_url_que_nao_e_https_e_erro_de_uso_mesmo_com_so_avisar(url):
    with pytest.raises(SystemExit) as e:
        cf.main(["--url", url, "--so-avisar"], _abrir_com(_cobertura(x="2026-12-04T00:00:00Z")), AGORA)
    assert e.value.code == cf.USO


@pytest.mark.parametrize("args", [["--max-dias", "nan"], ["--max-dias", "inf"], ["--max-dias", "-1"],
                                  ["--limite", "x=nan"], ["--limite", "x=inf"], ["--timeout", "nan"]])
def test_nan_inf_e_negativo_sao_erro_de_uso(args):
    with pytest.raises(SystemExit) as e:
        cf.main(args, _abrir_com(_cobertura(x="2026-12-04T00:00:00Z")), AGORA)
    assert e.value.code == cf.USO


def test_codigos_de_uso_e_de_resposta_invalida_sao_diferentes():
    assert len({cf.OK, cf.VENCIDO, cf.USO, cf.INVALIDO}) == 4


@pytest.mark.parametrize("exc", [
    http.client.IncompleteRead(b"{", 10),
    http.client.BadStatusLine("lixo"),
    http.client.RemoteDisconnected("fechou"),
    ValueError("unknown url type"),
])
def test_resposta_cortada_ou_url_que_o_urllib_recusa_viram_invalido(exc, capsys):
    assert cf.main([], _abrir_erro(exc), AGORA) == cf.INVALIDO
    assert "FALHA:" in capsys.readouterr().out
    assert cf.main(["--so-avisar"], _abrir_erro(exc), AGORA) == cf.OK


def test_leitura_cortada_no_meio_do_corpo_vira_invalido():
    class _Cortada(_Resp):
        def read(self, *a):
            raise http.client.IncompleteRead(b'{"fontes"', 100)
    assert cf.main([], lambda req, timeout: _Cortada(b""), AGORA) == cf.INVALIDO


def test_data_no_futuro_e_resposta_invalida_e_nao_fresca():
    with pytest.raises(cf.ErroCobertura, match="no futuro"):
        cf.avaliar(_cobertura(camara_api_v2="2026-12-06T12:00:00Z"), AGORA)
    # folga de relógio de alguns minutos é aceita
    res = cf.avaliar(_cobertura(camara_api_v2="2026-12-05T12:05:00Z"), AGORA)
    assert res.codigo == cf.OK and res.fontes[0].idade_dias == 0.0
    assert cf.main([], _abrir_com(_cobertura(x="2027-01-01T00:00:00Z")), AGORA) == cf.INVALIDO
