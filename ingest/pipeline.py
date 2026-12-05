"""fetch → normalize → resolve → upsert, multi-fonte e idempotente.

Uso:
  python -m ingest.pipeline --fontes camara,ceap,cgu,tse,opensanctions,rfb --uf MG --ano 2024 \\
      --amostra 20 --limite-rfb 50 --db data/sample/raio_x_sample.duckdb

Escopo: `--uf` e/ou `--amostra N` restringem a base a um conjunto de deputados (os N primeiros
da UF, por id). Só entra o que é atribuível a eles; o resto é descartado antes de gravar.
A resolução de entidades usa TODOS os deputados da Câmara (para enxergar homônimos fora do
escopo), mas nunca grava link para deputado fora do escopo.
Cada passo apaga o que vai reafirmar (INSERT OR REPLACE não remove chave que sumiu) e regrava.

Modo nacional (sem --uf nem --amostra): o TSE é processado uma UF por vez (baixa, normaliza, grava e
solta antes da próxima; bruto por UF em data/raw/tse/) e `--reusar-raw` pula a UF já baixada. O
CEAP aceita vários anos (`--anos-ceap 2023,2024`), um zip por ano lido uma única vez.
Ver docs/ampliacao/ingest-nacional.md. `--bens-tse` (opcional) junta ao passo `tse` os bens declarados dos
candidatos ligados a deputado (ADR-013).
"""
from __future__ import annotations

import argparse
import inspect
import json
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from contracts import Fact
from contracts.cnpj import normalizar_cnpj
from ingest.pseudonimizar import pseudonimizar_fatos, salt_do_ambiente
from ingest.resolve import (
    Resolucao,
    resolver_candidaturas,
    resolver_cnpj,
    resolver_emendas,
    resolver_peps,
)
from ingest.resolve.comum import cnpj_valido, deputados_unicos
from repo.store import ANO_BENS, CF_MIN_BENS, Store
from sources import REGISTRY
from sources.camara.escopo import avaliar_reuso, escopo_da_coleta
from sources.camara.lote import LEGISLATURA_PADRAO
from sources.camara.source import FONTE as FONTE_CAMARA
from sources.camara.source import FONTES_VOTOS
from sources.ibge.source import ANO_PADRAO as ANO_POPULACAO_PADRAO
from sources.rfb.receita_mensal import ProvedorReceitaMensal, diretorio_padrao
from sources.rfb.resultado import ResultadoCnpj
from sources.tse.source import FONTE_BENS

FONTES_QUE_FILTRAM = ("ceap", "cgu", "tse", "opensanctions")  # só gravam o que é de deputado conhecido
FONTES_RFB = ("brasilapi", "receita")
ORDEM = ("camara", "ceap", "cgu", "tse", "opensanctions", "rfb", "ibge")  # ordem de execução fixa


# ---------- utilidades puras (testadas) ----------

def montar_kwargs(fetch: Callable[..., Any], disponiveis: dict[str, Any]) -> dict[str, Any]:
    """Só os argumentos que a assinatura de `fetch` aceita. Parâmetro obrigatório que não está
    em `disponiveis` é erro explícito (e não um TypeError obscuro no meio da coleta)."""
    params = inspect.signature(fetch).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(disponiveis)
    faltam = [n for n, p in params.items() if p.default is inspect.Parameter.empty
              and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and n not in disponiveis]
    if faltam:
        raise ValueError(f"{getattr(fetch, '__qualname__', fetch)} exige {faltam}, que o pipeline "
                         f"não tem (disponíveis: {sorted(disponiveis)})")
    return {k: v for k, v in disponiveis.items() if k in params}


def chamar_fetch(src: Any, **disponiveis: Any) -> dict:
    return src.fetch(**montar_kwargs(src.fetch, disponiveis))


def selecionar_escopo(deputados: Iterable[Fact], uf: str | None, amostra: int | None
                      ) -> set[str] | None:
    """Ids dos deputados do escopo (UF e/ou os N primeiros por id); None = sem restrição."""
    if not uf and not amostra:
        return None
    unicos = deputados_unicos(list(deputados)).values()
    ids = sorted((d.chave for d in unicos
                  if not uf or (d.atributos.get("uf") or "").upper() == uf.upper()),
                 key=lambda x: (len(x), x))
    return set(ids[:amostra] if amostra else ids)


# ---------- provedor de dados da Receita (ponto de extensão) ----------

class ProvedorCnpj(Protocol):
    """Quem entrega empresa e quadro societário de uma lista de CNPJs (14 posições, válidos).

    `em_massa=False`: consulta um CNPJ por vez em serviço de terceiros (BrasilAPI); o pipeline
    entrega só os `--limite-rfb` CNPJs de maior valor. `em_massa=True`: aguenta o conjunto inteiro
    (`ProvedorReceitaMensal`, que varre em streaming os arquivos mensais da Receita); o
    pipeline entrega todos e o limite não vale. `--limite-rfb 0` desliga a Receita em ambos.
    Para plugar um provedor novo: implemente `buscar` e passe `Pipeline(provedor_rfb=...)`.
    """

    em_massa: bool
    # `Fact.fonte` dos fatos que o provedor produz (None se não se aplica): o pipeline só dá por
    # "já gravada" a `empresa` dessa fonte, e a de outro provedor é pedida de novo e substituída
    fonte_fato: str | None

    def buscar(self, cnpjs: Sequence[str], reusar_raw: bool) -> ResultadoCnpj: ...


class ProvedorBrasilApi:
    """Padrão: a fonte `rfb` do registro (BrasilAPI, uma consulta por CNPJ, com pausa e retry)."""

    em_massa = False
    fonte_fato = None

    def __init__(self, fonte: Any):
        self.fonte = fonte

    def buscar(self, cnpjs: Sequence[str], reusar_raw: bool) -> ResultadoCnpj:
        raw = chamar_fetch(self.fonte, cnpjs=cnpjs, reusar_raw=reusar_raw)
        return ResultadoCnpj(self.fonte.normalize(raw), list(raw.get("indisponiveis", [])))


# ---------- opções e pipeline ----------

