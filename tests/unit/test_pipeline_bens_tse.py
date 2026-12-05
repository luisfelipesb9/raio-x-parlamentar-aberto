"""Passo `bem_declarado` do pipeline (ADR-013): só candidatos ligados a deputado com identidade firme.

Sem rede: fonte falsa que herda de TseSource e devolve as candidaturas e os bens combinados abaixo,
ou a fonte real sobre zips falsos (o CPF plantado na descrição nunca chega ao banco). Os números que
fecham como CPF são calculados aqui (nunca escritos por extenso: `scripts/checa_pii.py`).
"""
from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

import sources.base
from contracts import Fact
from ingest.pipeline import Opcoes, Pipeline, opcoes_da_cli
from ingest.pseudonimizar import dv_ok
from ingest.varredura import varrer_banco
from repo.store import Store
from sources.tse.source import FONTE_BENS, TseSource
from tests.unit.test_src_tse import _servidor, _zip
from tests.unit.test_src_tse_bens import URL_BENS

CONJ = ("candidatos", "receitas", "votacao")


def cpf(base9: str) -> str:
    d = [int(c) for c in base9]
    for n in (9, 10):
        soma = sum(v * p for v, p in zip(d, range(n + 1, 1, -1), strict=True))
        d.append((soma * 10 % 11) % 10)
    return "".join(map(str, d))


CPF_DEP = cpf("529982247")
CPF_PLANTADO = cpf("111444777")
SQ_FECHA_COMO_CPF = cpf("900000017")  # SQ_CANDIDATO real tem 11 dígitos e às vezes fecha como CPF
SQ_B, SQ_FORA = "90000000002", "90000000009"
assert dv_ok(SQ_FECHA_COMO_CPF) and dv_ok(CPF_PLANTADO)


def _cand(sq: str, nome: str, cpf_: str = "", partido: str = "PX", uf: str = "AA") -> dict:
    return {"ANO_ELEICAO": "2022", "SQ_CANDIDATO": sq, "NR_CPF_CANDIDATO": cpf_,
            "NM_CANDIDATO": nome, "NM_URNA_CANDIDATO": nome, "DS_CARGO": "DEPUTADO FEDERAL",
            "SG_UF": uf, "SG_PARTIDO": partido, "DS_SIT_TOT_TURNO": "ELEITO"}


def _bem(sq: str, ordem: int, valor: str = "100,00", uf: str = "AA") -> dict:
    return {"ANO_ELEICAO": "2022", "SG_UF": uf, "SQ_CANDIDATO": sq,
            "NR_ORDEM_BEM_CANDIDATO": str(ordem), "CD_TIPO_BEM_CANDIDATO": "12",
            "DS_TIPO_BEM_CANDIDATO": "Casa", "VR_BEM_CANDIDATO": valor}


def _dep(id_: str, nome: str, cpf_: str | None = None, partido: str = "PX", uf: str = "AA") -> Fact:
    return Fact(tipo="deputado", chave=id_, fonte="t", id_oficial=id_, url="https://x",
                atributos={"nome": nome, "uf": uf, "partido": partido, "cpf": cpf_})


class TseComBens(TseSource):
    def __init__(self, candidatos: list[dict], bens: list[dict]):
        self.candidatos, self.bens = candidatos, bens
        self.pedidos_bens: list[dict] = []

    def fetch_por_uf(self, uf=None, ano=2022, conjuntos=CONJ, reusar_raw=False) -> Iterator[dict]:
        yield {"ano": ano, "uf": "AA", "candidatos": self.candidatos, "receitas": [],
               "votacao": [], "municipios_ibge": []}

    def fetch_bens(self, uf, ano=2022, reusar_raw=False) -> dict:
        self.pedidos_bens.append({"uf": uf, "ano": ano, "reusar_raw": reusar_raw})
        return {"ano": ano, "uf": uf, "bens": self.bens}


