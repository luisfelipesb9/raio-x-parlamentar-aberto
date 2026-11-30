"""`--rfb-fonte receita` no pipeline e na CLI: provedor em massa sobre zips sintéticos (sem rede)."""
from __future__ import annotations

import pytest

from contracts import Fact
from ingest.pipeline import Opcoes, Pipeline, opcoes_da_cli
from repo.store import Store
from tests.unit.receita_zips import COMPETENCIA, empresa, estab, montar_competencia, socio

A, B, C = "00000000000191", "33000167000101", "12ABC34501DE35"  # válidos: BB, Petrobras, alfa


def _fato(tipo, chave, fonte="teste", **at):
    return Fact(tipo=tipo, chave=chave, atributos=at, fonte=fonte, id_oficial=chave,
                url=f"https://exemplo/{tipo}/{chave}")


def _loja() -> Store:
    s = Store(":memory:")
    s.upsert_facts([
        _fato("despesa_ceap", "d1", deputado_id="1", cnpj=A, valor=300.0),
        _fato("despesa_ceap", "d2", deputado_id="1", cnpj=B, valor=200.0),
        _fato("despesa_ceap", "d3", deputado_id="1", cnpj=C, valor=100.0),
    ])
    return s


def _zips(tmp_path):
    """Os 32 zips do layout oficial (10 partições de cada), com dados só na partição 0 e 3."""
    vazio = [[] for _ in range(10)]
    emp, est, soc = ([*v] for v in (vazio, vazio, vazio))
    emp[0] = [empresa("00000000", "BANCO DO BRASIL S.A."), empresa("33000167", "PETROLEO BRASILEIRO")]
    est[0] = [estab("00000000", "0001", uf="DF", municipio="7107")]
    est[3] = [estab("33000167", "0001", uf="RJ")]  # o alfanumérico (C) não está nos arquivos
    soc[0] = [socio("00000000", nome="FULANO DE TAL")]
    return montar_competencia(tmp_path / "receita" / COMPETENCIA, emp, est, soc)


def _opcoes(tmp_path, **kw):
    return Opcoes(fontes=("rfb",), rfb_fonte="receita", receita_dir=str(tmp_path / "receita"),
                  receita_competencia=COMPETENCIA, receita_baixar=False, **kw)


def _rodar(tmp_path, monkeypatch, store=None, **kw):
    monkeypatch.setenv("RAIO_X_RAW", str(tmp_path / "raw"))
    store = store or _loja()
    log: list[str] = []
    rel = Pipeline(store, _opcoes(tmp_path, **kw), log=log.append).executar()
    return store, rel, log


def test_padrao_continua_brasilapi():
    assert Opcoes().rfb_fonte == "brasilapi"


def test_cli_parseia_as_flags_da_receita():
    op, _ = opcoes_da_cli(["--fontes", "rfb", "--rfb-fonte", "receita", "--receita-dir", "/x/receita",
                           "--receita-competencia", "2026-11", "--receita-sem-baixar"])
    assert (op.rfb_fonte, op.receita_dir, op.receita_competencia, op.receita_baixar) == (
        "receita", "/x/receita", "2026-11", False)


def test_cli_sem_flags_da_receita_mantem_brasilapi_e_baixa_se_precisar():
    op, _ = opcoes_da_cli(["--fontes", "rfb"])
    assert (op.rfb_fonte, op.receita_dir, op.receita_competencia, op.receita_baixar) == (
        "brasilapi", None, None, True)


@pytest.mark.parametrize("argv", [["--rfb-fonte", "serasa"], ["--receita-competencia", "2026-13"],
                                  ["--receita-competencia", "novembro"]])
def test_cli_recusa_valor_invalido(argv):
    with pytest.raises(SystemExit):
        opcoes_da_cli(argv)


def test_fonte_desconhecida_no_opcoes_e_erro_antes_de_coletar():
    with pytest.raises(ValueError, match="rfb_fonte"):
        Pipeline(_loja(), Opcoes(fontes=("rfb",), rfb_fonte="serasa"), log=lambda _: None).executar()


def test_receita_entrega_todos_os_cnpjs_ignorando_o_limite_e_grava_empresa_e_socio(tmp_path, monkeypatch):
    _zips(tmp_path)
    store, rel, log = _rodar(tmp_path, monkeypatch, limite_rfb=1)
    assert {f.chave for f in store.facts_by_tipo("empresa")} == {A, B}
    assert {f.atributos["cnpj"] for f in store.facts_by_tipo("socio")} == {A}
    r = rel["rfb"]
    assert (r["consultados"], r["empresas"], r["socios"]) == (3, 2, 1)
    assert r["nao_encontrados"] == [C] and r["competencia"] == COMPETENCIA and r["zips_lidos"] == 32
    assert any("ATENÇÃO" in ln and "1 CNPJ" in ln for ln in log)


def test_limite_rfb_zero_desliga_a_receita(tmp_path, monkeypatch):
    _zips(tmp_path)
    store, rel, _ = _rodar(tmp_path, monkeypatch, limite_rfb=0)
    assert rel["rfb"] == {"consultados": 0} and store.facts_by_tipo("empresa") == []


