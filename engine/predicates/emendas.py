"""R07 — Concentração eleitoral de emendas (Radar do Voto).

Compara a fatia de votos do deputado (votos / votos válidos) nos municípios que receberam
emendas dele com a fatia nos demais municípios da UF em que ele teve votação registrada.
Municípios sem linha em `votos_municipio` ficam fora das duas médias (não se inventa voto zero).

Informação extra, sem efeito no limiar nem no CF (ADR-012): quando há `populacao_municipio` (IBGE) das
cidades que receberam emendas, o achado traz também o valor das emendas por habitante, com a conta
exposta (numerador, período, cidades). Cidade sem população fica fora da conta (falta de dado não é
zero); sem nenhuma, a métrica não aparece.
"""
from __future__ import annotations

import re
from collections import defaultdict

from contracts import Evidence, Fact
from engine.factbase import FactBase
from engine.predicates.registry import Candidate, predicate


@predicate("concentracao_emendas")
def concentracao_emendas(fb: FactBase, params: dict) -> list[Candidate]:
    ano_pix = params.get("ano_pix_rastreavel", 2027)
    sq_dep = {c.chave: c.atributos["deputado_id"] for c in fb.of("candidatura")
              if c.atributos.get("deputado_id")}
    sq_cf = {c.chave: float(c.atributos.get("deputado_cf", 1.0)) for c in fb.of("candidatura")}
    emendas: dict[str, list] = defaultdict(list)
    for e in fb.of("emenda"):
        if e.atributos.get("deputado_id") and float(e.atributos.get("valor_empenhado") or 0) > 0:
            emendas[e.atributos["deputado_id"]].append(e)
    votos: dict[str, list] = defaultdict(list)
    for v in fb.of("votos_municipio"):
        dep = sq_dep.get(v.atributos.get("sq_candidato"))
        if dep:
            votos[dep].append(v)
    pop = _populacao_por_ibge(fb)
    out = []
    for dep, linhas in emendas.items():
        ems = list({e.chave: e for e in linhas}.values())  # uma emenda = uma chave
        rows = votos.get(dep)
        if not rows:
            continue
        ultimo = max(int(v.atributos.get("ano", 0)) for v in rows)  # só a eleição mais recente
        rows = [v for v in rows if int(v.atributos.get("ano", 0)) == ultimo]
        destino_ibge = {str(e.atributos["municipio_ibge"]) for e in linhas
                        if e.atributos.get("municipio_ibge")}
        dest = [v for v in rows if str(v.atributos["municipio_ibge"]) in destino_ibge]
        resto = [v for v in rows if str(v.atributos["municipio_ibge"]) not in destino_ibge]
        pct_dest, pct_resto = _fatia(dest), _fatia(resto)
        if not dest or not resto or pct_dest is None or not pct_resto:
            continue  # sem comparação possível (ou 0% no resto: não dividimos por zero)
        pix = [e for e in ems if e.atributos.get("tipo") == "pix"
               and int(e.atributos.get("ano") or 0) < ano_pix]
        per_capita, evid_pop = _emendas_por_habitante(ems, pop)
        premissas = [float(e.atributos.get("deputado_cf", 1.0)) for e in linhas]
        premissas += [sq_cf.get(v.atributos.get("sq_candidato"), 1.0) for v in rows]
        out.append(Candidate(dep, {
            "pct_destino": round(pct_dest, 2), "pct_resto": round(pct_resto, 2),
            "razao": round(pct_dest / pct_resto, 3), "n_municipios_destino": len(dest),
            "n_municipios_resto": len(resto), "n_emendas": len(ems),
            "valor_emendas": round(sum(float(e.atributos["valor_empenhado"]) for e in ems), 2),
            "n_emendas_pix_pre_2027": len(pix), "ano_eleicao": ultimo, **per_capita,
        }, [Evidence(tipo="emenda", id_oficial=e.id_oficial, url=e.url) for e in ems[:10]]
            + [Evidence(tipo="votos_municipio", id_oficial=v.id_oficial, url=v.url)
               for v in dest[:5]] + evid_pop, premissas_cf=[min(premissas)]))
    return out


def _fatia(rows: list) -> float | None:
    validos = sum(float(v.atributos.get("votos_validos_municipio") or 0) for v in rows)
    if validos <= 0:
        return None
    return 100 * sum(float(v.atributos.get("votos") or 0) for v in rows) / validos


def _populacao_por_ibge(fb: FactBase) -> dict[str, Fact]:
    """Código IBGE de 7 dígitos -> `populacao_municipio` mais recente (população não positiva,
    ou sem código válido, é ignorada)."""
    por: dict[str, Fact] = {}
    for f in fb.of("populacao_municipio"):
        cod = str(f.atributos.get("municipio_ibge") or "")
        try:
            valida = re.fullmatch(r"\d{7}", cod) and int(f.atributos.get("populacao")) > 0
            ano = int(f.atributos.get("ano"))
        except (TypeError, ValueError):
            continue
        if valida and (cod not in por or ano > int(por[cod].atributos["ano"])):
            por[cod] = f
    return por


def _emendas_por_habitante(ems: list, pop: dict[str, Fact]) -> tuple[dict, list[Evidence]]:
    """R$ de emenda por habitante nas cidades que receberam emenda E têm população (casamento
    exato pelo código IBGE de 7 dígitos, o único que a CGU grava). É a SOMA de todos os anos das
    emendas dessas cidades dividida pela população de UM ano: não é valor anual. Os valores
    expõem a conta inteira (numerador, período e cidades) para ela não ser lida junto de
    `valor_emendas`, que também soma emendas sem cidade ou sem população. Vazio se nenhuma
    cidade tem população. `ano_populacao` é o do dado mais antigo usado."""
    valor, usadas, anos = 0.0, {}, []
    for e in ems:
        cod = str(e.atributos.get("municipio_ibge") or "")
        if cod not in pop:
            continue
        valor += float(e.atributos.get("valor_empenhado") or 0)
        usadas[cod] = pop[cod]
        if int(e.atributos.get("ano") or 0) > 0:
            anos.append(int(e.atributos["ano"]))
    if not usadas:
        return {}, []
    habitantes = sum(int(f.atributos["populacao"]) for f in usadas.values())
    valores = {"emendas_por_habitante": round(valor / habitantes, 6),  # a tela arredonda
               "valor_emendas_com_populacao": round(valor, 2),
               "populacao_destino": habitantes, "n_municipios_populacao": len(usadas),
               "ano_populacao": min(int(f.atributos["ano"]) for f in usadas.values())}
    if anos:
        valores |= {"ano_emenda_min": min(anos), "ano_emenda_max": max(anos)}
    evidencias = [Evidence(tipo="populacao_municipio", id_oficial=f.id_oficial, url=f.url)
                  for _, f in sorted(usadas.items())[:5]]
    return valores, evidencias
