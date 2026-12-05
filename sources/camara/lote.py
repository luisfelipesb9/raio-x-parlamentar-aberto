"""Arquivos em lote da Câmara: presença em eventos e frentes parlamentares (issue #24, ADR-014).

`https://dadosabertos.camara.leg.br/arquivos/<conjunto>/csv/...` (tamanhos medidos em 2026-12-05; contagem de
linhas marcada "estimado" é tamanho ÷ média de uma fatia, não contagem do arquivo inteiro):
- `eventos-<ano>.csv` (2,4 MB em 2025): id, uri, dataHoraInicio, situacao, descricaoTipo, ...
- `eventosOrgaos-<ano>.csv` (0,4 MB): idEvento, siglaOrgao (um evento pode ter mais de um órgão);
- `eventosPresencaDeputados-<ano>.csv` (17,4 MB, ~110 mil linhas, estimado): idEvento, dataHoraInicio, idDeputado;
- `frentesDeputados.csv` (98 MB, UM arquivo com as legislaturas 52 a 57): id e título da frente,
  deputado_.id, deputado_.idLegislatura e deputado_.titulo (Membro/Coordenador).
Mesmo formato dos dumps de votações (`dumps.py`): UTF-8 com BOM, separador `;`, tudo entre aspas.

Funções puras sobre arquivos já baixados; devolvem as linhas no formato do "bruto" que
`CamaraSource.normalize` entende (`presencas`, `frentes`) e a contagem do que foi descartado, por
motivo, para o relatório da coleta. Nada aqui chama a rede.

Cuidado de leitura (documentação oficial): para evento FUTURO já cadastrado, o arquivo de presença
lista os deputados ESPERADOS (membros dos órgãos), não os presentes. Por isso só evento com
situação "Encerrada*" vira presença. Evento cancelado ou ausente do arquivo de eventos também não.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable
from datetime import date
from pathlib import Path

from sources.camara.dumps import BASE_DUMPS, ler_csv

CONJUNTO_FRENTES = "frentesDeputados"
COLUNAS = {
    "eventos": ("id", "uri", "dataHoraInicio", "situacao", "descricaoTipo"),
    "eventosOrgaos": ("idEvento", "siglaOrgao"),
    "eventosPresencaDeputados": ("idEvento", "uriEvento", "idDeputado"),
    CONJUNTO_FRENTES: ("id", "uri", "titulo", "deputado_.id", "deputado_.idLegislatura",
                       "deputado_.titulo"),
}
SITUACAO_ENCERRADA = "encerrada"  # prefixo, sem espaço nem caixa: "Encerrada", "Encerrada (Final)", "Encerrada (Termo)"
LEGISLATURA_PADRAO = 57


def url_frentes_deputados() -> str:
    return f"{BASE_DUMPS}/{CONJUNTO_FRENTES}/csv/{CONJUNTO_FRENTES}.csv"


def _data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _id_numerico(texto: str) -> str | None:
    texto = (texto or "").strip()
    return texto if texto.isdigit() else None


# ---------- presença ----------

def presencas_do_lote(arq_eventos: Iterable[Path | str], arq_orgaos: Iterable[Path | str],
                      arq_presencas: Iterable[Path | str], inicio: str, fim: str,
                      deputado_ids: Collection[str] | None = None
                      ) -> tuple[list[dict], dict[str, int]]:
    """(presenças, descartadas) de eventos ENCERRADOS entre `inicio` e `fim` (ISO, inclusivo).

    Cada presença: idEvento, uriEvento, idDeputado, dataHoraInicio, tipoEvento (descricaoTipo do
    evento) e orgaos (siglas, em ordem alfabética; [] se o evento não consta em eventosOrgaos).
    `deputado_ids`: só esses deputados (None = todos). `descartadas` conta o que ficou de fora:
    evento_nao_encerrado, fora_da_janela, evento_desconhecido (a presença cita um evento que não
    está no arquivo de eventos), linha_invalida (deputado vazio ou não numérico), repetida e
    deputado_fora_do_escopo. A chave `eventos_encerrados_na_janela` não é descarte: é quantos eventos
    encerrados a janela tinha (informativa)."""
    ini, ate = date.fromisoformat(inicio), date.fromisoformat(fim)
    if ini > ate:
        raise ValueError(f"início ({inicio}) depois do fim ({fim})")
    escopo = None if deputado_ids is None else {str(i) for i in deputado_ids}

    encerrados: dict[str, dict[str, str]] = {}
    motivo_do_resto: dict[str, str] = {}
    for caminho in arq_eventos:
        for r in ler_csv(caminho, COLUNAS["eventos"]):
            if not r["situacao"].strip().casefold().startswith(SITUACAO_ENCERRADA):
                motivo_do_resto[r["id"]] = "evento_nao_encerrado"
            elif (d := _data(r["dataHoraInicio"])) is None or not ini <= d <= ate:
                motivo_do_resto[r["id"]] = "fora_da_janela"
            else:
                encerrados[r["id"]] = {"uriEvento": r["uri"], "dataHoraInicio": r["dataHoraInicio"],
                                       "tipoEvento": r["descricaoTipo"]}

    orgaos: dict[str, set[str]] = {}
    for caminho in arq_orgaos:
        for r in ler_csv(caminho, COLUNAS["eventosOrgaos"]):
            if r["idEvento"] in encerrados and r["siglaOrgao"]:
                orgaos.setdefault(r["idEvento"], set()).add(r["siglaOrgao"])

    descartadas: Counter[str] = Counter(dict.fromkeys(
        ("evento_nao_encerrado", "fora_da_janela", "evento_desconhecido", "linha_invalida",
         "repetida", "deputado_fora_do_escopo"), 0))
    # não é descarte: quantos eventos encerrados a janela tinha. Janela com eventos e zero presenças
    # lidas é sinal de arquivo ou formato mudado, e o pipeline não apaga o que já tinha
    descartadas["eventos_encerrados_na_janela"] = len(encerrados)
    vistas: set[tuple[str, str]] = set()
    presencas: list[dict] = []
    for caminho in arq_presencas:
        for r in ler_csv(caminho, COLUNAS["eventosPresencaDeputados"]):
            dep = _id_numerico(r["idDeputado"])
            if dep is None or not _id_numerico(r["idEvento"]):
                descartadas["linha_invalida"] += 1
                continue
            evento = encerrados.get(r["idEvento"])
            if evento is None:
                descartadas[motivo_do_resto.get(r["idEvento"], "evento_desconhecido")] += 1
                continue
            if escopo is not None and dep not in escopo:
                descartadas["deputado_fora_do_escopo"] += 1
                continue
            if (r["idEvento"], dep) in vistas:
                descartadas["repetida"] += 1
                continue
            vistas.add((r["idEvento"], dep))
            presencas.append({"idEvento": r["idEvento"], "uriEvento": evento["uriEvento"],
                              "idDeputado": dep, "dataHoraInicio": evento["dataHoraInicio"],
                              "tipoEvento": evento["tipoEvento"],
                              "orgaos": sorted(orgaos.get(r["idEvento"], ()))})
    return presencas, dict(descartadas)


# ---------- frentes ----------

def frentes_do_lote(arq_frentes_deputados: Iterable[Path | str],
                    legislatura: int = LEGISLATURA_PADRAO,
                    deputado_ids: Collection[str] | None = None
                    ) -> tuple[list[dict], dict[str, int]]:
    """(frentes, descartadas): uma linha por par (frente, deputado) da `legislatura`.

    Cada linha: id e uri da frente, titulo, deputado_id, cargo (o "titulo" do deputado na frente,
    como vem no arquivo: Membro, Coordenador) e legislatura. O arquivo traz as legislaturas 52 a 57;
    as antigas só têm o NOME do deputado (sem id), então só se olha a legislatura pedida. Linha da
    legislatura pedida sem id de frente ou de deputado é `linha_invalida`. O mesmo par repetido com
    cargos diferentes guarda o de coordenador (`repetida` conta a que sobrou de fora)."""
    escopo = None if deputado_ids is None else {str(i) for i in deputado_ids}
    alvo = str(legislatura)
    descartadas: Counter[str] = Counter(dict.fromkeys(
        ("linha_invalida", "repetida", "deputado_fora_do_escopo"), 0))
    por_par: dict[tuple[str, str], dict] = {}
    for caminho in arq_frentes_deputados:
        for r in ler_csv(caminho, COLUNAS[CONJUNTO_FRENTES]):
            if r["deputado_.idLegislatura"].strip() != alvo:
                continue
            frente, dep = _id_numerico(r["id"]), _id_numerico(r["deputado_.id"])
            if frente is None or dep is None:
                descartadas["linha_invalida"] += 1
                continue
            if escopo is not None and dep not in escopo:
                descartadas["deputado_fora_do_escopo"] += 1
                continue
            linha = {"id": frente, "uri": r["uri"], "titulo": r["titulo"], "deputado_id": dep,
                     "cargo": r["deputado_.titulo"], "legislatura": legislatura}
            antiga = por_par.get((frente, dep))
            if antiga is not None:
                descartadas["repetida"] += 1
                if not _coordena(antiga) and _coordena(linha):
                    por_par[(frente, dep)] = linha
                continue
            por_par[(frente, dep)] = linha
    return list(por_par.values()), dict(descartadas)


def _coordena(linha: dict) -> bool:
    return linha["cargo"].strip().lower().startswith("coord")