def _rodar(src: TseSource, deputados: list[Fact], store: Store | None = None, **kw
           ) -> tuple[Store, dict]:
    store = store or Store(":memory:")
    store.upsert_facts(deputados)
    kw.setdefault("incluir_bens_tse", True)
    pipe = Pipeline(store, Opcoes(fontes=("tse",), **kw), registry={"tse": lambda: src},
                    log=lambda _: None)
    return store, pipe.executar()


def _bens(store: Store) -> dict[str, Fact]:
    return {f.chave: f for f in store.facts_by_tipo("bem_declarado")}


# ---------- quem entra ----------

def test_bem_de_candidato_ligado_a_deputado_por_cpf_vira_fato_com_deputado_id():
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)],
                     [_bem(SQ_FECHA_COMO_CPF, 1, "350000,50"), _bem(SQ_FECHA_COMO_CPF, 2)])
    store, rel = _rodar(src, [_dep("1", "ANA TESTE", CPF_DEP)])
    bens = _bens(store)
    assert set(bens) == {f"2022:{SQ_FECHA_COMO_CPF}:1", f"2022:{SQ_FECHA_COMO_CPF}:2"}
    a = bens[f"2022:{SQ_FECHA_COMO_CPF}:1"].atributos
    assert (a["deputado_id"], a["deputado_cf"], a["valor"]) == ("1", 1.0, 350000.5)
    assert bens[f"2022:{SQ_FECHA_COMO_CPF}:1"].fonte == FONTE_BENS
    assert rel["tse"]["bens_declarados"] == 2
    assert src.pedidos_bens == [{"uf": "AA", "ano": 2022, "reusar_raw": False}]


def test_bem_de_candidato_que_nao_e_deputado_ou_nao_esta_na_base_nao_e_gravado():
    src = TseComBens(
        [_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP), _cand(SQ_B, "BETO SEM MANDATO")],
        [_bem(SQ_FECHA_COMO_CPF, 1), _bem(SQ_B, 1), _bem(SQ_FORA, 1)])
    store, _ = _rodar(src, [_dep("1", "ANA TESTE", CPF_DEP)])
    assert {f.atributos["sq_candidato"] for f in store.facts_by_tipo("bem_declarado")} == {
        SQ_FECHA_COMO_CPF}


def test_identidade_so_por_nome_e_partido_cf_07_nao_recebe_bens():
    # dois deputados homônimos na mesma UF: só o partido desempata (cf 0,7), pouco para patrimônio
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", partido="PX")],
                     [_bem(SQ_FECHA_COMO_CPF, 1)])
    store, _ = _rodar(src, [_dep("1", "ANA TESTE", partido="PX"), _dep("2", "ANA TESTE",
                                                                       partido="PY")])
    cand = store.facts_by_tipo("candidatura")[0].atributos
    assert (cand["deputado_id"], cand["deputado_cf"]) == ("1", 0.7)  # a candidatura foi ligada
    assert store.facts_by_tipo("bem_declarado") == []


def test_identidade_por_nome_unico_cf_08_recebe_bens_e_guarda_o_cf():
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE")], [_bem(SQ_FECHA_COMO_CPF, 1)])
    store, _ = _rodar(src, [_dep("1", "ANA TESTE")])
    [f] = store.facts_by_tipo("bem_declarado")
    assert (f.atributos["deputado_id"], f.atributos["deputado_cf"]) == ("1", 0.8)


# ---------- opt-in, reuso e regravação ----------

def test_sem_a_opcao_nenhum_bem_e_buscado():
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)], [_bem(SQ_FECHA_COMO_CPF, 1)])
    store, rel = _rodar(src, [_dep("1", "ANA TESTE", CPF_DEP)], incluir_bens_tse=False)
    assert src.pedidos_bens == [] and store.facts_by_tipo("bem_declarado") == []
    assert "bens_declarados" not in rel["tse"]


def test_reusar_raw_e_o_ano_chegam_ao_fetch_bens():
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)], [])
    _rodar(src, [_dep("1", "ANA TESTE", CPF_DEP)], reusar_raw=True)
    assert src.pedidos_bens == [{"uf": "AA", "ano": 2022, "reusar_raw": True}]