@dataclass
class Opcoes:
    fontes: tuple[str, ...] = ("camara",)
    uf: str | None = None
    ano: int | None = None  # ano do arquivo CEAP
    anos_ceap: tuple[int, ...] = ()  # vários anos do CEAP (vale no lugar de `ano`)
    ano_eleicao: int = 2022
    amostra: int | None = None
    limite_rfb: int = 50
    max_votacoes: int | None = 30
    janela_inicio: str = "2025-01-01"
    janela_fim: str = "2025-03-31"
    max_pep: int | None = None
    reusar_raw: bool = False
    detalhar_deputados: bool = False  # GET /deputados/{id}: cpf e nome civil (só os do escopo)
    incluir_proposicoes: bool = False  # proposicao/autoria (alimenta a R05)
    incluir_bens_tse: bool = False  # bem_declarado dos candidatos ligados a deputado (ADR-013)
    max_proposicoes: int | None = 300
    # arquivos em lote da Câmara (ADR-014): opt-in; a presença vale para a janela de votos
    incluir_presenca: bool = False  # `presenca`: presença em eventos encerrados de janela_inicio..janela_fim
    incluir_frentes: bool = False  # `frente`: participação em frentes parlamentares da legislatura 57
    siglas_proposicoes: tuple[str, ...] = ("PL", "PEC", "PLP")
    pseudonimizar: bool = False  # HMAC do CPF de terceiros (precisa de RAIO_X_ID_SALT)
    fixture: str | None = None  # JSON bruto da Câmara em vez de baixar
    # Câmara: o que `CamaraSource.fetch` aceita (ver sources/camara/README.md)
    legislatura_completa: bool = False  # 878 da legislatura em vez dos 513 em exercício
    fonte_votos: str = "api"  # "api" ou "dump" (CSV anual oficial; para mais de um trimestre)
    reusar_dumps: bool = False  # o dump muda todo dia: só é reaproveitado do disco se pedido
    retomar: bool = True  # retoma o checkpoint de uma coleta que caiu
    nacional: bool = False  # todos os deputados em exercício (a CLI também tira os tetos)
    # Receita (passo `rfb`): "brasilapi" (uma consulta por CNPJ, limitada por `limite_rfb`) ou
    # "receita" (arquivos mensais do cadastro aberto, em massa, sem limite; ver sources/rfb/receita_mensal.py)
    rfb_fonte: str = "brasilapi"
    receita_dir: str | None = None  # base dos zips (padrão: `receita/` ao lado da pasta dos brutos)
    receita_competencia: str | None = None  # AAAA-MM; None: a mais recente que responder
    receita_baixar: bool = True  # False: só usa os zips que já estão em `receita_dir`
    ano_populacao: int = ANO_POPULACAO_PADRAO  # passo `ibge`: ano da estimativa de população