def test_trocar_de_provedor_substitui_empresa_e_socio_antigos_do_mesmo_cnpj(tmp_path, monkeypatch):
    _zips(tmp_path)
    store = _loja()
    store.upsert_facts([
        _fato("empresa", A, fonte="brasilapi_cnpj", razao_social="ANTIGA"),
        _fato("socio", f"{A}:ANTIGO", fonte="brasilapi_cnpj", cnpj=A, nome="SOCIO ANTIGO"),
    ])
    store, _, _ = _rodar(tmp_path, monkeypatch, store=store)
    emp = {f.chave: f for f in store.facts_by_tipo("empresa")}
    assert emp[A].fonte == "receita_dados_abertos_cnpj"
    assert emp[A].atributos["razao_social"] == "BANCO DO BRASIL S.A."
    assert [f.atributos["nome"] for f in store.facts_by_tipo("socio")] == ["FULANO DE TAL"]


def test_rodar_de_novo_com_reusar_raw_nao_le_os_zips(tmp_path, monkeypatch):
    pasta = _zips(tmp_path)
    store, _, _ = _rodar(tmp_path, monkeypatch)
    for z in pasta.glob("*.zip"):
        z.unlink()
    # a empresa já gravada pela Receita não é pedida de novo: só o CNPJ sem dados (C) volta ao provedor
    _, rel, _ = _rodar(tmp_path, monkeypatch, store=store, reusar_raw=True)
    assert rel["rfb"]["consultados"] == 1 and rel["rfb"]["zips_lidos"] == 0
    assert rel["rfb"]["nao_encontrados"] == [C]


def test_zip_ausente_com_sem_baixar_e_erro_claro_na_rodada(tmp_path, monkeypatch):
    with pytest.raises(FileNotFoundError, match="Empresas0.zip"):
        _rodar(tmp_path, monkeypatch)


def test_sem_receita_dir_o_padrao_fica_ao_lado_da_pasta_dos_brutos(tmp_path, monkeypatch):
    from sources.rfb.receita_mensal import diretorio_padrao
    monkeypatch.setenv("RAIO_X_RAW", str(tmp_path / "dados" / "raw"))
    assert diretorio_padrao() == tmp_path / "dados" / "receita"


def test_nao_encontrado_na_receita_mantem_os_socios_de_outra_fonte(tmp_path, monkeypatch):
    """C é pedido (empresa da BrasilAPI vem de outra fonte), a Receita não o tem: nada é apagado."""
    _zips(tmp_path)
    store = _loja()
    store.upsert_facts([
        _fato("empresa", C, fonte="brasilapi_cnpj", razao_social="ALFA LTDA"),
        _fato("socio", f"{C}:SOCIO ALFA", fonte="brasilapi_cnpj", cnpj=C, nome="SOCIO ALFA"),
    ])
    store, _, _ = _rodar(tmp_path, monkeypatch, store=store)
    assert [f.fonte for f in store.facts_by_tipo("empresa") if f.chave == C] == ["brasilapi_cnpj"]
    assert any(f.atributos["cnpj"] == C for f in store.facts_by_tipo("socio"))


def test_construir_o_pipeline_sem_endereco_nem_zips_falha_antes_de_coletar(tmp_path, monkeypatch):
    monkeypatch.delenv("RFB_CNPJ_BASE_URL", raising=False)
    monkeypatch.setenv("RAIO_X_RAW", str(tmp_path / "raw"))
    op = Opcoes(fontes=("camara", "rfb"), rfb_fonte="receita", receita_dir=str(tmp_path / "vazio"))
    with pytest.raises(RuntimeError, match="RFB_CNPJ_BASE_URL"):
        Pipeline(_loja(), op, log=lambda _: None)


def test_com_endereco_ou_zips_completos_ou_sem_receita_construir_passa(tmp_path, monkeypatch):
    monkeypatch.delenv("RFB_CNPJ_BASE_URL", raising=False)
    monkeypatch.setenv("RAIO_X_RAW", str(tmp_path / "raw"))
    base = {"rfb_fonte": "receita", "receita_dir": str(tmp_path / "receita"),
            "receita_competencia": COMPETENCIA}
    Pipeline(_loja(), Opcoes(fontes=("camara",), **base), log=lambda _: None)  # sem rfb nas fontes
    Pipeline(_loja(), Opcoes(fontes=("rfb",), limite_rfb=0, **base), log=lambda _: None)  # desligada
    Pipeline(_loja(), Opcoes(fontes=("rfb",), receita_baixar=False, **base), log=lambda _: None)
    monkeypatch.setenv("RFB_CNPJ_BASE_URL", "https://x.test/T")
    Pipeline(_loja(), Opcoes(fontes=("rfb",), **base), log=lambda _: None)
    monkeypatch.delenv("RFB_CNPJ_BASE_URL")
    _zips(tmp_path)
    Pipeline(_loja(), Opcoes(fontes=("rfb",), **base), log=lambda _: None)  # zips completos no disco