def test_so_a_eleicao_de_2022_e_coletada_outro_ano_e_recusado_antes_de_coletar():
    src = TseComBens([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)], [])
    with pytest.raises(ValueError, match="2022"):
        _rodar(src, [_dep("1", "ANA TESTE", CPF_DEP)], ano_eleicao=2018)
    assert src.pedidos_bens == []


def test_cf_ausente_na_candidatura_bloqueia_os_bens_nao_vira_certeza_maxima():
    src = TseComBens([], [_bem(SQ_FECHA_COMO_CPF, 1)])
    cand = Fact(tipo="candidatura", chave=SQ_FECHA_COMO_CPF, fonte="t", id_oficial="x", url="https://x",
                atributos={"ano": 2022, "uf": "AA", "deputado_id": "1"})  # sem deputado_cf
    pipe = Pipeline(Store(":memory:"), Opcoes(fontes=("tse",), incluir_bens_tse=True),
                    registry={"tse": lambda: src}, log=lambda _: None)
    assert pipe._gravar_bens(src, "AA", [cand], [SQ_FECHA_COMO_CPF]) == 0
    assert pipe.store.facts_by_tipo("bem_declarado") == []


def test_bem_gravado_com_identidade_firme_some_quando_a_identidade_deixa_de_ser_firme():
    cands = [_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", partido="PX")]
    bens = [_bem(SQ_FECHA_COMO_CPF, 1)]
    store, _ = _rodar(TseComBens(cands, bens), [_dep("1", "ANA TESTE", partido="PX")])
    assert [f.atributos["deputado_cf"] for f in store.facts_by_tipo("bem_declarado")] == [0.8]
    assert [f.chave for f in store.bens_do_deputado("1")] == [f"2022:{SQ_FECHA_COMO_CPF}:1"]
    # aparece um homônimo na mesma UF: a candidatura cai para 0,7 e, desta vez, SEM --bens-tse
    store, _ = _rodar(TseComBens(cands, bens), [_dep("2", "ANA TESTE", partido="PY")], store,
                      incluir_bens_tse=False)
    assert store.facts_by_tipo("candidatura")[0].atributos["deputado_cf"] == 0.7
    assert store.facts_by_tipo("bem_declarado") == []
    assert store.bens_do_deputado("1") == []


def test_sem_a_flag_o_bem_de_quem_continua_com_identidade_firme_e_preservado():
    cands = [_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)]
    deps = [_dep("1", "ANA TESTE", CPF_DEP)]
    store, _ = _rodar(TseComBens(cands, [_bem(SQ_FECHA_COMO_CPF, 1)]), deps)
    store, _ = _rodar(TseComBens(cands, []), deps, store, incluir_bens_tse=False)
    assert len(store.facts_by_tipo("bem_declarado")) == 1


def test_regravar_remove_o_bem_que_sumiu_e_preserva_o_de_outra_uf():
    store = Store(":memory:")
    outra_uf = Fact(tipo="bem_declarado", chave="2022:123:1", fonte=FONTE_BENS, id_oficial="123:1",
                    url="https://x", atributos={"ano": 2022, "sq_candidato": "123"})
    store.upsert_facts([outra_uf])
    deps = [_dep("1", "ANA TESTE", CPF_DEP)]
    cands = [_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)]
    _rodar(TseComBens(cands, [_bem(SQ_FECHA_COMO_CPF, 1), _bem(SQ_FECHA_COMO_CPF, 2)]), deps, store)
    _rodar(TseComBens(cands, [_bem(SQ_FECHA_COMO_CPF, 1)]), deps, store)
    assert set(_bens(store)) == {f"2022:{SQ_FECHA_COMO_CPF}:1", "2022:123:1"}


def test_fonte_sem_fetch_bens_com_a_opcao_ligada_falha_antes_de_coletar():
    class Antiga(TseSource):
        fetch_bens = None  # type: ignore[assignment]

    with pytest.raises(ValueError, match="fetch_bens"):
        _rodar(Antiga(client=object()), [])


