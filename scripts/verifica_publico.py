"""Verificação do banco público enxuto contra a origem pseudonimizada (ADR-011).

Uso: python -m scripts.verifica_publico --origem BANCO_ORIGEM --publico BANCO_PUBLICO

O banco público não tem as despesas cruas, então `scripts.verifica` (que recalcula do bruto) só roda na
origem. Esta conferência roda NO público e o compara com a origem de onde ele saiu:
  1. origem: o sha256 do arquivo de origem bate com `publicacao_meta.origem_sha256`;
  2. findings: `finding` do público tem os mesmos ids e o mesmo conteúdo (cf, payload, explicação) da origem;
  3. inferencia: a tabela `inferencia` (lida pelo /perguntar) tem os mesmos findings da origem;
  4. contagens: as contagens de `publicacao_meta` (fatos por tipo, findings, deputados, janela de votos,
     cobertura por fonte) batem com o que a origem tem de fato; os fatos publicados e o tamanho do grafo
     batem com o que o arquivo público tem de fato;
  5. cpf: nenhum CPF íntegro de terceiro no público (a mesma varredura de `ingest.varredura`).

Independência: não importa o motor, o grafo, a API nem `publicar` (o código que gerou o arquivo). Só lê
os dois bancos (`repo.Store`, somente leitura) e a varredura de CPF já existente.

Código de saída: 0 sem divergência; 1 com divergência; 2 em uso errado (arquivo inexistente). Como em
`scripts.verifica`, "não verificado" (chave ausente em `publicacao_meta`) não é aprovação: aparece na
tabela e não vira "ok", mas também não reprova.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ingest.varredura import varrer_banco
from repo.store import Store
from scripts.verifica import DIVERGE, NAO_VERIFICADO, OK, ROTULO_STATUS, Linha

AUSENTE = object()  # chave que `publicacao_meta` não traz
MAX_IDS = 5  # quantos ids citar no detalhe de uma divergência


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


# --------------------------------------------------------------------------- leitura
def _sha256(arquivo: Path) -> str:
    h = hashlib.sha256()
    with arquivo.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _iso(momento: datetime | None) -> str | None:
    return momento.astimezone(UTC).isoformat() if momento else None


def _findings(store: Store) -> dict[str, tuple]:
    rows = store.con.execute(
        "SELECT id, deputado_id, regra, cf, payload::VARCHAR, explanation::VARCHAR FROM finding").fetchall()
    return {r[0]: tuple(r[1:]) for r in rows}


def _inferencia(store: Store) -> set[tuple]:
    rows = store.con.execute(
        "SELECT json_extract_string(payload, '$.id'), deputado_id, regra, "
        "json_extract(payload, '$.cf')::DOUBLE FROM inferencia").fetchall()
    return {tuple(r) for r in rows}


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


def _contar(store: Store, tabela: str) -> int:
    return int(store.con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0])


# --------------------------------------------------------------------------- conferências
def _linha(verificacao: str, item: str, esperado: Any, obtido: Any, detalhe: str = "", mostrar: Any = str) -> Linha:
    """`esperado` é o que a origem (ou o arquivo público, nas conferências internas) diz; `obtido`, o que o
    `publicacao_meta` ou o público afirma. `mostrar` só formata a tabela; a comparação é sobre os valores."""
    if obtido is AUSENTE:
        return Linha(verificacao, item, mostrar(esperado), "—", NAO_VERIFICADO,
                     detalhe or "chave ausente em publicacao_meta: não há o que conferir")
    igual = esperado == obtido
    return Linha(verificacao, item, mostrar(esperado), mostrar(obtido), OK if igual else DIVERGE,
                 "" if igual else detalhe)


def _citar(ids: Sequence[str]) -> str:
    ids = sorted(ids)
    return ", ".join(ids[:MAX_IDS]) + (f" e mais {len(ids) - MAX_IDS}" if len(ids) > MAX_IDS else "")


def _conferir_hash(origem: Path, meta: dict[str, Any]) -> list[Linha]:
    return [_linha("origem", "sha256 do arquivo de origem", _sha256(origem), meta.get("origem_sha256", AUSENTE),
                   "o arquivo de origem não é o que gerou este público (foi alterado ou é outro)")]


def _conferir_findings(origem: Store, publico: Store) -> list[Linha]:
    a, b = _findings(origem), _findings(publico)
    faltam, a_mais = a.keys() - b.keys(), b.keys() - a.keys()
    detalhe_ids = "; ".join(p for p in (
        f"{len(faltam)} faltam no público ({_citar(list(faltam))})" if faltam else "",
        f"{len(a_mais)} a mais no público ({_citar(list(a_mais))})" if a_mais else "") if p)
    diferentes = [i for i in a.keys() & b.keys() if a[i] != b[i]]
    return [
        _linha("findings", "quantidade", len(a), len(b), detalhe_ids),
        _linha("findings", "ids", "0 faltando, 0 a mais", f"{len(faltam)} faltando, {len(a_mais)} a mais",
               detalhe_ids),
        _linha("findings", "conteúdo (cf, payload, explicação)", "0 diferentes", f"{len(diferentes)} diferentes",
               f"{len(diferentes)} com conteúdo diferente ({_citar(diferentes)})"),
    ]


def _conferir_inferencia(origem: Store, publico: Store) -> list[Linha]:
    esperado = {(i, *dados[:2], dados[2]) for i, dados in _findings(origem).items()}
    obtido = _inferencia(publico)
    faltam, a_mais = esperado - obtido, obtido - esperado
    detalhe = "; ".join(p for p in (
        f"{len(faltam)} findings da origem faltam em inferencia ({_citar([f[0] for f in faltam])})"
        if faltam else "",
        f"{len(a_mais)} linhas a mais em inferencia ({_citar([str(f[0]) for f in a_mais])})"
        if a_mais else "") if p)
    return [Linha("inferencia", "findings da origem em `inferencia`", str(len(esperado)),
                  str(len(obtido)), OK if not faltam and not a_mais else DIVERGE, detalhe)]


def _conferir_contagens(origem: Store, publico: Store, meta: dict[str, Any]) -> list[Linha]:
    out: list[Linha] = []
    tipos_origem = origem.contagem_por_tipo()
    declarado = meta.get("contagem_por_tipo", AUSENTE)
    if declarado is AUSENTE:
        out.append(_linha("contagens", "fatos por tipo", sum(tipos_origem.values()), AUSENTE))
    else:
        for tipo in sorted(tipos_origem.keys() | declarado.keys()):
            out.append(_linha("contagens", f"fatos de {tipo}", tipos_origem.get(tipo, 0),
                              declarado.get(tipo, 0), "contagem do meta difere da origem"))
    out.append(_linha("contagens", "n_fatos_origem", sum(tipos_origem.values()),
                      meta.get("n_fatos_origem", AUSENTE), "total de fatos do meta difere da origem"))
    out.append(_linha("contagens", "n_deputados", tipos_origem.get("deputado", 0),
                      meta.get("n_deputados", AUSENTE), "deputados do meta diferem da origem"))
    out.append(_linha("contagens", "n_findings", _contar(origem, "finding"),
                      meta.get("n_findings", AUSENTE), "findings do meta diferem da origem"))
    out.append(_linha("contagens", "janela de votos", _janela(origem), meta.get("janela_votos", AUSENTE),
                      "janela de votos do meta difere da origem", _mostrar_janela))
    out += _conferir_cobertura(origem, meta.get("cobertura_fontes", AUSENTE))
    # o que o meta afirma sobre o próprio arquivo público
    tipos_publico = publico.contagem_por_tipo()
    publicados = meta.get("fatos_publicados_por_tipo", AUSENTE)
    if publicados is AUSENTE:
        out.append(_linha("contagens", "fatos publicados por tipo", sum(tipos_publico.values()), AUSENTE))
    else:
        for tipo in sorted(tipos_publico.keys() | publicados.keys()):
            out.append(_linha("contagens", f"fatos publicados de {tipo}", tipos_publico.get(tipo, 0),
                              publicados.get(tipo, 0), "o meta declara outra quantidade que a do arquivo"))
    out.append(_linha("contagens", "n_nos", _contar(publico, "graph_node"), meta.get("n_nos", AUSENTE),
                      "nós do meta diferem de graph_node"))
    out.append(_linha("contagens", "n_arestas", _contar(publico, "graph_edge"), meta.get("n_arestas", AUSENTE),
                      "arestas do meta diferem de graph_edge"))
    return out


def _conferir_cobertura(origem: Store, declarado: Any) -> list[Linha]:
    esperado = _cobertura(origem)
    if declarado is AUSENTE:
        return [_linha("contagens", "cobertura por fonte", len(esperado), AUSENTE)]
    obtido = {c.get("fonte"): c for c in declarado}
    out = []
    for fonte in sorted(esperado.keys() | obtido.keys()):
        igual = esperado.get(fonte) == obtido.get(fonte)
        out.append(Linha("contagens", f"cobertura da fonte {fonte}", _resumo_fonte(esperado.get(fonte)),
                         _resumo_fonte(obtido.get(fonte)), OK if igual else DIVERGE,
                         "" if igual else "cobertura do meta difere da origem"))
    return out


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


def _conferir_cpf(publico: Store) -> list[Linha]:
    achados = varrer_banco(publico)
    onde = Counter((a.tipo, a.campo) for a in achados)  # só onde está, nunca o valor nem a chave
    detalhe = "; ".join(f"{tipo} campo {campo} ({n})" for (tipo, campo), n in sorted(onde.items()))
    return [_linha("cpf", "CPF íntegro de terceiro no público", 0, len(achados),
                   f"{len(achados)} ocorrência(s) em: {detalhe}" if achados else "")]


def verificar(origem: Path | str, publico: Path | str) -> Resultado:
    origem, publico = Path(origem), Path(publico)
    res = Resultado(origem=origem.name, publico=publico.name)
    pub = Store(publico, read_only=True)
    try:
        if not pub.publicado():
            res.linhas.append(Linha(
                "publico", "banco público", "gerado por `make publicar`", "sem publicacao_meta preenchida",
                DIVERGE, "não é um arquivo gerado por `make publicar` (faltam as tabelas ou a chave "
                         "`gerado_em`): nada a conferir contra a origem"))
            return res
        meta = pub.load_publicacao_meta()
        org = Store(origem, read_only=True)
        try:
            res.linhas += _conferir_hash(origem, meta)
            res.linhas += _conferir_findings(org, pub)
            res.linhas += _conferir_inferencia(org, pub)
            res.linhas += _conferir_contagens(org, pub, meta)
        finally:
            org.con.close()
        res.linhas += _conferir_cpf(pub)
        return res
    finally:
        pub.con.close()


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
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.verifica_publico",
                                 description="Confere o banco público enxuto contra a origem pseudonimizada.")
    ap.add_argument("--origem", type=Path, required=True, help="banco pseudonimizado de onde o público saiu")
    ap.add_argument("--publico", type=Path, required=True, help="banco público enxuto gerado por `publicar`")
    args = ap.parse_args(argv)
    for rotulo, caminho in (("origem", args.origem), ("público", args.publico)):
        if not caminho.is_file():
            ap.error(f"banco de {rotulo} não encontrado: {caminho}")
    res = verificar(args.origem, args.publico)
    print(renderizar_tabela(res))
    return 1 if res.divergencias else 0


if __name__ == "__main__":
    sys.exit(main())
