"""Análise de sensibilidade dos limiares e dos fatores de certeza (issue #18).

NÃO muda regra nenhuma: só conta quantos deputados teriam achado se um limiar ou um CF base fosse
outro. Sensibilidade não é calibração: o resultado não diz qual valor é o correto. A saída é só
agregada (contagens e quartis), sem nome nem id de deputado.

Uso:
  uv run python -m scripts.sensibilidade coletar  --cache PASTA [--api URL] [--pausa 0.35]
  uv run python -m scripts.sensibilidade nacional --cache PASTA
  uv run python -m scripts.sensibilidade amostra  --db data/sample/raio_x_sample.duckdb

`coletar` lê a API pública em série, com pausa, e guarda cada resposta em PASTA (não repete o que já
está lá). `nacional` só lê PASTA. `amostra` abre o banco local em modo somente leitura e reexecuta os
predicados com parâmetros frouxos, para ver quem ficou ABAIXO do limiar (a API só mostra a métrica de
quem já tem achado, exceto na R01, que expõe a taxa pelo diagnóstico de `/perguntar`).
Guarde PASTA fora do repositório. Resultados e leitura: docs/relatorio/sensibilidade-limiares.md.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from statistics import quantiles

from contracts import Nivel
from engine import certainty
from engine.rules import Rule, load_rules

API_PADRAO = "https://raio-x-parlamentar-api.vercel.app"
NIVEIS = [n.value for n in (Nivel.ALTA, Nivel.MEDIA, Nivel.INDICIO, Nivel.INCONCLUSIVO)]
# objetivo `risco_integridade`: regras de folha que o provam (R09 = 0,8 x a combinação delas)
REGRAS_RISCO = ("R03", "R04", "R06", "R06b")

GRADE_TAXA = (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)
GRADE_MIN_VOTOS = (1, 5, 10, 20, 30, 50, 100)
GRADE_PENALIDADE_VOTOS = (10, 20, 30, 50, 100)
GRADE_Z_APERTAR = (3.5, 4, 4.5, 5, 6, 8, 10, 20)
GRADE_Z_AMOSTRA = (2, 2.5, 3, 3.5, 4, 4.5, 5, 6)
GRADE_RAZAO_APERTAR = (3, 3.5, 4, 5, 7, 10)
GRADE_RAZAO_AMOSTRA = (1.5, 2, 2.5, 3, 3.5, 4, 5)
GRADE_PROPOSICOES = (1, 3, 5, 10, 20)
GRADE_DESPESAS = (1, 2, 3, 5, 10)
MARGEM_TAXA, MARGEM_Z, MARGEM_RAZAO = 0.05, 0.5, 0.5


# ------------------------------------------------------------------ contas puras
def conta_por_limiar(valores: Iterable[float], grade: Sequence[float], *,
                     estrito: bool = False) -> dict[float, int]:
    """Para cada limiar da grade, quantos valores passam (`>=`, ou `>` se `estrito`)."""
    vals = list(valores)
    return {g: sum(1 for v in vals if (v > g if estrito else v >= g)) for g in grade}


def na_fronteira(valores: Iterable[float], limiar: float, margem: float) -> tuple[int, int]:
    """(quantos em [limiar - margem, limiar), quantos em [limiar, limiar + margem])."""
    vals = list(valores)
    return (sum(1 for v in vals if limiar - margem <= v < limiar),
            sum(1 for v in vals if limiar <= v < limiar + margem))


def resumo(valores: Iterable[float]) -> dict[str, float | int] | None:
    """n, mínimo, quartis e máximo; None se não há valor. Com um só valor, tudo é ele."""
    vals = sorted(valores)
    if not vals:
        return None
    q1, med, q3 = quantiles(vals, n=4, method="inclusive") if len(vals) > 1 else (vals[0],) * 3
    return {"n": len(vals), "min": vals[0], "q1": q1, "mediana": med, "q3": q3, "max": vals[-1]}


def nivel(cf: float) -> str:
    """Nível em texto pelos cortes do contrato (`contracts.Nivel.from_cf`), sobre o CF arredondado
    em 3 casas, como o motor grava."""
    return Nivel.from_cf(round(cf, 3)).value


def niveis_com_outro_cf_base(cfs_finais: Iterable[float], cf_base: float,
                             novo_cf_base: float) -> Counter[str]:
    """Como ficariam os níveis se o CF base da regra fosse `novo_cf_base`.

    Premissas e penalidades multiplicam o CF base, então o CF final escala na mesma proporção."""
    return Counter(nivel(cf * novo_cf_base / cf_base) for cf in cfs_finais)


def combinacao_risco(cfs_por_regra: dict[str, float], cf_r09: float) -> tuple[float, float]:
    """(CF de `risco_integridade` por MYCIN, CF da R09) a partir dos CFs das regras de folha."""
    cfs = [cf for r, cf in cfs_por_regra.items() if r in REGRAS_RISCO and cf > 0]
    comb = certainty.combine_all(cfs)
    return comb, certainty.propagate(cf_r09, [comb]) if cfs else 0.0


# ------------------------------------------------------------------ coleta (rede)
def coletar(cache: Path, api: str, pausa: float) -> None:
    cache.mkdir(parents=True, exist_ok=True)

    def get(nome: str, caminho: str):
        arq = cache / f"{nome}.json"
        if arq.exists():
            return json.loads(arq.read_text(encoding="utf-8"))
        nonlocal pausa
        for tentativa in range(4):
            time.sleep(pausa)
            try:
                req = urllib.request.Request(api + caminho,
                                             headers={"User-Agent": "analise-sensibilidade/1.0"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    dado = json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code != 429 and e.code < 500:
                    raise
                pausa = min(pausa * 2, 5)  # a API limitou: reduz o ritmo
                time.sleep(10 * (tentativa + 1))
                continue
            arq.write_text(json.dumps(dado, ensure_ascii=False), encoding="utf-8")
            return dado
        sys.exit(f"desisti depois de 4 tentativas: {caminho}")

    get("cobertura", "/cobertura")
    ids: list[str] = []
    pagina = 1
    while True:
        d = get(f"deputados_p{pagina}", f"/deputados?page={pagina}&page_size=100")
        ids += [x["id"] for x in d["items"]]
        if len(ids) >= d["total"] or not d["items"]:
            break
        pagina += 1
    for dep in ids:
        achados = get(f"findings_{dep}", f"/deputados/{dep}/findings")
        get(f"metricas_{dep}", f"/deputados/{dep}/metricas")
        if not any(f["regra"] == "R01" for f in achados):  # taxa de quem ficou sem achado da R01
            get(f"perg_gov_{dep}", f"/perguntar?deputado={dep}&objetivo=alinhado_governo")
    print(f"{len(ids)} deputados em {cache}")


# ------------------------------------------------------------------ leitura do cache
def ler_cache(cache: Path) -> dict:
    """Junta o cache em estruturas sem nome: achados por regra e a tabela (taxa, votos) da R01."""
    ids: list[str] = []
    for arq in sorted(cache.glob("deputados_p*.json")):
        ids += [x["id"] for x in json.loads(arq.read_text(encoding="utf-8"))["items"]]
    por_regra: dict[str, list[dict]] = defaultdict(list)
    por_dep: dict[str, dict[str, float]] = {}
    r01: list[tuple[float | None, int]] = []  # (taxa ou None se sem voto válido, votos válidos)
    sem_resposta = 0
    for dep in ids:
        arq = cache / f"findings_{dep}.json"
        if not arq.exists():
            sem_resposta += 1
            continue
        achados = json.loads(arq.read_text(encoding="utf-8"))
        por_dep[dep] = {f["regra"]: f["cf"] for f in achados}
        for f in achados:
            por_regra[f["regra"]].append({"cf": f["cf"], "nivel": f["nivel"], **f["valores"]})
        f01 = next((f for f in achados if f["regra"] == "R01"), None)
        if f01:
            r01.append((f01["valores"]["taxa_governismo"], f01["valores"]["n_votacoes"]))
            continue
        perg = cache / f"perg_gov_{dep}.json"
        diag = None
        if perg.exists():
            trilha = json.loads(perg.read_text(encoding="utf-8"))["trilha"]
            diag = next((p["diagnostico"] for p in trilha if p.get("diagnostico")), None)
        if diag is None:
            sem_resposta += 1
            continue
        r01.append((diag["detalhes"].get("taxa"), diag["detalhes"]["n_votos_validos"]))
    cobertura = json.loads((cache / "cobertura.json").read_text(encoding="utf-8")) \
        if (cache / "cobertura.json").exists() else {}
    return {"n_deputados": len(ids), "por_regra": por_regra, "por_dep": por_dep, "r01": r01,
            "sem_resposta": sem_resposta, "cobertura": cobertura}


# ------------------------------------------------------------------ saída em Markdown
def _n(v: float | None) -> str:
    if v is None:
        return "–"
    if isinstance(v, int):
        return str(v)
    return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _tabela(cab: Sequence[str], linhas: Iterable[Sequence]) -> str:
    out = ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
    out += ["| " + " | ".join(c if isinstance(c, str) else _n(c) for c in ln) + " |" for ln in linhas]
    return "\n".join(out)


def _grade(contagens: dict[float, int], atual: float, rotulo: str) -> str:
    return _tabela([rotulo, "deputados com achado"],
                   [(f"**{_n(g)} (atual)**" if g == atual else _n(g),
                     f"**{n}**" if g == atual else n) for g, n in contagens.items()])


def _resumo(rotulo: str, valores: Iterable[float]) -> str:
    r = resumo(valores)
    if r is None:
        return f"{rotulo}: sem valores."
    return _tabela(["métrica", "n", "mínimo", "1º quartil", "mediana", "3º quartil", "máximo"],
                   [(rotulo, r["n"], r["min"], r["q1"], r["mediana"], r["q3"], r["max"])])


def _cf_base(regra: Rule, cfs: list[float], grade: Sequence[float]) -> str:
    linhas = []
    for g in grade:
        c = niveis_com_outro_cf_base(cfs, regra.cf, g)
        linhas.append((f"**{_n(g)} (atual)**" if g == regra.cf else _n(g), *(c[n] for n in NIVEIS)))
    return _tabela(["CF base", *NIVEIS], linhas)


def _secao_r01(pares: list[tuple[float | None, int]], regra: Rule) -> list[str]:
    limiar, minimo = regra.parametros["limiar"], regra.parametros["minimo_votacoes"]
    com_taxa = [(t, n) for t, n in pares if t is not None]
    elegiveis = [t for t, n in com_taxa if n >= minimo]
    abaixo, acima = na_fronteira(elegiveis, limiar, MARGEM_TAXA)
    disparam = [(t, n) for t, n in com_taxa if n >= minimo and t >= limiar]
    contexto = (f"Deputados com taxa conhecida: {len(com_taxa)}; sem nenhum voto válido: "
                f"{len(pares) - len(com_taxa)}; com menos de {minimo} votos válidos: "
                f"{sum(1 for _, n in pares if n < minimo)}.")
    por_minimo = {m: sum(1 for t, n in com_taxa if n >= m and t >= limiar) for m in GRADE_MIN_VOTOS}
    out = ["## R01", contexto,
           _grade(conta_por_limiar(elegiveis, GRADE_TAXA), limiar, "limiar da taxa"),
           f"Fronteira (margem {_n(MARGEM_TAXA)}): {abaixo} logo abaixo, {acima} logo acima.",
           _resumo(f"taxa (com ≥ {minimo} votos)", elegiveis),
           _resumo("votos válidos", [n for _, n in pares]),
           _tabela(["mínimo de votos", "deputados com achado (taxa ≥ limiar atual)"],
                   [(f"**{m} (atual)**", f"**{q}**") if m == minimo else (m, q)
                    for m, q in por_minimo.items()]),
           _tabela(["penalidade se votos <", "achados penalizados", "achados sem penalidade"],
                   [(f"**{p} (atual)**" if p == 30 else p, sum(1 for _, n in disparam if n < p),
                     sum(1 for _, n in disparam if n >= p)) for p in GRADE_PENALIDADE_VOTOS])]
    return out


def relatorio_nacional(cache: Path) -> str:
    d = ler_cache(cache)
    regras = {r.id: r for r in load_rules()}
    pr = d["por_regra"]
    out = [f"# Base nacional: {d['n_deputados']} deputados (sem resposta: {d['sem_resposta']})",
           f"Janela de votos: {json.dumps(d['cobertura'].get('janela_votos'), ensure_ascii=False)}",
           _tabela(["regra", "achados", *NIVEIS],
                   [(r, len(fs), *(sum(1 for f in fs if f["nivel"] == n) for n in NIVEIS))
                    for r, fs in sorted(pr.items())])]
    out += _secao_r01(d["r01"], regras["R01"])
    z = [f["z_max"] for f in pr["R04"]]
    lim_z = regras["R04"].parametros["z_limiar"]
    out += ["## R04 (só quem já tem achado: dá para apertar, não para afrouxar)",
            _grade(conta_por_limiar(z, GRADE_Z_APERTAR, estrito=True), lim_z, "z maior que"),
            f"Fronteira (margem {_n(MARGEM_Z)}): {na_fronteira(z, lim_z, MARGEM_Z)[1]} logo acima.",
            _resumo("z_max", z), _resumo("vezes a mediana", [f["vezes_mediana"] for f in pr["R04"]]),
            "Achados por número de categorias acima do limiar: " + ", ".join(
                f"{k} categoria(s): {n}" for k, n in sorted(Counter(
                    len(f.get("categorias") or []) for f in pr["R04"]).items())),
            _tabela(["penalidade se z <", "achados penalizados", "sem penalidade"],
                    [(f"**{p} (atual)**" if p == 5 else p, sum(1 for v in z if v < p),
                      sum(1 for v in z if v >= p)) for p in (4, 5, 6, 8)])]
    props = [f["autorias"] + f["coautorias"] + f["relatorias"] for f in pr["R05"]]
    out += ["## R05 (sem limiar de disparo: `pontos >= 0`)", _resumo("pontos", [f["pontos"] for f in pr["R05"]]),
            _resumo("proposições (autoria + coautoria + relatoria)", props),
            _tabela(["penalidade se proposições <", "achados penalizados", "sem penalidade"],
                    [(f"**{p} (atual)**" if p == 5 else p, sum(1 for v in props if v < p),
                      sum(1 for v in props if v >= p)) for p in GRADE_PROPOSICOES])]
    rz = [f["razao"] for f in pr["R07"]]
    lim_r = regras["R07"].parametros["razao_minima"]
    out += ["## R07 (só quem já tem achado: dá para apertar, não para afrouxar)",
            _grade(conta_por_limiar(rz, GRADE_RAZAO_APERTAR), lim_r, "razão mínima"),
            f"Fronteira (margem {_n(MARGEM_RAZAO)}): {na_fronteira(rz, lim_r, MARGEM_RAZAO)[1]} logo acima.",
            _resumo("razão", rz),
            "CF final dos achados: " + ", ".join(
                f"{_n(cf)} ({n})" for cf, n in sorted(Counter(f["cf"] for f in pr["R07"]).items())),
            (f"Com emenda Pix anterior a 2027: {sum(1 for f in pr['R07'] if f['n_emendas_pix_pre_2027'] > 0)}; "
             f"com menos de 3 municípios de destino: {sum(1 for f in pr['R07'] if f['n_municipios_destino'] < 3)}.")]
    nd = [f["n_despesas"] for f in pr["R03"]]
    out += ["## R03", _grade(conta_por_limiar(nd, GRADE_DESPESAS), 1, "mínimo de despesas"),
            _resumo("despesas", nd), _resumo("valor total (R$)", [f["valor_total"] for f in pr["R03"]]),
            "## R06 e R06b", f"R06: {len(pr['R06'])} achados; R06b: {len(pr['R06b'])} achados; CF da R06b: "
            + (", ".join(f"{_n(cf)} ({n})" for cf, n in sorted(Counter(f["cf"] for f in pr["R06b"]).items()))
               or "–")]
    out.append("## Nível em texto se o CF base fosse outro")
    for rid, grade in (("R01", (0.7, 0.8, 0.9, 0.95, 1.0)), ("R03", (0.6, 0.7, 0.8, 0.9, 1.0)),
                       ("R04", (0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.9)),
                       ("R05", (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)), ("R06b", (0.5, 0.7, 0.85, 1.0)),
                       ("R07", (0.4, 0.5, 0.6, 0.65, 0.7, 0.8, 1.0))):
        out += [f"### {rid} ({len(pr[rid])} achados)", _cf_base(regras[rid], [f["cf"] for f in pr[rid]], grade)]
    out += ["## Combinação MYCIN em `risco_integridade` (R03, R04, R06, R06b) e R09"]
    n_regras: Counter[int] = Counter()
    muda: Counter[tuple[str, str]] = Counter()
    r09: Counter[str] = Counter()
    for cfs in d["por_dep"].values():
        risco = {r: cf for r, cf in cfs.items() if r in REGRAS_RISCO}
        n_regras[len(risco)] += 1
        if not risco:
            continue
        comb, cf9 = combinacao_risco(risco, regras["R09"].cf)
        r09[nivel(cf9)] += 1
        if len(risco) > 1:
            muda[(nivel(max(risco.values())), nivel(comb))] += 1
    out += [_tabela(["regras de risco que dispararam", "deputados"], sorted(n_regras.items())),
            _tabela(["nível da regra mais forte", "nível combinado", "deputados (2+ regras)"],
                    [(a, b, n) for (a, b), n in sorted(muda.items())]),
            _tabela(["nível da R09 (0,8 × combinado)", "deputados"], [(n, r09[n]) for n in NIVEIS])]
    return "\n\n".join(out)


# ------------------------------------------------------------------ amostra local (banco)
def relatorio_amostra(db: Path) -> str:
    from engine.factbase import TIPOS_FORA_DO_MOTOR, FactBase  # só este modo precisa do banco
    from engine.predicates import GUARDRAILS, PREDICATES
    from repo.store import Store

    rules = load_rules()
    regras = {r.id: r for r in rules}
    fb = FactBase(Store(db, read_only=True).load_facts(excluir_tipos=TIPOS_FORA_DO_MOTOR))
    n_dep = len(fb.of("deputado"))
    for r in (r for r in rules if r.tipo == "guardrail"):
        GUARDRAILS[r.predicado](fb, r.parametros)
    p01, p04, p07 = regras["R01"].parametros, regras["R04"].parametros, regras["R07"].parametros
    gov = PREDICATES["taxa_governismo"](fb, {**p01, "minimo_votacoes": 1})
    pares: list[tuple[float | None, int]] = [(c.valores["taxa_governismo"], c.valores["n_votacoes"])
                                             for c in gov]
    pares += [(None, 0)] * (n_dep - len(pares))  # deputado sem nenhum voto válido na base
    z = [c.valores["z_max"] for c in PREDICATES["outlier_ceap"](fb, {**p04, "z_limiar": float("-inf")})]
    rz = [c.valores["razao"] for c in PREDICATES["concentracao_emendas"](fb, p07)]
    az, bz = na_fronteira(z, p04["z_limiar"], MARGEM_Z)
    ar, br = na_fronteira(rz, p07["razao_minima"], MARGEM_RAZAO)
    out = [f"# Amostra local: {n_dep} deputados", *_secao_r01(pares, regras["R01"]),
           f"## R04 (z_max de todos os {len(z)} deputados com despesa em categoria comparável)",
           _grade(conta_por_limiar(z, GRADE_Z_AMOSTRA, estrito=True), p04["z_limiar"], "z maior que"),
           f"Fronteira (margem {_n(MARGEM_Z)}): {az} logo abaixo, {bz} logo acima.", _resumo("z_max", z),
           f"## R07 (razão de todos os {len(rz)} deputados com comparação possível)",
           _grade(conta_por_limiar(rz, GRADE_RAZAO_AMOSTRA), p07["razao_minima"], "razão mínima"),
           f"Fronteira (margem {_n(MARGEM_RAZAO)}): {ar} logo abaixo, {br} logo acima.", _resumo("razão", rz)]
    return "\n\n".join(out)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m scripts.sensibilidade",
                                 description=(__doc__ or "").split("\n")[0])
    sub = ap.add_subparsers(dest="modo", required=True)
    c = sub.add_parser("coletar", help="lê a API pública em série e guarda as respostas")
    c.add_argument("--cache", type=Path, required=True)
    c.add_argument("--api", default=API_PADRAO)
    c.add_argument("--pausa", type=float, default=0.35, help="segundos entre requisições (>= 0,3)")
    n = sub.add_parser("nacional", help="tabelas agregadas a partir do cache")
    n.add_argument("--cache", type=Path, required=True)
    a = sub.add_parser("amostra", help="tabelas agregadas a partir de um banco local (somente leitura)")
    a.add_argument("--db", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.modo == "coletar":
        coletar(args.cache, args.api, max(args.pausa, 0.3))
    elif args.modo == "nacional":
        print(relatorio_nacional(args.cache))
    else:
        print(relatorio_amostra(args.db))


if __name__ == "__main__":
    main()