def test_linhas_descartadas_na_leitura_sao_avisadas_so_com_a_contagem():
    class Descarta(TseComBens):
        def fetch_bens(self, uf, ano=2022, reusar_raw=False):
            return {**super().fetch_bens(uf, ano, reusar_raw), "linhas_descartadas": 3}

    logs: list[str] = []
    src = Descarta([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)], [_bem(SQ_FECHA_COMO_CPF, 1)])
    store = Store(":memory:")
    store.upsert_facts([_dep("1", "ANA TESTE", CPF_DEP)])
    Pipeline(store, Opcoes(fontes=("tse",), incluir_bens_tse=True), registry={"tse": lambda: src},
             log=logs.append).executar()
    assert any("3 linha(s) descartada(s)" in m for m in logs)


def test_cli_tem_a_flag_bens_tse_desligada_por_padrao():
    assert opcoes_da_cli(["--fontes", "tse"])[0].incluir_bens_tse is False
    assert opcoes_da_cli(["--fontes", "tse", "--bens-tse"])[0].incluir_bens_tse is True


# ---------- privacidade ponta a ponta: a fonte real sobre zips falsos ----------

def _csv_com_cpf_na_descricao() -> bytes:
    cab = ('"DT_GERACAO";"HH_GERACAO";"ANO_ELEICAO";"CD_TIPO_ELEICAO";"NM_TIPO_ELEICAO";"CD_ELEICAO";'
           '"DS_ELEICAO";"DT_ELEICAO";"SG_UF";"SG_UE";"NM_UE";"SQ_CANDIDATO";"NR_ORDEM_BEM_CANDIDATO";'
           '"CD_TIPO_BEM_CANDIDATO";"DS_TIPO_BEM_CANDIDATO";"DS_BEM_CANDIDATO";"VR_BEM_CANDIDATO";'
           '"DT_ULT_ATUAL_BEM_CANDIDATO";"HH_ULT_ATUAL_BEM_CANDIDATO"')
    pontuado = f"{CPF_PLANTADO[:3]}.{CPF_PLANTADO[3:6]}.{CPF_PLANTADO[6:9]}-{CPF_PLANTADO[9:]}"
    linha = (f'"01/01/2023";"10:00:00";"2022";"2";"Ordinária";"544";"Gerais";"02/10/2022";"AA";"AA";'
             f'"ESTADO";"{SQ_FECHA_COMO_CPF}";"1";"12";"Casa";'
             f'"Casa do sócio CPF {CPF_PLANTADO}; também {pontuado}; Rua X, 10";"1.500,00";'
             f'"15/08/2022";"12:00:00"')
    return (cab + "\r\n" + linha + "\r\n").encode("latin-1")


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.base, "RAW_DIR", tmp_path)
    return tmp_path


def test_cpf_plantado_na_descricao_nunca_chega_ao_banco_ao_bruto_nem_a_varredura(raw_dir):
    class ComZips(TseComBens):
        def __init__(self):
            super().__init__([_cand(SQ_FECHA_COMO_CPF, "ANA TESTE", CPF_DEP)], [])
            self.client = _servidor({URL_BENS: _zip({"bem_candidato_2022_AA.csv":
                                                     _csv_com_cpf_na_descricao()})})

        fetch_bens = TseSource.fetch_bens

    store, rel = _rodar(ComZips(), [_dep("1", "ANA TESTE", CPF_DEP)])
    assert rel["tse"]["bens_declarados"] == 1
    [f] = store.facts_by_tipo("bem_declarado")
    assert f.atributos["valor"] == 1500.0
    tudo = json.dumps([x.model_dump(mode="json") for x in store.load_facts()], ensure_ascii=False)
    bruto = (raw_dir / "tse" / "tse_bens_2022_AA.json").read_text(encoding="utf-8")
    for onde in (tudo, bruto):
        assert CPF_PLANTADO not in onde and "Rua X" not in onde and "sócio" not in onde
    assert varrer_banco(store) == []