@dataclass
class Pipeline:
    store: Store
    opcoes: Opcoes
    registry: dict = field(default_factory=lambda: dict(REGISTRY))
    provedor_rfb: ProvedorCnpj | None = None  # None: BrasilAPI pela fonte `rfb` do registry
    log: Callable[[str], None] = print
    todos_deputados: list[Fact] = field(default_factory=list)
    escopo: set[str] | None = None
    # ids dos deputados conhecidos. Sem escopo (modo nacional ou rodada sem --uf/--amostra) é ele que
    # decide quem entra: voto de quem não está na lista (ex-deputado, suplente que saiu) não vira fato
    # órfão, que inflaria os achados.
    universo: set[str] = field(default_factory=set)
    relatorio: dict[str, Any] = field(default_factory=dict)
    salt: str | None = None
    _provedor: ProvedorCnpj | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        # falha cedo: sem como obter os dados da Receita, a rodada só quebraria no fim, depois de
        # coletar todas as outras fontes
        o = self.opcoes
        if o.rfb_fonte == "receita" and "rfb" in o.fontes and o.limite_rfb > 0:
            provedor = self._provedor_rfb()
            if isinstance(provedor, ProvedorReceitaMensal):
                provedor.verificar_pre_requisitos(o.reusar_raw)

    # ----- orquestração -----

    def executar(self) -> dict[str, Any]:
        if self.opcoes.nacional and (self.opcoes.uf or self.opcoes.amostra):
            raise ValueError("modo nacional não combina com --uf/--amostra: ele cobre todos os "
                             "deputados em exercício")
        if self.opcoes.rfb_fonte not in FONTES_RFB:
            raise ValueError(f"rfb_fonte deve ser um de {FONTES_RFB}, recebi {self.opcoes.rfb_fonte!r}")
        if self.opcoes.fonte_votos not in FONTES_VOTOS:
            raise ValueError(f"fonte_votos deve ser um de {FONTES_VOTOS}, "
                             f"recebi {self.opcoes.fonte_votos!r}")
        desconhecidas = [f for f in self.opcoes.fontes if f not in self.registry]
        if desconhecidas:
            raise ValueError(f"fonte desconhecida: {desconhecidas} (use {sorted(self.registry)})")
        if "ceap" in self.opcoes.fontes and not self._anos_ceap():
            raise ValueError("a fonte ceap precisa de --ano (ou --anos-ceap)")
        if self.opcoes.incluir_proposicoes and "camara" in self.opcoes.fontes and not callable(
                getattr(self.registry["camara"], "fetch_proposicoes", None)):
            raise ValueError("--incluir-proposicoes: a fonte camara não tem fetch_proposicoes")
        if (self.opcoes.incluir_presenca or self.opcoes.incluir_frentes) \
                and "camara" in self.opcoes.fontes and not callable(
                getattr(self.registry["camara"], "fetch_presenca_frentes", None)):
            raise ValueError("--incluir-presenca/--incluir-frentes: a fonte camara não tem "
                             "fetch_presenca_frentes")
        if self.opcoes.pseudonimizar:
            self.salt = salt_do_ambiente()  # falha antes de coletar qualquer coisa
        if "camara" not in self.opcoes.fontes:
            self._deputados_do_banco()
        for nome in ORDEM:
            if nome in self.opcoes.fontes:
                self.log(f"[{nome}] ...")
                if nome in FONTES_QUE_FILTRAM and self.escopo is None and not self.universo:
                    self.log("    ATENÇÃO: sem deputados no banco, nada filtrado (rode a fonte camara "
                             "antes para só gravar o que é de deputado)")
                getattr(self, f"_passo_{nome}")()
        if {"ceap", "cgu", "rfb"} & set(self.opcoes.fontes):
            self._ligar_cnpj()
        self.relatorio["escopo_deputados"] = None if self.escopo is None else len(self.escopo)
        return self.relatorio

    # ----- contexto -----

    def _deputados_do_banco(self) -> None:
        self.todos_deputados = list(deputados_unicos(self.store.facts_by_tipo("deputado")).values())
        self.escopo = selecionar_escopo(self.todos_deputados, self.opcoes.uf, self.opcoes.amostra)
        self.universo = {d.chave for d in self.todos_deputados}

    def _no_escopo(self, dep_id: Any) -> bool:
        if self.escopo is not None:
            return str(dep_id) in self.escopo
        return not self.universo or str(dep_id) in self.universo  # sem deputados conhecidos: tudo

    def _ufs_do_escopo(self) -> list[str | None]:
        if self.opcoes.uf:
            return [self.opcoes.uf.upper()]
        if self.escopo is None:
            return [None]
        d = deputados_unicos(self.todos_deputados)
        return sorted({d[i].atributos["uf"] for i in self.escopo if i in d and d[i].atributos.get("uf")})

    def _cnpjs_do_escopo(self) -> set[str]:
        return {f.atributos["cnpj"] for f in self.store.facts_by_tipo("despesa_ceap")
                if f.atributos.get("cnpj") and self._no_escopo(f.atributos.get("deputado_id"))}

    def _p(self, fatos: list[Fact]) -> list[Fact]:
        """Pseudonimiza o CPF de terceiros quando pedido (--pseudonimizar)."""
        return pseudonimizar_fatos(fatos, self.salt) if self.salt else fatos

    def _gravar(self, fatos: list[Fact], res: Resolucao | None = None,
                origens: Iterable[str] = ()) -> None:
        n = self.store.upsert_facts(self._p(fatos))  # ponto único: nada é gravado sem passar aqui
        if res is not None:
            self.store.upsert_links(res.links, substituir_origens=origens)
            self.store.save_ambiguities(res.ambiguos, substituir_origens=origens)
        self.log(f"    {n} fatos gravados, {len(res.links) if res else 0} links")

    def _restringir(self, res: Resolucao, tipo: str) -> tuple[list[Fact], Resolucao]:
        """Só ficam fatos ligados a deputado do escopo (e seus links). Sem escopo vale a lista de
        deputados conhecidos: candidato ou autor de emenda que não é deputado não é gravado (sem
        deputados conhecidos, nada é filtrado)."""
        if self.escopo is None and not self.universo:
            return res.fatos, res
        fatos = [f for f in res.fatos if self._no_escopo(f.atributos.get("deputado_id"))
                 and f.atributos.get("deputado_id")]
        ficam = {f"{tipo}:{f.chave}" for f in fatos}
        links = [lk for lk in res.links if lk.origem in ficam
                 and self._no_escopo(lk.destino.removeprefix("deputado:"))]
        amb = [a for a in res.ambiguos if any(self._no_escopo(c.removeprefix("deputado:"))
                                              for c in a.candidatos)]
        return fatos, Resolucao(fatos=fatos, links=links, ambiguos=amb)

    # ----- passos -----

    def _passo_camara(self) -> None:
        o = self.opcoes
        src = self.registry["camara"]()
        raw = self._raw_camara(src)
        fatos = src.normalize(raw)
        self.todos_deputados = list(deputados_unicos(
            [f for f in fatos if f.tipo == "deputado"]).values())
        self.escopo = selecionar_escopo(self.todos_deputados, o.uf, o.amostra)
        self.universo = {d.chave for d in self.todos_deputados}
        ficam = [f for f in fatos if f.tipo == "votacao"] + \
                [f for f in self.todos_deputados if self._no_escopo(f.chave)] + \
                [f for f in fatos if f.tipo in ("voto", "autoria")
                 and self._no_escopo(f.atributos.get("deputado_id"))]
        votacoes = [f.chave for f in ficam if f.tipo == "votacao"]
        onde: dict[str, Collection] = {"votacao_id": votacoes}
        if self.escopo is not None:
            onde["deputado_id"] = self.escopo
        if ficam:
            self.store.delete_facts("voto", fonte=ficam[0].fonte, onde=onde)
        self._gravar(ficam)
        self.relatorio["camara"] = {"deputados_total": len(self.todos_deputados),
                                    "deputados_escopo": len(self.todos_deputados)
                                    if self.escopo is None else len(self.escopo)}
        if o.incluir_proposicoes:
            self._proposicoes(src)
        if o.incluir_presenca or o.incluir_frentes:
            self._presenca_e_frentes(src)

    def _presenca_e_frentes(self, src: Any) -> None:
        """`presenca` e `frente` (arquivos em lote, ADR-014) dos deputados do escopo. Recarrega só o
        que o pedido cobre: a presença da janela (outros períodos ficam) e as frentes da legislatura."""
        o = self.opcoes
        ids = self.escopo if self.escopo is not None else (self.universo or None)
        pedido = {"data_inicio": o.janela_inicio, "data_fim": o.janela_fim,
                  "incluir_presenca": o.incluir_presenca, "incluir_frentes": o.incluir_frentes,
                  "deputado_ids": None if ids is None else sorted(ids, key=lambda x: (len(x), x)),
                  "reusar_dumps": o.reusar_dumps}
        raw = src.fetch_presenca_frentes(**montar_kwargs(src.fetch_presenca_frentes, pedido))
        fatos = src.normalize({k: raw[k] for k in ("presencas", "frentes") if k in raw})
        de_escopo = {"deputado_id": self.escopo} if self.escopo is not None else {}
        alertas: list[str] = []
        if o.incluir_presenca:
            presencas = [f for f in fatos if f.tipo == "presenca"
                         and self._no_escopo(f.atributos.get("deputado_id"))]
            eventos = (raw.get("descartadas", {}).get("presenca") or {}).get(
                "eventos_encerrados_na_janela", 0)
            if not presencas and eventos:
                # a janela tinha eventos encerrados e nenhuma presença chegou: arquivo ou formato
                # mudado, não ausência. Apagar aqui destruiria o que já está no banco.
                alertas.append(f"presença: {eventos} evento(s) encerrado(s) na janela e nenhuma "
                               "presença lida para o escopo; o que já estava gravado foi mantido")
            else:
                self.store.delete_facts("presenca", fonte=FONTE_CAMARA, onde=de_escopo,
                                        data_entre=(o.janela_inicio, o.janela_fim))
                self._gravar(presencas)
            self.relatorio["camara"]["presencas"] = len(presencas)
        if o.incluir_frentes:
            frentes = [f for f in fatos if f.tipo == "frente"
                       and self._no_escopo(f.atributos.get("deputado_id"))]
            if not frentes:
                # frente vazia nunca é legítima (centenas por deputado): provável mudança no arquivo
                # (ex.: coluna da legislatura). Mantém o que havia em vez de apagar.
                alertas.append("frentes: nenhuma frente da legislatura "
                               f"{LEGISLATURA_PADRAO} lida para o escopo (o formato do arquivo "
                               "mudou?); o que já estava gravado foi mantido")
            else:
                self.store.delete_facts("frente", fonte=FONTE_CAMARA,
                                        onde={**de_escopo, "legislatura": [LEGISLATURA_PADRAO]})
                self._gravar(frentes)
            self.relatorio["camara"]["frentes"] = len(frentes)
        for a in alertas:
            self.log(f"    ATENÇÃO: {a}")
        self.relatorio["camara"]["lote_alertas"] = alertas
        self.relatorio["camara"]["lote_descartadas"] = raw.get("descartadas", {})

    def _proposicoes(self, src: Any) -> None:
        """proposicao + autoria (PL/PEC/PLP da janela) dos deputados do escopo. Só fica autoria
        de deputado do escopo, e a proposição que tem ao menos uma delas."""
        o = self.opcoes
        ids = None if self.escopo is None else sorted(self.escopo, key=lambda x: (len(x), x))
        pedido = {"data_inicio": o.janela_inicio, "data_fim": o.janela_fim, "deputado_ids": ids,
                  "siglas_tipo": o.siglas_proposicoes, "max_proposicoes": o.max_proposicoes,
                  "retomar": o.retomar}
        raw = src.fetch_proposicoes(**montar_kwargs(src.fetch_proposicoes, pedido))
        fatos = src.normalize({"proposicoes": raw.get("proposicoes", [])})
        autorias = [f for f in fatos if f.tipo == "autoria"
                    and self._no_escopo(f.atributos.get("deputado_id"))]
        com_autor = {f.atributos.get("proposicao_id") for f in autorias}
        props = [f for f in fatos if f.tipo == "proposicao" and f.chave in com_autor]
        if autorias:
            self.store.delete_facts("autoria", fonte=autorias[0].fonte,
                                    onde={"deputado_id": self.escopo}
                                    if self.escopo is not None else None)
        self._gravar(props + autorias)
        self.relatorio["camara"].update({"proposicoes": len(props), "autorias": len(autorias),
                                         "proposicoes_erros": len(raw.get("erros", []))})

    def _raw_camara(self, src: Any) -> dict:
        o = self.opcoes
        if o.fixture:
            return json.loads(Path(o.fixture).read_text(encoding="utf-8"))
        alvo = src.raw_path(f"camara_{o.janela_inicio}_{o.janela_fim}.json")
        cache = (json.loads(alvo.read_text(encoding="utf-8"))
                 if alvo.exists() and (o.reusar_raw or o.detalhar_deputados) else None)
        cache = self._cache_do_escopo(cache, alvo.name)
        extra: dict[str, Any] = {}
        if o.detalhar_deputados:
            self._exigir_detalhamento(src)
            extra["detalhar_deputados"] = self._ids_para_detalhar(src, cache)
        if o.reusar_raw and cache is not None and self._cache_serve(cache, extra):
            self.log(f"    reaproveitando {alvo.name}")
            if o.max_votacoes is not None:
                cache["votacoes"] = cache.get("votacoes", [])[:o.max_votacoes]
            return cache
        return chamar_fetch(src, data_inicio=o.janela_inicio, data_fim=o.janela_fim,
                            max_votacoes=o.max_votacoes, **self._opcoes_camara(), **extra)

    def _opcoes_camara(self) -> dict[str, Any]:
        o = self.opcoes
        return {"legislatura_completa": o.legislatura_completa, "fonte_votos": o.fonte_votos,
                "reusar_dumps": o.reusar_dumps, "retomar": o.retomar}

    def _cache_do_escopo(self, cache: dict | None, nome: str) -> dict | None:
        """O bruto em disco só vale se o escopo gravado nele (legislatura, janela, fonte e teto de
        votações) serve ao pedido; senão é ignorado e a coleta refeita, COM aviso. Bruto sem registro
        de escopo (de antes dele existir) só serve à rodada de amostra."""
        if cache is None:
            return None
        o = self.opcoes
        pedido = escopo_da_coleta(legislatura_completa=o.legislatura_completa,
                                  janela_inicio=o.janela_inicio, janela_fim=o.janela_fim,
                                  fonte_votos=o.fonte_votos, max_votacoes=o.max_votacoes)
        pode, msg = avaliar_reuso(cache.get("_escopo"), pedido,
                                  estrito=o.nacional or not (o.uf or o.amostra))
        if not pode:
            if o.reusar_raw:  # sem --reusar-raw ninguém esperava reaproveitar
                self.log(f"    ATENÇÃO: {nome} não reaproveitado: {msg}; coletando de novo")
            return None
        if msg and o.reusar_raw:
            self.log(f"    ATENÇÃO: {nome}: {msg}")
        return cache

    @staticmethod
    def _exigir_detalhamento(src: Any) -> None:
        params = inspect.signature(src.fetch).parameters
        if "detalhar_deputados" not in params and not any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
            raise ValueError("--detalhar-deputados: o fetch desta fonte não aceita "
                             "`detalhar_deputados` (cpf/nome_civil não serão coletados)")

    def _ids_para_detalhar(self, src: Any, cache: dict | None) -> bool | list[str]:
        """True (todos) sem escopo; com escopo, só os ids dele. A lista de deputados vem do cache
        ou de uma coleta prévia sem votações (o escopo só existe depois de conhecê-la)."""
        o = self.opcoes
        if not o.uf and not o.amostra:
            return True
        if cache is None:
            cache = chamar_fetch(src, data_inicio=o.janela_inicio, data_fim=o.janela_fim,
                                 max_votacoes=0, **self._opcoes_camara())
        deputados = [f for f in src.normalize({"deputados": cache.get("deputados", [])})
                     if f.tipo == "deputado"]
        escopo = selecionar_escopo(deputados, o.uf, o.amostra) or set()
        return sorted(escopo, key=lambda x: (len(x), x))

    @staticmethod
    def _cache_serve(cache: dict, extra: dict[str, Any]) -> bool:
        """O cache vale se, quando se pediu detalhe, todo deputado pedido já o tem."""
        pedido = extra.get("detalhar_deputados")
        if pedido is None:
            return True
        return all("_detalhe" in d for d in cache.get("deputados", [])
                   if pedido is True or str(d.get("id")) in pedido)

    def _anos_ceap(self) -> tuple[int, ...]:
        """Anos do CEAP a processar: `anos_ceap` se vier, senão `ano`; sem repetição, em ordem."""
        o = self.opcoes
        return tuple(dict.fromkeys(o.anos_ceap or (() if o.ano is None else (o.ano,))))

    def _passo_ceap(self) -> None:
        """Um zip por ano, lido uma única vez (a leitura não depende de quantos deputados há no
        escopo: o filtro é um conjunto em memória). Os anos são processados em sequência, e só um
        ano fica em memória por vez.

        O zip de um ano traz notas de outro ano (dez/2023 dentro do zip de 2024), e o
        `delete_facts(ano_data=)` apaga pela DATA da nota, não pelo ano do arquivo. Por isso os
        deletes de todos os anos da rodada acontecem juntos, antes de qualquer gravação (deletar
        ano a ano apagaria nota que o zip anterior acabou de gravar). Eles esperam o primeiro ano
        baixado e lido com despesas, para uma falha logo no início não apagar nada; se um ano
        POSTERIOR falhar, os anos ainda não recarregados ficam sem despesas até repetir a rodada
        (idempotente)."""
        src = self.registry["ceap"]()
        anos = self._anos_ceap()
        por_ano: dict[int, int] = {}
        com_cnpj = 0
        apagou = False
        for ano in anos:
            raw = chamar_fetch(src, ano=ano)
            fatos = [f for f in src.normalize(raw) if f.tipo == "despesa_ceap"
                     and self._no_escopo(f.atributos.get("deputado_id"))]
            del raw
            if fatos and not apagou:
                for a in anos:
                    self.store.delete_facts(
                        "despesa_ceap", fonte=fatos[0].fonte, ano_data=a,
                        onde={"deputado_id": self.escopo} if self.escopo is not None else None)
                apagou = True
            self._gravar(fatos)
            por_ano[ano] = len(fatos)
            com_cnpj += sum(1 for f in fatos if f.atributos.get("cnpj"))
            del fatos  # o ano seguinte não pode começar com este ainda em memória
        self.relatorio["ceap"] = {"despesas": sum(por_ano.values()), "com_cnpj": com_cnpj,
                                  "por_ano": por_ano}

    def _passo_cgu(self) -> None:
        src = self.registry["cgu"]()
        fatos = src.normalize(chamar_fetch(src))
        sancoes = [f for f in fatos if f.tipo == "sancao"]
        relevantes = self._cnpjs_do_escopo() if self.escopo is not None else None
        if relevantes is not None:
            sancoes = [s for s in sancoes if s.atributos.get("cnpj") in relevantes]
        for fonte in {s.fonte for s in sancoes}:
            self.store.delete_facts("sancao", fonte=fonte,
                                    onde={"cnpj": relevantes} if relevantes is not None else None)
        self._gravar(sancoes)

        res = resolver_emendas([f for f in fatos if f.tipo == "emenda"], self.todos_deputados)
        ficam, res_e = self._restringir(res, "emenda")
        for fonte in {e.fonte for e in res.fatos}:
            self.store.delete_facts("emenda", fonte=fonte, onde={"deputado_id": self.escopo}
                                    if self.escopo is not None else None)
        self._gravar(ficam, res_e, origens=[f"emenda:{f.chave}" for f in ficam])
        self.relatorio["cgu"] = {"sancoes": len(sancoes), "emendas": res.resumo(),
                                 "emendas_gravadas": len(ficam)}

    def _partes_tse(self, src: Any, uf: str | None) -> Iterator[tuple[str | None, dict]]:
        """(uf, bruto) de cada parte a processar, uma por vez. Sem UF (modo nacional) usa
        `fetch_por_uf`, que baixa e entrega uma UF de cada vez; com UF (ou numa fonte sem
        `fetch_por_uf`) é o `fetch` de sempre."""
        o = self.opcoes
        pedido = {"ano": o.ano_eleicao, "conjuntos": ("candidatos", "receitas", "votacao"),
                  "reusar_raw": o.reusar_raw}
        if uf is None and callable(getattr(src, "fetch_por_uf", None)):
            for parte in src.fetch_por_uf(None, **pedido):
                yield parte["uf"], parte
                del parte  # senão esta função segura a UF anterior enquanto a próxima é lida
            return
        yield uf, chamar_fetch(src, uf=uf, **pedido)

    def _passo_tse(self) -> None:
        """Uma UF por vez: baixa, normaliza, grava e solta antes de ir para a próxima. No modo
        nacional o pico de memória é o de uma UF, não o das 27 somadas."""
        src = self.registry["tse"]()
        if self.opcoes.incluir_bens_tse and not callable(getattr(src, "fetch_bens", None)):
            raise ValueError("--bens-tse: a fonte tse não tem fetch_bens")
        if self.opcoes.incluir_bens_tse and self.opcoes.ano_eleicao != ANO_BENS:
            raise ValueError(f"--bens-tse: só a eleição de {ANO_BENS} é coletada (ADR-013); mostrar "
                             "outras exige decidir como exibir mais de uma declaração")
        total = {"total": 0, "ligados": 0, "ambiguos": 0, "sem_match": 0}
        contagem = {"gravadas": 0, "doacoes": 0, "votos": 0, "bens": 0}
        for uf_escopo in self._ufs_do_escopo():
            partes = self._partes_tse(src, uf_escopo)
            for uf, raw in partes:
                self._gravar_uf_tse(src, raw, uf, total, contagem)
                del raw  # o gerador só solta a UF anterior se ninguém mais a segura
        self.relatorio["tse"] = {"candidaturas": total,
                                 "candidaturas_gravadas": contagem["gravadas"],
                                 "doacoes": contagem["doacoes"],
                                 "votos_municipio": contagem["votos"],
                                 **({"bens_declarados": contagem["bens"]}
                                    if self.opcoes.incluir_bens_tse else {})}

    def _gravar_uf_tse(self, src: Any, raw: dict, uf: str | None, total: dict[str, int],
                       contagem: dict[str, int]) -> None:
        o = self.opcoes
        cand_raw = src.normalize({"ano": o.ano_eleicao, "candidatos": raw.get("candidatos", [])})
        res = resolver_candidaturas(cand_raw, self.todos_deputados)
        for k, v in res.resumo().items():
            total[k] += v
        ficam, res_c = self._restringir(res, "candidatura")
        sqs = {f.chave for f in ficam if f.atributos.get("deputado_id")}
        self.store.delete_facts("candidatura", fonte=cand_raw[0].fonte if cand_raw else None,
                                onde={"ano": [o.ano_eleicao], **({"uf": [uf]} if uf else {})})
        # todos os candidatos lidos (não só os mantidos): link e ambiguidade de quem deixou de ser
        # mantido também são limpos
        self._gravar(ficam, res_c, origens=[f"candidatura:{f.chave}" for f in cand_raw])
        contagem["gravadas"] += len(ficam)

        todos_sq = [f.chave for f in cand_raw]
        doa = src.normalize({"ano": o.ano_eleicao, "receitas": [
            r for r in raw.get("receitas", []) if str(r.get("SQ_CANDIDATO")) in sqs]})
        vot = self._votos_por_municipio(src, raw, sqs, uf)
        for tipo, novos in (("doacao", doa), ("votos_municipio", vot)):
            if novos:
                self.store.delete_facts(tipo, fonte=novos[0].fonte,
                                        onde={"sq_candidato": todos_sq})
        self._gravar(doa + vot)
        contagem["doacoes"] += len(doa)
        contagem["votos"] += len(vot)
        if o.incluir_bens_tse:
            contagem["bens"] += self._gravar_bens(src, uf or raw.get("uf"), ficam, todos_sq)
        else:  # sem a flag, mesmo assim some o bem de quem deixou de ter identidade firme
            self._apagar_bens_sem_dono(ficam, todos_sq)

    @staticmethod
    def _donos_dos_bens(candidaturas: list[Fact]) -> dict[str, Fact]:
        """Candidaturas com identidade firme: ligadas a deputado com `deputado_cf` PRESENTE e ≥
        `CF_MIN_BENS`. Patrimônio é dado sensível: cf ausente bloqueia, nunca vira 1,0."""
        return {f.chave: f for f in candidaturas if f.atributos.get("deputado_id")
                and (cf := f.atributos.get("deputado_cf")) is not None and cf >= CF_MIN_BENS}

    def _apagar_bens_sem_dono(self, candidaturas: list[Fact], todos_sq: list[str]) -> None:
        dono = self._donos_dos_bens(candidaturas)
        self.store.delete_facts("bem_declarado", fonte=FONTE_BENS, onde={
            "sq_candidato": [sq for sq in todos_sq if sq not in dono],
            "ano": [self.opcoes.ano_eleicao]})

    def _gravar_bens(self, src: Any, uf: str | None, candidaturas: list[Fact],
                     todos_sq: list[str]) -> int:
        """`bem_declarado` (ADR-013) só dos candidatos já ligados a deputado com certeza ≥
        `CF_MIN_BENS`; carrega `deputado_id` e `deputado_cf` da candidatura. O arquivo do TSE traz
        todos os cargos: o resto é descartado aqui. Sem UF conhecida não há o que pedir."""
        if not uf:
            self.log("    bens: UF desconhecida, nada a buscar")
            return 0
        dono = self._donos_dos_bens(candidaturas)
        o = self.opcoes
        bruto = src.fetch_bens(uf, ano=o.ano_eleicao, reusar_raw=o.reusar_raw)
        if bruto.get("linhas_descartadas"):  # só a contagem: o conteúdo da linha nunca é registrado
            self.log(f"    bens: {bruto['linhas_descartadas']} linha(s) descartada(s) "
                     "(malformadas ou sem cara de bem)")
        bens = []
        for f in src.normalize({"ano": o.ano_eleicao, "bens": bruto.get("bens", [])}):
            if (c := dono.get(f.atributos["sq_candidato"])) is not None:
                extra = {"deputado_id": c.atributos["deputado_id"],
                         "deputado_cf": c.atributos["deputado_cf"]}
                bens.append(f.model_copy(update={"atributos": {**f.atributos, **extra}}))
        self.store.delete_facts("bem_declarado", fonte=FONTE_BENS,
                                onde={"sq_candidato": todos_sq, "ano": [o.ano_eleicao]})
        self._gravar(bens)
        return len(bens)

    @staticmethod
    def _votos_por_municipio(src: Any, raw: dict, sqs: set[str], uf: str | None) -> list[Fact]:
        """Normaliza a votação município a município (os totais por município continuam certos)
        e já descarta quem não é do escopo: o estado inteiro de uma vez são centenas de milhares
        de fatos que ninguém usa."""
        grupos: dict[str, list[dict]] = defaultdict(list)
        for r in raw.get("votacao", []):
            grupos[str(r.get("CD_MUNICIPIO"))].append(r)
        ibge = [m for m in raw.get("municipios_ibge") or [] if not uf or m.get("uf") == uf]
        out: list[Fact] = []
        for linhas in grupos.values():
            out += [f for f in src.normalize({"ano": raw.get("ano"), "votacao": linhas,
                                              "municipios_ibge": ibge})
                    if f.tipo == "votos_municipio" and f.atributos.get("sq_candidato") in sqs]
        return out

    def _passo_opensanctions(self) -> None:
        src = self.registry["opensanctions"]()
        peps = [f for f in src.normalize(chamar_fetch(src, max_entidades=self.opcoes.max_pep))
                if f.tipo == "pep"]
        cands = self.store.facts_by_tipo("candidatura")
        res = resolver_peps(peps, self.todos_deputados, cands, self.store.load_links("candidatura"))
        ligados = {lk.origem for lk in res.links
                   if self._no_escopo(lk.destino.removeprefix("deputado:"))}
        ficam = [f for f in peps if f"pep:{f.chave}" in ligados]
        links = [lk for lk in res.links if lk.origem in ligados
                 and self._no_escopo(lk.destino.removeprefix("deputado:"))]
        amb = [a for a in res.ambiguos if any(
            self._no_escopo(c.removeprefix("deputado:")) for c in a.candidatos)]
        self._gravar(ficam, Resolucao(links=links, ambiguos=amb), origens=sorted(ligados))
        self.relatorio["opensanctions"] = {"peps_lidos": len(peps), **res.resumo(),
                                           "gravados": len(ficam)}

    def _provedor_rfb(self) -> ProvedorCnpj:
        if self.provedor_rfb is not None:
            return self.provedor_rfb
        if self._provedor is None:
            o = self.opcoes
            if o.rfb_fonte == "receita":
                self._provedor = ProvedorReceitaMensal(
                    o.receita_dir or diretorio_padrao(), competencia=o.receita_competencia,
                    baixar=o.receita_baixar, log=self.log)
            else:
                self._provedor = ProvedorBrasilApi(self.registry["rfb"]())
        return self._provedor

    def _passo_rfb(self) -> None:
        o = self.opcoes
        if o.limite_rfb <= 0:
            self.relatorio["rfb"] = {"consultados": 0}
            return
        provedor = self._provedor_rfb()
        cnpjs = self._cnpjs_para_rfb(None if provedor.em_massa else o.limite_rfb,
                                     provedor.fonte_fato)
        if not cnpjs:
            self.relatorio["rfb"] = {"consultados": 0}
            return
        res = provedor.buscar(cnpjs, o.reusar_raw)
        fatos = res.fatos
        # `socio` antigo (de outro provedor ou de uma rodada anterior) sai só do CNPJ que o provedor
        # devolveu (a `empresa` é regravada por chave, então a do provedor anterior é substituída). CNPJ que
        # ele não devolveu mantém o que tinha, salvo se esse dado já era da própria fonte (rodada repetida).
        antigas = {e.chave: e.fonte for e in self.store.facts_by_tipo("empresa")}
        voltaram = {f.id_oficial for f in fatos}
        limpar = [c for c in cnpjs if c in voltaram
                  or (provedor.fonte_fato and antigas.get(c) == provedor.fonte_fato)]
        self.store.delete_facts("socio", onde={"cnpj": limpar})
        self._gravar(fatos)
        if res.indisponiveis:
            self.log(f"    ATENÇÃO: {len(res.indisponiveis)} CNPJ(s) sem dados da Receita "
                     f"(provedor indisponível): {', '.join(res.indisponiveis)}")
        if res.nao_encontrados:
            self.log(f"    ATENÇÃO: {len(res.nao_encontrados)} CNPJ(s) não constam nos dados da "
                     "Receita; ficam sem empresa e sem sócios")
        self.relatorio["rfb"] = {"consultados": len(cnpjs),
                                 "empresas": sum(1 for f in fatos if f.tipo == "empresa"),
                                 "socios": sum(1 for f in fatos if f.tipo == "socio"),
                                 "indisponiveis": res.indisponiveis}
        if res.relatorio or res.nao_encontrados:
            self.relatorio["rfb"] |= {**res.relatorio, "nao_encontrados": res.nao_encontrados}

    def _passo_ibge(self) -> None:
        """População estimada por município (denominador do "emendas por habitante" da R07). Não
        depende de deputado: com `--uf` grava só os municípios da UF; sem ela, todos. Regrava o
        mesmo ano sem duplicar (outro ano continua no banco).

        IBGE fora do ar, bloqueando (403), com 5xx esgotado ou com resposta inválida NÃO derruba a
        rodada (a população é só contexto da R07): o motivo vai ao log e ao relatório
        (`{"indisponivel": motivo}`) e a população já gravada fica como estava. Erro de
        programação (qualquer outra exceção) continua subindo."""
        o = self.opcoes
        src = self.registry["ibge"]()
        try:
            raw = chamar_fetch(src, ano=o.ano_populacao, reusar_raw=o.reusar_raw)
        except (httpx.HTTPError, ValueError) as e:
            motivo = f"{type(e).__name__}: {e}"
            self.log(f"    ATENÇÃO: IBGE indisponível, população não atualizada e a anterior mantida "
                     f"({motivo})")
            self.relatorio["ibge"] = {"indisponivel": motivo}
            return
        fatos = [f for f in src.normalize(raw)
                 if not o.uf or f.atributos.get("uf") == o.uf.upper()]
        if fatos:
            onde: dict[str, Collection] = {"ano": [o.ano_populacao]}
            if o.uf:
                onde["uf"] = [o.uf.upper()]
            self.store.delete_facts("populacao_municipio", fonte=fatos[0].fonte, onde=onde)
        self._gravar(fatos)
        self.relatorio["ibge"] = {"ano": o.ano_populacao, "municipios": len(fatos),
                                  "populacao_total": sum(f.atributos["populacao"] for f in fatos)}

    def _cnpjs_para_rfb(self, limite: int | None, fonte_fato: str | None = None) -> list[str]:
        """Os `limite` CNPJs válidos de maior valor vistos em despesa_ceap/doacao (PJ) (todos, se
        `limite` for None), menos os que já têm `empresa` gravada: re-executar com o mesmo limite
        não consulta nada de novo. Com `fonte_fato` (provedor em massa), só conta como já gravada a
        `empresa` DESSA fonte: a vinda de outro provedor (BrasilAPI) é pedida de novo e substituída."""
        valor: dict[str, float] = defaultdict(float)
        for f in self.store.facts_by_tipo("despesa_ceap"):
            if f.atributos.get("cnpj") and self._no_escopo(f.atributos.get("deputado_id")):
                valor[f.atributos["cnpj"]] += abs(float(f.atributos.get("valor") or 0))
        for f in self.store.facts_by_tipo("doacao"):
            doc = normalizar_cnpj(f.atributos.get("doador_cpf_cnpj"))  # PF, hash e máscara: None
            if doc:
                valor[doc] += abs(float(f.atributos.get("valor") or 0))
        conhecidos = {e.chave for e in self.store.facts_by_tipo("empresa")
                      if fonte_fato is None or e.fonte == fonte_fato}
        ranking = [c for c, _ in sorted(valor.items(), key=lambda kv: (-kv[1], kv[0]))
                   if cnpj_valido(c)][:limite]
        return [c for c in ranking if c not in conhecidos]

    def _ligar_cnpj(self) -> None:
        despesas = [f for f in self.store.facts_by_tipo("despesa_ceap")
                    if self._no_escopo(f.atributos.get("deputado_id"))]
        res = resolver_cnpj(despesas, self.store.facts_by_tipo("empresa"),
                            self.store.facts_by_tipo("sancao"))
        self.store.upsert_links(
            res.links, substituir_origens=[f"despesa_ceap:{d.chave}" for d in despesas
                                           if d.atributos.get("cnpj")])
        self.relatorio["links_cnpj"] = {
            "empresa": sum(1 for lk in res.links if lk.destino.startswith("empresa:")),
            "sancao": sum(1 for lk in res.links if lk.destino.startswith("sancao:"))}


