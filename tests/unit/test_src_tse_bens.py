"""TseSource — bens declarados dos candidatos (`bem_declarado`, ADR-013).

Fixture SINTÉTICA e inventada (`tse_bem_candidato_sintetico.csv`): cabeçalho no formato do arquivo
oficial `bem_candidato_2022_<UF>.csv` (latin-1, ';', tudo entre aspas, vírgula decimal), mas UF
fictícia (XX), SQ_CANDIDATO e descrições inventados. A descrição livre traz de propósito endereço
com ponto e vírgula entre aspas, placa, número de conta e nome de terceiro: nada disso pode ser
gravado. Sem rede: zip e cliente HTTP falsos (os mesmos de test_src_tse).
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

import sources.base
from ingest.pseudonimizar import dv_ok
from sources.tse.source import FONTE_BENS, TseSource
from tests.unit.test_src_tse import CDN, _servidor, _zip

FIX = Path(__file__).parent / "fixtures"
URL_BENS = f"{CDN}/bem_candidato/bem_candidato_2022.zip"
CSV = (FIX / "tse_bem_candidato_sintetico.csv").read_bytes()
SQ = "90000000001"       # candidato com 4 bens (um com valor ausente, um inválido, uma ordem repetida)
SQ_FORA = "90000000002"  # existe no arquivo, mas não está na base
SQ_SEM_ORDEM = "90000000003"


def _zip_bens(csv: bytes = CSV) -> dict[str, bytes]:
    return {URL_BENS: _zip({
        "bem_candidato_2022_XX.csv": csv,
        "bem_candidato_2022_BR.csv": b"nao deve ser lido",
        "bem_candidato_2022_BRASIL.csv": b"nao deve ser lido",
        "leiame.pdf": b"%PDF",
    })}


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.base, "RAW_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def bruto(raw_dir) -> dict:
    return TseSource(client=_servidor(_zip_bens())).fetch_bens("XX")


@pytest.fixture
def fatos(bruto) -> list:
    return TseSource(client=object()).normalize(bruto)


def _por_chave(fatos) -> dict:
    return {f.chave: f for f in fatos}


# ---------- fetch_bens ----------

def test_fetch_bens_devolve_so_as_colunas_que_o_normalize_usa(bruto):
    assert bruto["ano"] == 2022 and bruto["uf"] == "XX"
    assert len(bruto["bens"]) == 8  # todas as linhas do arquivo (todos os cargos)
    assert set(bruto["bens"][0]) == {
        "ANO_ELEICAO", "SG_UF", "SQ_CANDIDATO", "NR_ORDEM_BEM_CANDIDATO", "CD_TIPO_BEM_CANDIDATO",
        "DS_TIPO_BEM_CANDIDATO", "VR_BEM_CANDIDATO"}


def test_a_descricao_livre_do_bem_nunca_e_lida_nem_gravada_no_bruto(bruto, raw_dir):
    texto = json.dumps(bruto, ensure_ascii=False)
    gravado = (raw_dir / "tse" / "tse_bens_2022_XX.json").read_text(encoding="utf-8")
    for pedaco in ("Rua das Flores", "ZZZ0A00", "00000-0", "FULANA", "BELTRANO", "DS_BEM_CANDIDATO"):
        assert pedaco not in texto and pedaco not in gravado


def test_ponto_e_virgula_entre_aspas_na_descricao_nao_desloca_as_colunas(bruto):
    primeira = bruto["bens"][0]
    assert primeira["VR_BEM_CANDIDATO"] == "350000,50"
    assert primeira["DS_TIPO_BEM_CANDIDATO"] == "Casa"


def test_fetch_bens_le_so_o_membro_da_uf_por_range(raw_dir):
    visto: list = []
    TseSource(client=_servidor(_zip_bens(), visto)).fetch_bens("XX")
    gets = [r for m, u, r in visto if m == "GET" and u == URL_BENS]
    assert gets and all(gets)  # nenhum GET sem cabeçalho Range


def test_fetch_bens_grava_o_bruto_e_registra_no_manifesto(raw_dir):
    TseSource(client=_servidor(_zip_bens())).fetch_bens("XX")
    assert (raw_dir / "tse" / "tse_bens_2022_XX.json").is_file()
    manifesto = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    assert [(i["fonte"], i["arquivo"]) for i in manifesto["arquivos"]] == [
        ("tse", "tse_bens_2022_XX.json")]


def test_reusar_raw_nao_toca_na_rede(raw_dir):
    primeiro = TseSource(client=_servidor(_zip_bens())).fetch_bens("XX")

    def falha(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"requisição inesperada: {request.url}")

    de_novo = TseSource(client=httpx.Client(transport=httpx.MockTransport(falha))).fetch_bens(
        "XX", reusar_raw=True)
    assert de_novo == primeiro


def test_reusar_raw_ignora_bruto_de_outro_ano_e_baixa_de_novo(raw_dir):
    TseSource(client=_servidor(_zip_bens())).fetch_bens("XX")
    caminho = raw_dir / "tse" / "tse_bens_2022_XX.json"
    caminho.write_text(json.dumps({"ano": 2018, "uf": "XX", "bens": []}), encoding="utf-8")
    de_novo = TseSource(client=_servidor(_zip_bens())).fetch_bens("XX", reusar_raw=True)
    assert len(de_novo["bens"]) == 8


@pytest.mark.parametrize("uf", ["XXX", "1", "", "../XX"])
def test_fetch_bens_recusa_uf_invalida(raw_dir, uf):
    with pytest.raises(ValueError, match="uf"):
        TseSource(client=_servidor(_zip_bens())).fetch_bens(uf)


def test_fetch_bens_uf_sem_arquivo_no_zip_da_erro_claro(raw_dir):
    with pytest.raises(ValueError, match="bem_candidato_2022_YY.csv"):
        TseSource(client=_servidor(_zip_bens())).fetch_bens("YY")


def test_fetch_bens_cabecalho_sem_coluna_esperada_da_erro_claro(raw_dir):
    zips = _zip_bens('"X";"Y"\r\n"1";"2"\r\n'.encode("latin-1"))
    with pytest.raises(ValueError, match="SQ_CANDIDATO"):
        TseSource(client=_servidor(zips)).fetch_bens("XX")


# ---------- normalize ----------

def test_bem_declarado_tem_atributos_exatos_e_rastreabilidade(fatos):
    f = _por_chave(fatos)[f"2022:{SQ}:1"]
    assert (f.tipo, f.fonte, f.id_oficial, f.url) == (
        "bem_declarado", FONTE_BENS, f"{SQ}:1", URL_BENS)
    assert f.atributos == {
        "ano": 2022, "sq_candidato": SQ, "ordem": 1, "tipo_bem_codigo": 12, "tipo_bem": "Casa",
        "valor": 350000.5}
    assert isinstance(f.atributos["valor"], float)


def test_todo_fato_tem_fonte_id_oficial_e_url(fatos):
    assert fatos and all(f.fonte and f.id_oficial and f.url for f in fatos)


def test_descricao_livre_e_dado_de_terceiros_nao_chegam_ao_fato(fatos):
    texto = json.dumps([f.model_dump(mode="json") for f in fatos], ensure_ascii=False)
    for pedaco in ("Rua das Flores", "ZZZ0A00", "00000-0", "FULANA", "BELTRANO", "cônjuge"):
        assert pedaco not in texto


def test_valor_ausente_ou_ilegivel_fica_none_e_o_bem_continua(fatos):
    por = _por_chave(fatos)
    assert por[f"2022:{SQ}:3"].atributos["valor"] is None   # ""
    assert por[f"2022:{SQ}:4"].atributos["valor"] is None   # "abc"
    assert por[f"2022:{SQ}:3"].atributos["tipo_bem"] == "Depósito bancário em conta corrente no País"


@pytest.mark.parametrize("texto,esperado", [
    ("1234,56", 1234.56), ("1.234,56", 1234.56), ("0,00", 0.0), ("-5,00", None), ("nan", None),
    ("inf", None)])
def test_valor_com_virgula_decimal_e_valores_absurdos(texto, esperado):
    linha = {"ANO_ELEICAO": "2022", "SG_UF": "XX", "SQ_CANDIDATO": SQ, "NR_ORDEM_BEM_CANDIDATO": "1",
             "CD_TIPO_BEM_CANDIDATO": "12", "DS_TIPO_BEM_CANDIDATO": "Casa",
             "VR_BEM_CANDIDATO": texto}
    [f] = TseSource(client=object()).normalize({"ano": 2022, "bens": [linha]})
    assert f.atributos["valor"] == esperado


def test_ordem_repetida_gera_chave_distinta_sem_perder_o_bem(fatos):
    por = _por_chave(fatos)
    assert por[f"2022:{SQ}:2"].atributos["valor"] == 45000.0
    assert por[f"2022:{SQ}:2#2"].atributos["valor"] == 1000.0


def test_bem_sem_ordem_usa_chave_sem_ordem_e_ordem_none(fatos):
    f = _por_chave(fatos)[f"2022:{SQ_SEM_ORDEM}:sem-ordem"]
    assert f.atributos["ordem"] is None and f.id_oficial == f"{SQ_SEM_ORDEM}:sem-ordem"


def test_linha_sem_sq_candidato_e_descartada(fatos):
    assert all(f.atributos["sq_candidato"] for f in fatos)
    assert len(fatos) == 7  # 8 linhas − a sem SQ


def test_normalize_nao_filtra_candidato_fora_da_base_quem_filtra_e_o_pipeline(fatos):
    assert {f.atributos["sq_candidato"] for f in fatos} == {SQ, SQ_FORA, SQ_SEM_ORDEM}


def test_normalize_sem_bens_devolve_vazio():
    assert TseSource(client=object()).normalize({"ano": 2022}) == []


def test_sq_que_fecha_como_cpf_nao_e_alterado_pelo_normalize():
    sq = next(f"9000000{n:04d}" for n in range(10_000) if dv_ok(f"9000000{n:04d}"))
    linha = {"ANO_ELEICAO": "2022", "SG_UF": "XX", "SQ_CANDIDATO": sq, "NR_ORDEM_BEM_CANDIDATO": "1",
             "CD_TIPO_BEM_CANDIDATO": "12", "DS_TIPO_BEM_CANDIDATO": "Casa",
             "VR_BEM_CANDIDATO": "10,00"}
    [f] = TseSource(client=object()).normalize({"ano": 2022, "bens": [linha]})
    assert f.atributos["sq_candidato"] == sq and f.chave == f"2022:{sq}:1"
