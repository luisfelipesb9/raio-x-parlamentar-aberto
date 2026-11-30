"""O que um provedor de dados da Receita devolve ao pipeline.

Mora em `sources/rfb` (e não em `ingest/`) para que um provedor possa devolvê-lo sem importar o
pipeline (a dependência vai só de `sources` para `ingest`); `ingest.pipeline` o reexporta.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from contracts import Fact


@dataclass
class ResultadoCnpj:
    """Fatos `empresa`/`socio` e os CNPJs que o provedor não conseguiu obter (a empresa fica sem
    dados da Receita; nada é inventado). `nao_encontrados`: CNPJ que a fonte consultada não tem
    (não é falha). `relatorio`: contagens extras do provedor, copiadas para `relatorio["rfb"]`."""

    fatos: list[Fact]
    indisponiveis: list[str] = field(default_factory=list)
    nao_encontrados: list[str] = field(default_factory=list)
    relatorio: dict[str, Any] = field(default_factory=dict)
