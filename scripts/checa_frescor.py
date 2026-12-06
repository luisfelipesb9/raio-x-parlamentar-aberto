"""Frescor da base publicada: lê `GET /cobertura` da API e avisa se alguma fonte está velha.

A API devolve, por fonte, `coletado_em_max`: o instante em que o pipeline gravou o fato mais recente
daquela fonte. Este script compara essa data com o relógio e reprova a fonte que passou do limite
(padrão: 7 dias, o critério da issue #16). Por padrão TODA fonte precisa estar dentro do limite: olhar
só a fonte mais fresca esconderia, por exemplo, uma CEAP parada atrás de uma Câmara recente. Uma
fonte pode ter limite próprio (`--limite FONTE=DIAS`).

O que `coletado_em` mede: quando a base foi montada a partir dos arquivos da fonte, não a data de
referência do dado (a Receita publica uma foto mensal, a eleição é de 2022). É isso que "dados
publicados com no máximo N dias" pode afirmar sem inventar.

Só lê um endpoint público, sem segredo. Só biblioteca padrão.

Códigos de saída: 0 tudo dentro do limite; 1 alguma fonte vencida (ou sem data); 2 erro de uso
(argumento inválido, inclusive `--url` que não seja https, `nan` ou número <= 0); 3 resposta
inválida (JSON fora do formato, data ilegível ou NO FUTURO) ou API fora do ar. Com `--so-avisar`
os códigos 1 e 3 viram 0 (o workflow usa enquanto a atualização automática não está ligada) e o
problema fica só no aviso e no resumo; erro de uso continua saindo 2 (é configuração errada).

Uso:
    uv run python -m scripts.checa_frescor --url https://raio-x-parlamentar-api.vercel.app
    uv run python -m scripts.checa_frescor --url URL --max-dias 8 --limite receita_dados_abertos_cnpj=40
"""
from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

URL_PADRAO = "https://raio-x-parlamentar-api.vercel.app"
MAX_DIAS_PADRAO = 7.0
TIMEOUT_PADRAO = 30.0
USER_AGENT = "raio-x-checa-frescor/1.0"

OK, VENCIDO, USO, INVALIDO = 0, 1, 2, 3
# Folga para relógios levemente diferentes; além disso, data no futuro é resposta inválida (não "fresca").
TOLERANCIA_FUTURO = timedelta(minutes=10)


class ErroCobertura(Exception):
    """A resposta não dá para avaliar: API fora do ar, HTTP de erro ou JSON fora do formato."""


@dataclass(frozen=True)
class FonteAvaliada:
    fonte: str
    coletado_em_max: datetime | None
    idade_dias: float | None
    limite_dias: float

    @property
    def vencida(self) -> bool:
        return self.idade_dias is None or self.idade_dias > self.limite_dias


@dataclass
class Resultado:
    agora: datetime
    fontes: list[FonteAvaliada] = field(default_factory=list)

    @property
    def vencidas(self) -> list[FonteAvaliada]:
        return [f for f in self.fontes if f.vencida]

    @property
    def codigo(self) -> int:
        return VENCIDO if self.vencidas else OK


def _instante(valor: Any, fonte: str) -> datetime | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErroCobertura(f"coletado_em_max de {fonte!r} não é texto")
    try:
        d = datetime.fromisoformat(valor)  # Python >= 3.11 aceita o "Z" da API
    except ValueError as e:
        raise ErroCobertura(f"coletado_em_max de {fonte!r} não é uma data ISO") from e
    return d if d.tzinfo else d.replace(tzinfo=UTC)  # a API grava em UTC


def avaliar(cobertura: Any, agora: datetime, max_dias: float = MAX_DIAS_PADRAO,
            limites: dict[str, float] | None = None) -> Resultado:
    """Idade de cada fonte de `/cobertura` contra o limite. Fonte sem data conta como vencida
    (nada de presumir frescor); lista de fontes vazia ou ausente é resposta inválida."""
    if not isinstance(cobertura, dict) or not isinstance(cobertura.get("fontes"), list):
        raise ErroCobertura("resposta sem a lista 'fontes'")
    if not cobertura["fontes"]:
        raise ErroCobertura("a API não declarou nenhuma fonte")
    limites = limites or {}
    res = Resultado(agora=agora)
    for f in cobertura["fontes"]:
        if not isinstance(f, dict) or not isinstance(f.get("fonte"), str):
            raise ErroCobertura("item de 'fontes' sem o nome da fonte")
        nome = f["fonte"]
        quando = _instante(f.get("coletado_em_max"), nome)
        if quando is not None and quando > agora + TOLERANCIA_FUTURO:
            raise ErroCobertura(f"coletado_em_max de {nome!r} está no futuro ({quando.isoformat()})")
        idade = None if quando is None else max(0.0, (agora - quando).total_seconds() / 86400)
        res.fontes.append(FonteAvaliada(nome, quando, idade, limites.get(nome, max_dias)))
    return res