# ---------- CLI ----------

def _lista_de_anos(texto: str) -> tuple[int, ...]:
    """'2023,2024' -> (2023, 2024), sem repetição e na ordem dada."""
    partes = [p.strip() for p in texto.split(",")]
    if not all(p.isascii() and p.isdigit() and len(p) == 4 and 2000 <= int(p) <= 2100
               for p in partes):
        raise argparse.ArgumentTypeError(
            f"anos inválidos: {texto!r} (esperado ANO[,ANO...] com 4 dígitos, ex.: 2023,2024)")
    return tuple(dict.fromkeys(int(p) for p in partes))


def _competencia(texto: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise argparse.ArgumentTypeError(f"competência inválida: {texto!r} (esperado AAAA-MM)")
    return texto


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--fontes", "--fonte", default="camara",
                    help=f"lista separada por vírgula de: {','.join(ORDEM)}")
    ap.add_argument("--uf", help="restringe a uma UF (ex.: MG)")
    ap.add_argument("--ano", type=int, help="ano do arquivo CEAP (com ceap: --ano ou --anos-ceap)")
    ap.add_argument("--anos-ceap", type=_lista_de_anos, default=(), metavar="ANO[,ANO...]",
                    help="vários anos do CEAP, ex.: 2023,2024 (um zip por ano, um ano de cada vez; "
                         "vale no lugar de --ano)")
    ap.add_argument("--ano-eleicao", type=int, default=2022)
    ap.add_argument("--amostra", type=int, help="só os N primeiros deputados (da UF, se dada)")
    ap.add_argument("--nacional", action="store_true",
                    help="todos os deputados em exercício: sem --uf/--amostra e, salvo se dados, sem "
                         "teto de votações (--max-votacoes) nem de proposições (--max-proposicoes)")
    ap.add_argument("--limite-rfb", type=int, default=50,
                    help="máx. de CNPJs consultados na BrasilAPI (0=nenhum, também com --rfb-fonte receita, "
                         "que não tem limite)")
    ap.add_argument("--rfb-fonte", choices=FONTES_RFB, default="brasilapi",
                    help="de onde vêm empresa e sócios: brasilapi (uma consulta por CNPJ, limitada por "
                         "--limite-rfb) ou receita (arquivos mensais do cadastro aberto da Receita, em "
                         "massa; precisa de RFB_CNPJ_BASE_URL para baixar)")
    ap.add_argument("--receita-dir", help="base dos zips da Receita; os de uma competência ficam em "
                    "<dir>/AAAA-MM/ e o que já estiver lá não é baixado de novo (padrão: receita/ ao "
                    "lado de $RAIO_X_RAW, ex.: data/receita)")
    ap.add_argument("--receita-competencia", type=_competencia, metavar="AAAA-MM",
                    help="competência dos arquivos da Receita (padrão: a mais recente que responder, "
                         "do mês atual até 3 meses atrás)")
    ap.add_argument("--receita-sem-baixar", dest="receita_baixar", action="store_false",
                    help="não baixa nada da Receita: usa só os zips que já estão em --receita-dir")
    ap.add_argument("--ano-populacao", type=int, default=ANO_POPULACAO_PADRAO,
                    help="ano da estimativa de população do IBGE (fonte ibge; padrão: %(default)s)")
    ap.add_argument("--max-votacoes", type=int, default=None,
                    help="teto de votações da janela toda (padrão: 30; sem teto com --nacional)")
    ap.add_argument("--janela-inicio", default="2025-01-01")
    ap.add_argument("--janela-fim", default="2025-03-31")
    ap.add_argument("--legislatura-completa", action="store_true",
                    help="os 878 deputados da legislatura (com suplentes) em vez dos 513 em exercício")
    ap.add_argument("--fonte-votos", choices=FONTES_VOTOS, default="api",
                    help="de onde vêm os votos: api (2 chamadas por votação) ou dump (CSV anual "
                         "oficial; recomendado para mais de um trimestre)")
    ap.add_argument("--reusar-dumps", action="store_true",
                    help="reaproveita os CSV de data/raw/camara/dumps/ (o dump muda todo dia)")
    ap.add_argument("--retomar", dest="retomar", action="store_true", default=True,
                    help="retoma o checkpoint de uma coleta da Câmara que caiu (padrão)")
    ap.add_argument("--sem-retomar", dest="retomar", action="store_false",
                    help="ignora o checkpoint e refaz a coleta da Câmara do zero")
    ap.add_argument("--max-pep", type=int, help="limita entidades lidas do OpenSanctions (teste)")
    ap.add_argument("--reusar-raw", action="store_true",
                    help="usa o bruto já baixado em vez de baixar de novo: Câmara (data/raw/camara/), "
                         "TSE por UF (data/raw/tse/), Receita por CNPJ (data/raw/rfb/) e população do IBGE "
                         "(data/raw/ibge/). O bruto da "
                         "Câmara só é reaproveitado se o escopo gravado nele (legislatura, fonte e "
                         "janela de votos) servir ao pedido")
    ap.add_argument("--detalhar-deputados", action="store_true",
                    help="GET /deputados/{id} (cpf, nome civil) só dos deputados do escopo")
    ap.add_argument("--incluir-proposicoes", action="store_true",
                    help="coleta proposicao/autoria (PL, PEC, PLP) dos deputados do escopo")
    ap.add_argument("--bens-tse", dest="bens_tse", action="store_true",
                    help="coleta os bens declarados (categoria e valor, sem a descrição livre) dos "
                         "candidatos de 2022 já ligados a deputado; contexto, nunca regra (ADR-013)")
    ap.add_argument("--max-proposicoes", type=int, default=None,
                    help="teto de proposições (2 chamadas cada); padrão 300; sem teto com --nacional")
    ap.add_argument("--incluir-presenca", action="store_true",
                    help="coleta `presenca` (presença em eventos encerrados da janela de votos) pelos "
                         "arquivos em lote da Câmara (~20 MB por ano); ADR-014")
    ap.add_argument("--incluir-frentes", action="store_true",
                    help="coleta `frente` (participação em frentes parlamentares da legislatura 57) "
                         "pelo arquivo em lote frentesDeputados.csv (~98 MB); ADR-014")
    ap.add_argument("--pseudonimizar", action="store_true",
                    help="troca o CPF íntegro de terceiros por HMAC-SHA256 (sal em $RAIO_X_ID_SALT)")
    ap.add_argument("--fixture", help="JSON bruto local da Câmara em vez de baixar")
    ap.add_argument("--db", help="arquivo DuckDB (padrão: $RAIO_X_DB ou data/raio_x.duckdb)")
    return ap


