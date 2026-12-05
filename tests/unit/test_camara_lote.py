"""Arquivos em lote da Câmara: presença em eventos e frentes parlamentares (issue #24, ADR-014).

As fixtures `camara_lote_*.csv` têm o cabeçalho REAL dos arquivos (conferido com `curl -r` em
2026-12-05) e linhas SINTÉTICAS (ids de evento e de frente inventados, deputados "Fixture"):
- evento encerrado, evento encerrado em outro trimestre, evento cancelado, evento por acontecer
  (o rótulo "Convocada" é inventado; só "Encerrada*" e "Cancelada" foram vistos no arquivo de 2025),
  evento sem nenhuma presença e presença de um evento que não está no arquivo de eventos;
- linha repetida e linha malformada (deputado vazio ou não numérico);
- frente de outra legislatura, repetição com outro papel e linha sem id de deputado.

Princípio: a presença registrada diz que o deputado marcou presença; não diz por que faltou, nem
que "trabalhou" ou "não trabalhou". O arquivo de presença lista, para evento futuro, quem é
ESPERADO (documentação oficial), então só evento encerrado conta.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from sources.camara.dumps import url_dump
from sources.camara.lote import (
    frentes_do_lote,
    presencas_do_lote,
    url_frentes_deputados,
)
from sources.camara.source import FONTE, CamaraSource

FIX = Path(__file__).parent / "fixtures"
EVENTOS = FIX / "camara_lote_eventos_2025.csv"
ORGAOS = FIX / "camara_lote_eventos_orgaos_2025.csv"
PRESENCA = FIX / "camara_lote_presenca_2025.csv"
FRENTES = FIX / "camara_lote_frentes_deputados.csv"
Q1 = ("2025-01-01", "2025-03-31")


def _presencas(ini="2025-01-01", fim="2025-12-31", **kw):
    return presencas_do_lote([EVENTOS], [ORGAOS], [PRESENCA], ini, fim, **kw)


def _pares(presencas):
    return sorted((p["idEvento"], p["idDeputado"]) for p in presencas)


# ---------- endereços oficiais ----------

def test_urls_seguem_o_padrao_oficial_dos_arquivos_em_lote():
    base = "https://dadosabertos.camara.leg.br/arquivos"
    assert url_dump("eventos", 2025) == f"{base}/eventos/csv/eventos-2025.csv"
    assert url_dump("eventosOrgaos", 2025) == f"{base}/eventosOrgaos/csv/eventosOrgaos-2025.csv"
    assert url_dump("eventosPresencaDeputados", 2025) == (
        f"{base}/eventosPresencaDeputados/csv/eventosPresencaDeputados-2025.csv")
    # as frentes não têm ano no nome: um arquivo só, com todas as legislaturas
    assert url_frentes_deputados() == f"{base}/frentesDeputados/csv/frentesDeputados.csv"


# ---------- presença: caso normal ----------

def test_presenca_de_evento_encerrado_na_janela_traz_tipo_data_e_orgaos():
    presencas, _ = _presencas(*Q1)
    p = next(x for x in presencas if (x["idEvento"], x["idDeputado"]) == ("9001", "204355"))
    assert p == {"idEvento": "9001", "uriEvento": "https://dadosabertos.camara.leg.br/api/v2/eventos/9001",
                 "idDeputado": "204355", "dataHoraInicio": "2025-03-10T10:00:00",
                 "tipoEvento": "Reunião Deliberativa", "orgaos": ["CCJC", "CFT"]}


def test_so_evento_encerrado_dentro_da_janela_vira_presenca():
    presencas, _ = _presencas(*Q1)
    assert _pares(presencas) == [("9001", "204351"), ("9001", "204355"), ("9001", "204444"),
                                 ("9002", "204351")]


def test_janela_do_ano_inclui_o_evento_de_junho():
    presencas, _ = _presencas()
    assert ("9005", "204351") in _pares(presencas)


def test_evento_sem_orgao_no_arquivo_de_orgaos_fica_com_lista_vazia():
    presencas, _ = _presencas()
    assert next(x for x in presencas if x["idEvento"] == "9002")["orgaos"] == ["PLEN"]
    # 9005 tem órgão; um evento sem linha em eventosOrgaos ficaria []: simulado trocando o arquivo
    sem_orgaos, _ = presencas_do_lote([EVENTOS], [], [PRESENCA], *Q1)
    assert all(x["orgaos"] == [] for x in sem_orgaos)


# ---------- presença: o que NÃO vira fato, e a contagem do porquê ----------

def test_descartes_sao_contados_por_motivo():
    _, descartadas = _presencas(*Q1)
    assert descartadas == {"evento_nao_encerrado": 2,   # 9003 cancelado, 9004 por acontecer
                           "fora_da_janela": 1,         # 9005 (junho)
                           "evento_desconhecido": 1,    # 9999 não está em eventos-2025
                           "linha_invalida": 2,         # deputado vazio e "abc"
                           "repetida": 1,               # 9001/204351 duas vezes
                           "deputado_fora_do_escopo": 0,
                           # não é descarte: quantos eventos encerrados a janela tinha (9001, 9002 e 9006, que não tem presença),
                           # para o pipeline desconfiar de "janela com eventos e zero presenças"
                           "eventos_encerrados_na_janela": 3}


@pytest.mark.parametrize("situacao", [" Encerrada", "ENCERRADA (Final)", "encerrada (termo) ", "Encerrada"])
def test_situacao_do_evento_e_comparada_sem_espaco_nem_caixa(tmp_path, situacao):
    eventos = tmp_path / "eventos-2025.csv"
    eventos.write_text(EVENTOS.read_text(encoding="utf-8").replace('"Encerrada";', f'"{situacao}";', 1),
                       encoding="utf-8")
    presencas, descartadas = presencas_do_lote([eventos], [ORGAOS], [PRESENCA], *Q1)
    assert ("9001", "204355") in _pares(presencas)  # o evento 9001 é o da primeira linha trocada
    assert descartadas["evento_nao_encerrado"] == 2  # só 9003 e 9004, como antes


def test_evento_cancelado_nao_gera_presenca_mesmo_com_linha_no_arquivo():
    presencas, _ = _presencas()
    assert "9003" not in {p["idEvento"] for p in presencas}


def test_evento_por_acontecer_lista_esperados_e_nao_presentes():
    presencas, _ = _presencas()
    assert "9004" not in {p["idEvento"] for p in presencas}


def test_evento_sem_lista_de_presenca_nao_gera_nada_e_nao_quebra():
    presencas, _ = _presencas()
    assert "9006" not in {p["idEvento"] for p in presencas}


def test_deputado_fora_do_escopo_e_descartado_e_contado():
    presencas, descartadas = _presencas(*Q1, deputado_ids={"204351", "204355"})
    assert {p["idDeputado"] for p in presencas} == {"204351", "204355"}
    assert descartadas["deputado_fora_do_escopo"] == 1  # 204444 no evento 9001


def test_linha_repetida_vira_uma_presenca_so():
    presencas, _ = _presencas(*Q1)
    assert _pares(presencas).count(("9001", "204351")) == 1


def test_arquivo_truncado_e_erro_claro_com_o_nome_do_arquivo(tmp_path):
    truncado = tmp_path / "eventosPresencaDeputados-2025.csv"
    truncado.write_bytes(PRESENCA.read_bytes()[:-30])  # corta no meio da última linha
    with pytest.raises(ValueError, match=r"eventosPresencaDeputados-2025\.csv.*linha curta"):
        presencas_do_lote([EVENTOS], [ORGAOS], [truncado], *Q1)


def test_arquivo_sem_a_coluna_esperada_e_erro_claro(tmp_path):
    ruim = tmp_path / "eventos-2025.csv"
    ruim.write_text('"id";"uri"\n"1";"x"\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"eventos-2025\.csv.*faltam as colunas"):
        presencas_do_lote([ruim], [ORGAOS], [PRESENCA], *Q1)


def test_janela_invertida_e_recusada():
    with pytest.raises(ValueError, match="depois do fim"):
        _presencas("2025-12-31", "2025-01-01")


# ---------- frentes ----------

def _frentes(legislatura=57, **kw):
    return frentes_do_lote([FRENTES], legislatura, **kw)


def test_frente_traz_titulo_papel_e_legislatura_da_legislatura_pedida():
    frentes, _ = _frentes()
    f = next(x for x in frentes if (x["id"], x["deputado_id"]) == ("91001", "204355"))
    assert f == {"id": "91001", "uri": "https://dadosabertos.camara.leg.br/api/v2/frentes/91001",
                 "titulo": "Frente Parlamentar Mista de Exemplo A", "deputado_id": "204355",
                 "cargo": "Coordenador", "legislatura": 57}


def test_so_a_legislatura_pedida_entra():
    frentes, _ = _frentes(56)
    assert [(f["id"], f["deputado_id"]) for f in frentes] == [("91003", "204351")]


def test_repeticao_do_mesmo_deputado_na_frente_guarda_o_papel_de_coordenador():
    frentes, descartadas = _frentes()
    do_204351 = [f for f in frentes if (f["id"], f["deputado_id"]) == ("91001", "204351")]
    assert [f["cargo"] for f in do_204351] == ["Coordenador"]
    assert descartadas["repetida"] == 1


def test_linha_da_legislatura_sem_id_de_deputado_e_descartada_e_contada():
    frentes, descartadas = _frentes()
    assert "91004" not in {f["id"] for f in frentes}
    assert descartadas["linha_invalida"] == 1


def test_linha_de_legislatura_antiga_sem_id_nao_conta_como_invalida():
    # os arquivos antigos só têm o NOME do deputado: não é defeito, é época; fica de fora sem ruído
    _, descartadas = _frentes(57)
    assert descartadas["linha_invalida"] == 1  # só a de 91004 (legislatura 57)


def test_frente_de_deputado_fora_do_escopo_e_descartada():
    frentes, descartadas = _frentes(deputado_ids={"204351"})
    assert {f["deputado_id"] for f in frentes} == {"204351"}
    assert descartadas["deputado_fora_do_escopo"] == 2  # 204355 em 91001, 204444 em 91002


# ---------- normalize: Fact rastreável ----------

def _fonte() -> CamaraSource:
    return CamaraSource(client=object())


def test_presenca_vira_fato_com_chave_estavel_e_rastreabilidade():
    presencas, _ = _presencas(*Q1)
    fatos = _fonte().normalize({"presencas": presencas})
    f = next(x for x in fatos if x.chave == "9001:204355")
    assert (f.tipo, f.fonte, f.id_oficial) == ("presenca", FONTE, "9001")
    assert f.url == "https://dadosabertos.camara.leg.br/api/v2/eventos/9001"
    assert f.atributos == {"evento_id": "9001", "deputado_id": "204355", "data": "2025-03-10",
                           "tipo_evento": "Reunião Deliberativa", "orgaos": ["CCJC", "CFT"]}
    assert len({x.chave for x in fatos}) == len(fatos) == 4


def test_frente_vira_fato_com_papel_normalizado_e_rastreabilidade():
    frentes, _ = _frentes()
    fatos = _fonte().normalize({"frentes": frentes})
    f = next(x for x in fatos if x.chave == "91001:204355")
    assert (f.tipo, f.fonte, f.id_oficial) == ("frente", FONTE, "91001")
    assert f.url == "https://dadosabertos.camara.leg.br/api/v2/frentes/91001"
    assert f.atributos == {"frente_id": "91001", "titulo": "Frente Parlamentar Mista de Exemplo A",
                           "deputado_id": "204355", "papel": "coordenador", "legislatura": 57}
    assert {x.atributos["papel"] for x in fatos} == {"coordenador", "membro"}


@pytest.mark.parametrize("cargo,papel", [("Membro", "membro"), ("Coordenador", "coordenador"),
                                         ("Coordernador", "coordenador"),  # erro de grafia no arquivo
                                         ("  coordenador ", "coordenador"), ("", None)])
def test_papel_da_frente_e_normalizado(cargo, papel):
    bruto = {"id": "1", "uri": "u", "titulo": "T", "deputado_id": "2", "cargo": cargo,
             "legislatura": 57}
    assert _fonte().normalize({"frentes": [bruto]})[0].atributos["papel"] == papel


def test_normalize_sem_presencas_nem_frentes_continua_igual():
    assert _fonte().normalize({"deputados": []}) == []


def test_fatos_novos_nao_carregam_nenhum_cpf_nem_nome_de_deputado():
    presencas, _ = _presencas()
    frentes, _ = _frentes()
    fatos = _fonte().normalize({"presencas": presencas, "frentes": frentes})
    campos = {k for f in fatos for k in f.atributos}
    assert campos == {"evento_id", "deputado_id", "data", "tipo_evento", "orgaos",
                      "frente_id", "titulo", "papel", "legislatura"}