def buscar(url_base: str, timeout: float = TIMEOUT_PADRAO,
           abrir: Callable[..., Any] = urllib.request.urlopen) -> Any:
    """GET <url_base>/cobertura. Qualquer falha de rede, HTTP de erro ou JSON ilegível vira
    `ErroCobertura` com uma mensagem curta (sem corpo da resposta)."""
    url = url_base.rstrip("/") + "/cobertura"
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with abrir(req, timeout=timeout) as r:
            status = getattr(r, "status", 200)
            if status != 200:
                raise ErroCobertura(f"HTTP {status} em {url}")
            corpo = r.read()
    except urllib.error.HTTPError as e:
        raise ErroCobertura(f"HTTP {e.code} em {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
        # HTTPException: IncompleteRead, BadStatusLine, RemoteDisconnected... (resposta cortada ou torta)
        motivo = getattr(e, "reason", None) or type(e).__name__
        raise ErroCobertura(f"API fora do ar ou inacessível ({url}): {motivo}") from e
    except ValueError as e:  # URL que o urllib não consegue montar
        raise ErroCobertura(f"endereço inválido: {url}") from e
    try:
        return json.loads(corpo)
    except (ValueError, UnicodeDecodeError) as e:
        raise ErroCobertura(f"resposta de {url} não é JSON") from e


def _fmt_dias(d: float | None) -> str:
    return "sem data" if d is None else f"{d:.1f}".replace(".", ",")


def _fmt_data(d: datetime | None) -> str:
    return "sem data" if d is None else d.astimezone(UTC).strftime("%d/%m/%Y %H:%M UTC")


def relatorio_md(res: Resultado | None, url: str, erro: str | None = None) -> str:
    """Resumo em Markdown para o `$GITHUB_STEP_SUMMARY` (só nomes de fonte e datas)."""
    linhas = ["## Frescor da base publicada", "", f"API: `{url}`", ""]
    if erro is not None:
        return "\n".join(linhas + [f"**Não foi possível avaliar:** {erro}", ""])
    assert res is not None
    vencidas = res.vencidas
    linhas.append("**Tudo dentro do limite.**" if not vencidas
                  else f"**{len(vencidas)} fonte(s) fora do limite.**")
    linhas += ["", "| Fonte | Última coleta | Idade (dias) | Limite (dias) | Situação |",
               "|---|---|---|---|---|"]
    for f in res.fontes:
        situacao = "vencida" if f.vencida else "ok"
        linhas.append(f"| {f.fonte} | {_fmt_data(f.coletado_em_max)} | {_fmt_dias(f.idade_dias)} | "
                      f"{_fmt_dias(f.limite_dias)} | {situacao} |")
    return "\n".join(linhas + [""])


def _numero_positivo(texto: str) -> float | None:
    try:
        v = float(texto)
    except ValueError:
        return None
    return v if math.isfinite(v) and v > 0 else None  # recusa nan, inf e <= 0


def _limite(texto: str) -> tuple[str, float]:
    fonte, sep, dias = texto.partition("=")
    valor = _numero_positivo(dias)
    if not sep or not fonte.strip() or valor is None:
        raise argparse.ArgumentTypeError(f"use FONTE=DIAS com DIAS finito e > 0, recebi {texto!r}")
    return fonte.strip(), valor


def _positivo(texto: str) -> float:
    v = _numero_positivo(texto)
    if v is None:
        raise argparse.ArgumentTypeError(f"número finito e maior que zero esperado, recebi {texto!r}")
    return v


def _url_https(texto: str) -> str:
    try:
        u = urllib.parse.urlsplit(texto.strip())
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"URL inválida: {texto!r}") from e
    if u.scheme != "https" or not u.hostname or u.query or u.fragment:
        raise argparse.ArgumentTypeError(f"use uma URL https sem query, ex.: {URL_PADRAO}; recebi {texto!r}")
    return texto.strip()


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--url", type=_url_https, default=os.environ.get("RAIO_X_API_URL") or URL_PADRAO,
                    help="endereço base da API (padrão: $RAIO_X_API_URL ou %(default)s)")
    ap.add_argument("--max-dias", type=_positivo, default=MAX_DIAS_PADRAO,
                    help="idade máxima de cada fonte, em dias (padrão: %(default)s)")
    ap.add_argument("--limite", type=_limite, action="append", default=[], metavar="FONTE=DIAS",
                    help="limite próprio de uma fonte (repetível)")
    ap.add_argument("--timeout", type=_positivo, default=TIMEOUT_PADRAO, help="segundos (padrão: %(default)s)")
    ap.add_argument("--so-avisar", action="store_true",
                    help="sai 0 mesmo com fonte vencida ou API fora do ar (o problema fica no aviso); "
                         "erro de uso continua saindo 2")
    ap.add_argument("--anotar-github", action="store_true",
                    help="emite ::warning::/::error:: e escreve o resumo em $GITHUB_STEP_SUMMARY")
    return ap


def main(argv: list[str] | None = None, abrir: Callable[..., Any] = urllib.request.urlopen,
         agora: datetime | None = None) -> int:
    a = _parser().parse_args(argv)
    agora = agora or datetime.now(UTC)
    nivel = "warning" if a.so_avisar else "error"
    res: Resultado | None = None
    erro: str | None = None
    try:
        res = avaliar(buscar(a.url, a.timeout, abrir), agora, a.max_dias, dict(a.limite))
        codigo = res.codigo
    except ErroCobertura as e:
        erro, codigo = str(e), INVALIDO

    if erro is not None:
        print(f"FALHA: {erro}")
        if a.anotar_github:
            print(f"::{nivel}::Frescor não avaliado: {erro}")
    else:
        assert res is not None
        for f in res.fontes:
            print(f"{'VENCIDA' if f.vencida else 'OK':7} {f.fonte}: última coleta {_fmt_data(f.coletado_em_max)}, "
                  f"{_fmt_dias(f.idade_dias)} dias (limite {_fmt_dias(f.limite_dias)})")
        if a.anotar_github and res.vencidas:
            nomes = ", ".join(f.fonte for f in res.vencidas)
            print(f"::{nivel}::Base publicada fora do limite de frescor: {nomes}")
    if a.anotar_github and (resumo := os.environ.get("GITHUB_STEP_SUMMARY")):
        with open(resumo, "a", encoding="utf-8") as fh:
            fh.write(relatorio_md(res, a.url, erro))
    return OK if a.so_avisar else codigo


if __name__ == "__main__":
    sys.exit(main())