def opcoes_da_cli(argv: list[str] | None = None) -> tuple[Opcoes, str | None]:
    """(Opcoes, caminho do banco) da linha de comando. O modo amostra mantém os tetos de sempre
    (30 votações, 300 proposições); `--nacional` os tira, a não ser que sejam dados."""
    ap = _parser()
    a = ap.parse_args(argv)
    if a.nacional and (a.uf or a.amostra):
        ap.error("--nacional não combina com --uf/--amostra (cobre todos os deputados em exercício)")
    max_votacoes = a.max_votacoes if a.max_votacoes is not None else (None if a.nacional else 30)
    max_prop = a.max_proposicoes if a.max_proposicoes is not None else (None if a.nacional else 300)
    fontes = tuple(f.strip() for f in a.fontes.split(",") if f.strip())
    op = Opcoes(fontes=fontes, uf=a.uf, ano=a.ano, anos_ceap=a.anos_ceap,
                ano_eleicao=a.ano_eleicao, amostra=a.amostra,
                limite_rfb=a.limite_rfb, rfb_fonte=a.rfb_fonte, receita_dir=a.receita_dir,
                receita_competencia=a.receita_competencia, receita_baixar=a.receita_baixar,
                ano_populacao=a.ano_populacao,
                max_votacoes=max_votacoes,
                janela_inicio=a.janela_inicio, janela_fim=a.janela_fim, max_pep=a.max_pep,
                reusar_raw=a.reusar_raw, detalhar_deputados=a.detalhar_deputados,
                incluir_proposicoes=a.incluir_proposicoes, max_proposicoes=max_prop,
                incluir_presenca=a.incluir_presenca, incluir_frentes=a.incluir_frentes,
                incluir_bens_tse=a.bens_tse,
                pseudonimizar=a.pseudonimizar, fixture=a.fixture,
                legislatura_completa=a.legislatura_completa, fonte_votos=a.fonte_votos,
                reusar_dumps=a.reusar_dumps, retomar=a.retomar, nacional=a.nacional)
    return op, a.db


def main(argv: list[str] | None = None) -> None:
    op, db = opcoes_da_cli(argv)
    rel = Pipeline(Store(db), op).executar()
    print(json.dumps(rel, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
