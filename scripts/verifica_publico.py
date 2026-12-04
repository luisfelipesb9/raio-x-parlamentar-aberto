"""Verificação do banco público enxuto contra a origem pseudonimizada (ADR-011).

Uso: python -m scripts.verifica_publico --origem BANCO_ORIGEM --publico BANCO_PUBLICO

O banco público não tem as despesas cruas, então `scripts.verifica` (que recalcula do bruto) só roda na
origem. Esta conferência roda NO público e o compara com a origem de onde ele saiu.

O que confere:
  1. tabelas: o público tem exatamente as 8 tabelas esperadas (tabela ou view a mais ou a menos diverge);
  2. origem: o sha256 do arquivo de origem bate com `publicacao_meta.origem_sha256`;
  3. meta: todas as chaves que `publicar` sempre grava estão em `publicacao_meta` (chave ausente ou de tipo
     errado é divergência: o arquivo foi truncado ou alterado);
  4. findings: `finding` do público e o da origem têm as mesmas linhas, como MULTICONJUNTO (linha duplicada
     diverge) e com o conteúdo completo (cf, payload e explicação comparados como JSON, não como texto);
  5. inferencia: cada linha de `inferencia` é um finding da origem, também como multiconjunto e com o payload
     completo. Exceção deliberada: `publicar` grava a inferência SEM as evidências (o regressivo só lê id,
     regra, deputado e CF), então a comparação zera `evidencias` do lado da origem e só isso;
  6. fatos: os fatos dos `tipos_integrais` declarados no meta são idênticos aos da origem (contagem e resumo
     por tipo; em divergência, ids faltando/a mais/diferentes), exceto o `voto` de votação não nominal, que
     `publicar` corta de propósito; os demais fatos do público existem idênticos na origem, são citados como
     evidência por algum finding (senão estão "fora do corte", o que a minimização LGPD não admite), e toda
     evidência dos findings tem o fato no público;
  7. contagens: as contagens de `publicacao_meta` (fatos por tipo, `n_fatos_origem`, `n_deputados`,
     `n_findings`, janela de votos, cobertura por fonte) batem com a origem, e `fatos_publicados_por_tipo`,
     `n_nos` e `n_arestas` batem com o próprio arquivo público;
  8. cpf: nenhum CPF íntegro de terceiro no público (a varredura de `ingest.varredura`).

O que NÃO confere (sai na tabela como "não verificado", nunca como ok):
  - o conteúdo de `graph_node` e `graph_edge`: só a contagem (contra o meta). Recalcular o grafo exigiria
    `graph.project`, que esta conferência não importa para continuar independente de quem gerou o arquivo;
  - o conteúdo de `entity_link` e `entity_ambiguity`: só passam pela varredura de CPF.
Limites que ficam: a janela de votos e a cobertura por fonte usam os mesmos métodos do `Store` que o `publicar`
usa (um erro neles apareceria nos dois lados); o resumo dos fatos é um hash de 64 bits do DuckDB (detecta
alteração, não resiste a quem queira forjá-la, que poderia refazer o meta também); e o sha256 só prova que o
arquivo de origem indicado é o que gerou o `publicar`, não que a origem esteja certa (isso é do `make verifica`).

Independência: não importa o motor, o grafo, a API nem `publicar`. Só lê os dois bancos (`repo.Store`, somente
leitura) e a varredura de CPF já existente. Ids citados na saída passam pelo detector de CPF e são mascarados.

Código de saída: 0 sem divergência; 1 com divergência; 2 em uso errado (arquivo inexistente ou que não é um
banco DuckDB legível). "Não verificado" não é aprovação: aparece na tabela e no resumo, e não reprova.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from ingest.pseudonimizar import CPF_EM_TEXTO
from ingest.varredura import tem_cpf, varrer_banco
from repo.store import Store
from scripts.verifica import DIVERGE, NAO_VERIFICADO, OK, ROTULO_STATUS, Linha

AUSENTE = object()  # chave que `publicacao_meta` não traz (ou traz com o tipo errado)
MAX_IDS = 5  # quantos ids citar no detalhe de uma divergência
MASCARA = "[CPF mascarado]"
TABELAS_ESPERADAS = frozenset({"fact", "finding", "entity_link", "entity_ambiguity", "graph_node", "graph_edge",
                               "inferencia", "publicacao_meta"})
# chave de `publicacao_meta` -> tipo esperado do valor (o que `publicar.build._meta` sempre grava)
CHAVES_DO_META: dict[str, type | tuple[type, ...]] = {
    "contract_version": str, "gerado_em": str, "grafo_em": str, "origem_sha256": str, "n_fatos_origem": int,
    "contagem_por_tipo": dict, "fatos_publicados_por_tipo": dict, "tipos_integrais": list,
    "cobertura_fontes": list, "janela_votos": dict, "n_deputados": int, "n_findings": int, "n_nos": int,
    "n_arestas": int}
# Resumo de uma linha da tabela `fact`: concat com separador e NULL explícito, hash de 64 bits do DuckDB.
_LINHA_FATO = ("hash(concat_ws(chr(31), tipo, chave, coalesce(atributos::VARCHAR, '<nulo>'), coalesce(fonte, '<nulo>'), "
               "coalesce(id_oficial, '<nulo>'), coalesce(url, '<nulo>'), coalesce(coletado_em::VARCHAR, '<nulo>')))")
# `publicar` não leva o voto de votação não nominal (votação simbólica não é voto individual).
_VOTO_SIMBOLICO = ("(tipo = 'voto' AND EXISTS (SELECT 1 FROM fact o WHERE o.tipo = 'votacao' AND o.chave = "
                   "json_extract_string(fact.atributos, '$.votacao_id') AND "
                   "coalesce(json_extract_string(o.atributos, '$.nominal'), 'false') <> 'true'))")
_EVIDENCIAS = ("SELECT DISTINCT json_extract_string(e, '$.tipo') AS tipo, json_extract_string(e, '$.id_oficial') "
               "AS id_oficial FROM (SELECT unnest(from_json(json_extract(payload, '$.evidencias'), '[\"JSON\"]')) "
               "AS e FROM finding) WHERE json_extract_string(e, '$.tipo') IS NOT NULL AND "
               "json_extract_string(e, '$.id_oficial') IS NOT NULL")
LIMITES = (
    Linha("grafo", "conteúdo de graph_node e graph_edge", "—", "—", NAO_VERIFICADO,
          "só a contagem é conferida (contra o meta); recalcular o grafo exigiria graph.project, que esta "
          "conferência não importa"),
    Linha("vinculos", "conteúdo de entity_link e entity_ambiguity", "—", "—", NAO_VERIFICADO,
          "só passam pela varredura de CPF; o conteúdo não é comparado com a origem"))


class EntradaInvalida(ValueError):
    """Arquivo que não é um banco DuckDB legível (erro de uso, código 2)."""


@dataclass
class Resultado:
    linhas: list[Linha] = field(default_factory=list)
    origem: str = ""
    publico: str = ""

    @property
    def divergencias(self) -> int:
        return sum(1 for lin in self.linhas if lin.status == DIVERGE)

    @property
    def nao_verificados(self) -> int:
        return sum(1 for lin in self.linhas if lin.status == NAO_VERIFICADO)


# --------------------------------------------------------------------------- utilidades
def _mascarar(texto: str) -> str:
    """Troca por `[CPF mascarado]` o que o detector de CPF reconhece (ids citados na saída podem trazer um)."""
    return CPF_EM_TEXTO.sub(lambda m: MASCARA if tem_cpf(m.group()) else m.group(), texto)


def _citar(ids: Iterable[str]) -> str:
    ids = sorted(_mascarar(str(i)) for i in ids)
    return ", ".join(ids[:MAX_IDS]) + (f" e mais {len(ids) - MAX_IDS}" if len(ids) > MAX_IDS else "")


def _sha256(arquivo: Path) -> str:
    h = hashlib.sha256()
    with arquivo.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _iso(momento: datetime | None) -> str | None:
    return momento.astimezone(UTC).isoformat() if momento else None


def _canon(texto: str | None) -> str:
    """JSON em forma canônica (chaves ordenadas, sem espaços): a comparação é do conteúdo, não do texto."""
    try:
        return json.dumps(json.loads(texto), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return f"<json inválido: {texto!r}>"


def _abrir(caminho: Path, rotulo: str) -> Store:
    try:
        return Store(caminho, read_only=True)
    except duckdb.Error as erro:
        raise EntradaInvalida(f"o banco {rotulo} não é um arquivo DuckDB legível: {caminho} "
                              f"({str(erro).splitlines()[0][:120]})") from None


def _linha(verificacao: str, item: str, esperado: Any, obtido: Any, detalhe: str = "", mostrar: Any = str) -> Linha:
    """`esperado` é o que a origem (ou o arquivo público, nas conferências internas) diz; `obtido`, o que o
    `publicacao_meta` ou o público afirma. `mostrar` só formata a tabela; a comparação é sobre os valores.
    Valor ausente do meta é divergência: `publicar` sempre grava todas as chaves."""
    if obtido is AUSENTE:
        return Linha(verificacao, item, mostrar(esperado), "—", DIVERGE,
                     "chave ausente (ou de tipo errado) em publicacao_meta: o `publicar` sempre a grava, "
                     "o arquivo foi truncado ou alterado")
    igual = esperado == obtido
    return Linha(verificacao, item, mostrar(esperado), mostrar(obtido), OK if igual else DIVERGE,
                 "" if igual else detalhe)


def _meta_tipada(meta: dict[str, Any], chave: str) -> Any:
    valor = meta.get(chave, AUSENTE)
    esperado = CHAVES_DO_META[chave]
    if valor is AUSENTE or isinstance(valor, bool) or not isinstance(valor, esperado):
        return AUSENTE
    return valor


def _contar(store: Store, tabela: str) -> int:
    return int(store.con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0])


def _contagem_por_tipo(store: Store) -> dict[str, int]:
    return {r[0]: int(r[1]) for r in store.con.execute("SELECT tipo, count(*) FROM fact GROUP BY 1").fetchall()}


# --------------------------------------------------------------------------- tabelas e meta
def _tabelas(store: Store) -> set[str]:
    rows = store.con.execute(
        "SELECT table_name FROM duckdb_tables() WHERE NOT internal AND database_name = current_database() "
        "UNION ALL SELECT view_name FROM duckdb_views() WHERE NOT internal AND database_name = current_database()"
    ).fetchall()
    return {r[0] for r in rows}


def _conferir_tabelas(publico: Store) -> tuple[Linha, bool]:
    """Devolve a linha e se dá para seguir (sem tabela faltando, as demais consultas não têm o que ler)."""
    achadas = _tabelas(publico)
    faltam, a_mais = TABELAS_ESPERADAS - achadas, achadas - TABELAS_ESPERADAS
    detalhe = "; ".join(p for p in (
        f"faltam: {', '.join(sorted(faltam))}" if faltam else "",
        f"a mais: {', '.join(sorted(a_mais))}" if a_mais else "") if p)
    lin = Linha("tabelas", "tabelas do arquivo público", f"{len(TABELAS_ESPERADAS)} tabelas esperadas",
                f"{len(achadas - a_mais)} esperadas, {len(a_mais)} a mais", OK if not detalhe else DIVERGE, detalhe)
    return lin, not faltam


def _conferir_chaves_do_meta(meta: dict[str, Any]) -> list[Linha]:
    ruins = [c for c in CHAVES_DO_META if _meta_tipada(meta, c) is AUSENTE]
    return [Linha("contagens", "chaves do publicacao_meta", "todas presentes",
                  "todas presentes" if not ruins else f"faltam ou têm tipo errado: {', '.join(ruins)}",
                  OK if not ruins else DIVERGE,
                  "" if not ruins else "o `publicar` sempre grava todas: o arquivo foi truncado ou alterado")]


def _conferir_hash(origem: Path, meta: dict[str, Any]) -> list[Linha]:
    return [_linha("origem", "sha256 do arquivo de origem", _sha256(origem), _meta_tipada(meta, "origem_sha256"),
                   "o arquivo de origem não é o que gerou este público (foi alterado ou é outro)")]


# --------------------------------------------------------------------------- findings e inferência
def _linhas_finding(store: Store) -> Counter[tuple]:
    rows = store.con.execute(
        "SELECT id, deputado_id, regra, cf, payload::VARCHAR, explanation::VARCHAR FROM finding").fetchall()
    return Counter((r[0], r[1], r[2], r[3], _canon(r[4]), _canon(r[5])) for r in rows)


def _conferir_findings(origem: Store, publico: Store) -> list[Linha]:
    a, b = _linhas_finding(origem), _linhas_finding(publico)
    ids_a, ids_b = Counter(k[0] for k in a.elements()), Counter(k[0] for k in b.elements())
    faltam, a_mais = ids_a - ids_b, ids_b - ids_a
    detalhe_ids = "; ".join(p for p in (
        f"{sum(faltam.values())} faltam no público ({_citar(faltam)})" if faltam else "",
        f"{sum(a_mais.values())} a mais no público ({_citar(a_mais)})" if a_mais else "") if p)
    diferentes = ({k[0] for k in (a - b)} | {k[0] for k in (b - a)}) - faltam.keys() - a_mais.keys()
    return [
        _linha("findings", "quantidade", sum(a.values()), sum(b.values()), detalhe_ids),
        _linha("findings", "ids", "0 faltando, 0 a mais",
               f"{sum(faltam.values())} faltando, {sum(a_mais.values())} a mais", detalhe_ids),
        _linha("findings", "conteúdo (cf, payload, explicação)", "0 diferentes", f"{len(diferentes)} diferentes",
               f"{len(diferentes)} com conteúdo diferente ({_citar(diferentes)})"),
    ]


def _sem_evidencias(texto: str) -> str:
    """O payload do finding como a `inferencia` o grava: sem as evidências (e só isso)."""
    try:
        dados = json.loads(texto)
        dados["evidencias"] = []
        return json.dumps(dados, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError, AttributeError):
        return f"<json inválido: {texto!r}>"


def _conferir_inferencia(origem: Store, publico: Store) -> list[Linha]:
    esperado = Counter((r[0], r[1], r[2], _sem_evidencias(r[3])) for r in origem.con.execute(
        "SELECT id, deputado_id, regra, payload::VARCHAR FROM finding").fetchall())
    obtido: Counter[tuple] = Counter()
    for dep, regra, payload in publico.con.execute(
            "SELECT deputado_id, regra, payload::VARCHAR FROM inferencia").fetchall():
        try:
            fid = json.loads(payload).get("id")
        except (TypeError, ValueError, AttributeError):
            fid = None
        obtido[(fid, dep, regra, _canon(payload))] += 1
    faltam, a_mais = esperado - obtido, obtido - esperado
    detalhe = "; ".join(p for p in (
        f"{sum(faltam.values())} findings da origem sem a linha igual em inferencia ({_citar(k[0] for k in faltam)})"
        if faltam else "",
        f"{sum(a_mais.values())} linhas de inferencia a mais ou com conteúdo diferente "
        f"({_citar(str(k[0]) for k in a_mais)})" if a_mais else "") if p)
    return [Linha("inferencia", "findings da origem em `inferencia` (payload sem evidências)",
                  str(sum(esperado.values())), str(sum(obtido.values())),
                  OK if not faltam and not a_mais else DIVERGE, detalhe)]


# --------------------------------------------------------------------------- fatos
def _resumo_fatos(store: Store, tipos: Sequence[str], *, sem_voto_simbolico: bool) -> dict[str, tuple[int, int]]:
    if not tipos:
        return {}
    extra = f" AND NOT {_VOTO_SIMBOLICO}" if sem_voto_simbolico else ""
    rows = store.con.execute(
        f"SELECT tipo, count(*), sum({_LINHA_FATO}::HUGEINT) FROM fact WHERE tipo IN ({','.join('?' * len(tipos))})"
        f"{extra} GROUP BY tipo", list(tipos)).fetchall()
    return {r[0]: (int(r[1]), int(r[2])) for r in rows}


def _hashes_do_tipo(store: Store, tipo: str, *, sem_voto_simbolico: bool) -> Counter[tuple[str, int]]:
    extra = f" AND NOT {_VOTO_SIMBOLICO}" if sem_voto_simbolico else ""
    return Counter((r[0], int(r[1])) for r in store.con.execute(
        f"SELECT chave, {_LINHA_FATO} FROM fact WHERE tipo = ?{extra}", [tipo]).fetchall())


def _conferir_fatos_integrais(origem: Store, publico: Store, tipos: list[str]) -> list[Linha]:
    a = _resumo_fatos(origem, tipos, sem_voto_simbolico=True)
    b = _resumo_fatos(publico, tipos, sem_voto_simbolico=False)
    out = []
    for tipo in sorted(tipos):
        ra, rb = a.get(tipo, (0, 0)), b.get(tipo, (0, 0))
        detalhe = ""
        if ra != rb:
            ca = _hashes_do_tipo(origem, tipo, sem_voto_simbolico=True)
            cb = _hashes_do_tipo(publico, tipo, sem_voto_simbolico=False)
            ids_a, ids_b = Counter(k[0] for k in ca.elements()), Counter(k[0] for k in cb.elements())
            faltam, a_mais = ids_a - ids_b, ids_b - ids_a
            diferentes = ({k[0] for k in (ca - cb)} | {k[0] for k in (cb - ca)}) - faltam.keys() - a_mais.keys()
            detalhe = "; ".join(p for p in (
                f"{sum(faltam.values())} faltam no público ({_citar(faltam)})" if faltam else "",
                f"{sum(a_mais.values())} a mais no público ({_citar(a_mais)})" if a_mais else "",
                f"{len(diferentes)} com conteúdo diferente ({_citar(diferentes)})" if diferentes else "") if p)
        out.append(Linha("fatos", f"fatos integrais de {tipo}", f"{ra[0]} (resumo {ra[1] & 0xFFFF:04x})",
                         f"{rb[0]} (resumo {rb[1] & 0xFFFF:04x})", OK if ra == rb else DIVERGE, detalhe))
    return out


def _conferir_fatos_do_corte(origem: Store, publico: Store, tipos: list[str]) -> list[Linha]:
    marcas = ",".join("?" * len(tipos)) if tipos else "NULL"
    filtro = f"tipo NOT IN ({marcas})" if tipos else "true"
    ps = publico.con.execute(f"SELECT tipo, chave, {_LINHA_FATO} FROM fact WHERE {filtro}", tipos).fetchall()
    cont = Counter((r[0], r[1], int(r[2])) for r in ps)
    por_tipo: dict[str, list[str]] = {}
    for tipo, chave, _ in cont:
        por_tipo.setdefault(tipo, []).append(chave)
    na_origem: set[tuple[str, str, int]] = set()
    for tipo, chaves in por_tipo.items():
        for i in range(0, len(chaves), 500):
            lote = chaves[i:i + 500]
            for chave, h in origem.con.execute(
                    f"SELECT chave, {_LINHA_FATO} FROM fact WHERE tipo = ? AND chave IN ({','.join('?' * len(lote))})",
                    [tipo, *lote]).fetchall():
                na_origem.add((tipo, chave, int(h)))
    ruins = [k for k, n in cont.items() if k not in na_origem or n > 1]
    fora = publico.con.execute(
        f"WITH ev AS ({_EVIDENCIAS}) SELECT tipo, chave FROM fact WHERE {filtro} AND NOT EXISTS "
        "(SELECT 1 FROM ev WHERE ev.tipo = fact.tipo AND ev.id_oficial = fact.id_oficial)", tipos).fetchall()
    sem_fato = publico.con.execute(
        f"WITH ev AS ({_EVIDENCIAS}) SELECT ev.tipo, ev.id_oficial FROM ev WHERE NOT EXISTS "
        "(SELECT 1 FROM fact f WHERE f.tipo = ev.tipo AND f.id_oficial = ev.id_oficial)").fetchall()
    return [
        Linha("fatos", "fatos não integrais iguais aos da origem", f"{len(ps)} iguais",
              f"{len(ps) - len(ruins)} iguais", OK if not ruins else DIVERGE,
              f"{len(ruins)} ausentes da origem, com conteúdo diferente ou duplicados ({_citar(k[1] for k in ruins)})"),
        Linha("fatos", "fatos fora do corte (não integrais e sem evidência)", "0", str(len(fora)),
              OK if not fora else DIVERGE,
              f"{len(fora)} fato(s) que nenhum finding cita: sobra que não deveria ser publicada "
              f"({_citar(f'{t}:{c}' for t, c in fora)})"),
        Linha("fatos", "evidências dos findings com o fato no público", "0 sem o fato", f"{len(sem_fato)} sem o fato",
              OK if not sem_fato else DIVERGE,
              f"{len(sem_fato)} evidência(s) sem o fato correspondente ({_citar(f'{t}:{c}' for t, c in sem_fato)})"),
    ]


def _conferir_fatos(origem: Store, publico: Store, meta: dict[str, Any]) -> list[Linha]:
    integrais = _meta_tipada(meta, "tipos_integrais")
    if integrais is AUSENTE:
        return [_linha("fatos", "tipos_integrais do meta", "lista de tipos", AUSENTE)]
    tipos = [str(t) for t in integrais]
    return _conferir_fatos_integrais(origem, publico, tipos) + _conferir_fatos_do_corte(origem, publico, tipos)


# --------------------------------------------------------------------------- contagens
def _janela(store: Store) -> dict[str, Any]:
    j = store.janela_votos()
    return {"inicio": j.inicio.isoformat() if j.inicio else None,
            "fim": j.fim.isoformat() if j.fim else None, "n_votacoes": j.n_votacoes,
            "n_votacoes_nominais": j.n_votacoes_nominais,
            "n_votacoes_com_orientacao": j.n_votacoes_com_orientacao}


def _cobertura(store: Store) -> dict[str, dict[str, Any]]:
    return {f.fonte: {"fonte": f.fonte, "tipos": f.tipos, "n_fatos": f.n_fatos,
                      "coletado_em_min": _iso(f.coletado_em_min), "coletado_em_max": _iso(f.coletado_em_max)}
            for f in store.cobertura_fontes()}


def _mostrar_janela(j: Any) -> str:
    if not isinstance(j, dict):
        return str(j)
    return (f"{j.get('n_votacoes')} votações ({j.get('n_votacoes_nominais')} nominais, "
            f"{j.get('n_votacoes_com_orientacao')} com orientação), {j.get('inicio')}..{j.get('fim')}")


def _resumo_fonte(c: dict[str, Any] | None) -> str:
    if c is None:
        return "ausente"
    return (f"{c.get('n_fatos')} fatos, coletado {str(c.get('coletado_em_min'))[:10]}.."
            f"{str(c.get('coletado_em_max'))[:10]}")


def _conferir_cobertura(origem: Store, declarado: Any) -> list[Linha]:
    esperado = _cobertura(origem)
    if declarado is AUSENTE:
        return [_linha("contagens", "cobertura por fonte", len(esperado), AUSENTE)]
    obtido = {c.get("fonte"): c for c in declarado if isinstance(c, dict)}
    out = []
    for fonte in sorted(esperado.keys() | obtido.keys(), key=str):
        igual = esperado.get(fonte) == obtido.get(fonte)
        out.append(Linha("contagens", f"cobertura da fonte {_mascarar(str(fonte))}",
                         _resumo_fonte(esperado.get(fonte)), _resumo_fonte(obtido.get(fonte)),
                         OK if igual else DIVERGE, "" if igual else "cobertura do meta difere da origem"))
    return out


def _por_tipo(meta: dict[str, Any], chave: str, reais: dict[str, int], item: str, detalhe: str) -> list[Linha]:
    declarado = _meta_tipada(meta, chave)
    if declarado is AUSENTE:
        return [_linha("contagens", item.format(tipo="(por tipo)"), sum(reais.values()), AUSENTE)]
    return [_linha("contagens", item.format(tipo=_mascarar(str(tipo))), reais.get(tipo, 0), declarado.get(tipo, 0),
                   detalhe) for tipo in sorted(reais.keys() | declarado.keys(), key=str)]


def _conferir_contagens(origem: Store, publico: Store, meta: dict[str, Any]) -> list[Linha]:
    tipos_origem, tipos_publico = _contagem_por_tipo(origem), _contagem_por_tipo(publico)
    out = _por_tipo(meta, "contagem_por_tipo", tipos_origem, "fatos de {tipo}", "contagem do meta difere da origem")
    out.append(_linha("contagens", "n_fatos_origem", sum(tipos_origem.values()), _meta_tipada(meta, "n_fatos_origem"),
                      "total de fatos do meta difere da origem"))
    out.append(_linha("contagens", "n_deputados", tipos_origem.get("deputado", 0), _meta_tipada(meta, "n_deputados"),
                      "deputados do meta diferem da origem"))
    out.append(_linha("contagens", "n_findings", _contar(origem, "finding"), _meta_tipada(meta, "n_findings"),
                      "findings do meta diferem da origem"))
    out.append(_linha("contagens", "janela de votos", _janela(origem), _meta_tipada(meta, "janela_votos"),
                      "janela de votos do meta difere da origem", _mostrar_janela))
    out += _conferir_cobertura(origem, _meta_tipada(meta, "cobertura_fontes"))
    # o que o meta afirma sobre o próprio arquivo público
    out += _por_tipo(meta, "fatos_publicados_por_tipo", tipos_publico, "fatos publicados de {tipo}",
                     "o meta declara outra quantidade que a do arquivo")
    out.append(_linha("contagens", "n_nos", _contar(publico, "graph_node"), _meta_tipada(meta, "n_nos"),
                      "nós do meta diferem de graph_node"))
    out.append(_linha("contagens", "n_arestas", _contar(publico, "graph_edge"), _meta_tipada(meta, "n_arestas"),
                      "arestas do meta diferem de graph_edge"))
    return out


# --------------------------------------------------------------------------- CPF e orquestração
def _conferir_cpf(publico: Store) -> list[Linha]:
    achados = varrer_banco(publico)
    onde = Counter((a.tipo, a.campo) for a in achados)  # só onde está, nunca o valor nem a chave
    detalhe = "; ".join(f"{_mascarar(tipo)} campo {campo} ({n})" for (tipo, campo), n in sorted(onde.items()))
    return [_linha("cpf", "CPF íntegro de terceiro no público", 0, len(achados),
                   f"{len(achados)} ocorrência(s) em: {detalhe}" if achados else "")]


def verificar(origem: Path | str, publico: Path | str) -> Resultado:
    """Levanta `EntradaInvalida` se um dos arquivos não for um banco DuckDB legível."""
    origem, publico = Path(origem), Path(publico)
    res = Resultado(origem=origem.name, publico=publico.name)
    pub = _abrir(publico, "público")
    org = None
    try:
        org = _abrir(origem, "de origem")
        lin, segue = _conferir_tabelas(pub)
        res.linhas.append(lin)
        if not segue:
            return res
        if not pub.publicado():
            res.linhas.append(Linha(
                "publico", "banco público", "gerado por `make publicar`", "sem publicacao_meta preenchida",
                DIVERGE, "não é um arquivo gerado por `make publicar` (faltam as tabelas ou a chave "
                         "`gerado_em`): nada a conferir contra a origem"))
            return res
        meta = pub.load_publicacao_meta()
        res.linhas += _conferir_hash(origem, meta)
        res.linhas += _conferir_findings(org, pub)
        res.linhas += _conferir_inferencia(org, pub)
        res.linhas += _conferir_fatos(org, pub, meta)
        res.linhas += _conferir_chaves_do_meta(meta)
        res.linhas += _conferir_contagens(org, pub, meta)
        res.linhas += _conferir_cpf(pub)
        res.linhas += LIMITES
        return res
    finally:
        pub.con.close()
        if org is not None:
            org.con.close()


# --------------------------------------------------------------------------- saída
def renderizar_tabela(res: Resultado) -> str:
    cab = ("verificação", "item", "origem (esperado)", "público (obtido)", "status")
    linhas = [cab] + [(lin.verificacao, lin.item, lin.esperado, lin.obtido, ROTULO_STATUS[lin.status])
                      for lin in res.linhas]
    larg = [max(len(str(r[i])) for r in linhas) for i in range(len(cab))]
    fmt = "  ".join(f"{{:<{w}}}" for w in larg)
    out = [fmt.format(*cab), "  ".join("-" * w for w in larg)]
    out += [fmt.format(*r) for r in linhas[1:]]
    for lin in res.linhas:
        if lin.status != OK and lin.detalhe:
            out.append(f"  ! {lin.verificacao} · {lin.item}: {lin.detalhe}")
    n_ok = sum(1 for lin in res.linhas if lin.status == OK)
    out.append(f"{len(res.linhas)} conferências: {n_ok} ok, {res.divergencias} com divergência, "
               f"{res.nao_verificados} não verificadas")
    return _mascarar("\n".join(out))


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.verifica_publico",
                                 description="Confere o banco público enxuto contra a origem pseudonimizada.")
    ap.add_argument("--origem", type=Path, required=True, help="banco pseudonimizado de onde o público saiu")
    ap.add_argument("--publico", type=Path, required=True, help="banco público enxuto gerado por `publicar`")
    args = ap.parse_args(argv)
    for rotulo, caminho in (("origem", args.origem), ("público", args.publico)):
        if not caminho.is_file():
            ap.error(f"banco de {rotulo} não encontrado: {caminho}")
    try:
        res = verificar(args.origem, args.publico)
    except EntradaInvalida as erro:
        ap.error(str(erro))
    except duckdb.Error as erro:
        ap.error(f"não consegui ler um dos bancos como um banco DuckDB com o esquema esperado "
                 f"({str(erro).splitlines()[0][:160]})")
    print(renderizar_tabela(res))
    return 1 if res.divergencias else 0


if __name__ == "__main__":
    sys.exit(main())
