"""scripts/impressao_sal.py: confere o sal sem nunca imprimi-lo."""
import hashlib
import hmac

import pytest

from scripts import impressao_sal as fp

SAL = "sal-de-teste-com-mais-de-32-caracteres-xyz"  # sal de TESTE, não é segredo
OUTRO = "outro-sal-de-teste-com-mais-de-32-caracteres"


def test_impressao_e_hmac_sha256_do_texto_fixo_com_o_sal_como_chave():
    esperado = hmac.new(SAL.encode(), b"raio-x-parlamentar:impressao-do-sal:v1", hashlib.sha256).hexdigest()
    assert fp.impressao(SAL) == esperado
    assert len(esperado) == 64 and SAL not in esperado


def test_sal_vazio_e_erro():
    with pytest.raises(ValueError):
        fp.impressao("")


def test_confere():
    f = fp.impressao(SAL)
    assert fp.confere(SAL, f)
    assert fp.confere(SAL, f.upper() + "\n")
    assert not fp.confere(OUTRO, f)
    assert not fp.confere(SAL, f[:-1])
    assert not fp.confere(SAL, "z" * 64)


def test_main_imprime_so_a_impressao(monkeypatch, capsys):
    monkeypatch.setenv("RAIO_X_ID_SALT", SAL)
    assert fp.main([]) == fp.OK
    out = capsys.readouterr()
    assert out.out.strip() == fp.impressao(SAL)
    assert SAL not in out.out + out.err


def test_main_conferir(monkeypatch, capsys):
    monkeypatch.setenv("RAIO_X_ID_SALT", SAL)
    assert fp.main(["--conferir", fp.impressao(SAL)]) == fp.OK
    assert fp.main(["--conferir", fp.impressao(OUTRO)]) == fp.DIFERENTE
    assert fp.main(["--conferir", ""]) == fp.AUSENTE
    out = capsys.readouterr()
    assert SAL not in out.out + out.err


def test_main_sem_sal(monkeypatch):
    monkeypatch.delenv("RAIO_X_ID_SALT", raising=False)
    assert fp.main(["--conferir", "a" * 64]) == fp.AUSENTE
