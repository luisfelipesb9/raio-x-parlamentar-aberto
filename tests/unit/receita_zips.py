"""Zips minúsculos e sintéticos no layout do cadastro aberto de CNPJ da Receita (só para testes).

Sem cabeçalho, `;`, tudo entre aspas, latin-1. CNPJ e CPF são calculados aqui (nada literal que o
`scripts.checa_pii` tome por documento real); o CPF de sócio já vem mascarado, como na Receita.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from contracts.cnpj import dv_cnpj

COMPETENCIA = "2026-11"


def cnpj(basico: str, ordem: str = "0001") -> str:
    return basico + ordem + dv_cnpj(basico + ordem)


def cpf_valido(base9: str) -> str:
    def dv(txt: str, p0: int) -> str:
        r = sum(int(c) * (p0 - i) for i, c in enumerate(txt)) % 11
        return str(0 if r < 2 else 11 - r)
    d1 = dv(base9, 10)
    return base9 + d1 + dv(base9 + d1, 11)


def linha(*cols: str) -> str:
    return ";".join('"' + c.replace('"', '""') + '"' for c in cols)


def empresa(basico: str, razao: str, natureza="2062", qual="49", capital="1000,00",
            porte="01", ente="") -> str:
    return linha(basico, razao, natureza, qual, capital, porte, ente)


def estab(basico: str, ordem="0001", matriz="1", fantasia="", situacao="2", data_sit="20200101",
          inicio="20100315", cnae="4711301", uf="MG", municipio="4123") -> str:
    dv = dv_cnpj(basico + ordem)
    cols = [basico, ordem, dv, matriz, fantasia, situacao, data_sit, "00", "", "", inicio, cnae,
            "4712100,4713002", "RUA", "DAS FLORES", "10", "SALA 2", "CENTRO", "39400000", uf,
            municipio, "38", "32211234", "", "", "", "", "contato@exemplo.test", "", ""]
    assert len(cols) == 30
    return linha(*cols)


def socio(basico: str, ident="2", nome="MARIA APARECIDA SOUZA", doc="***581507**", qual="49",
          entrada="20150620", pais="", rep="***000000**", nome_rep="REPRESENTANTE SECRETO",
          qual_rep="00", faixa="5") -> str:
    return linha(basico, ident, nome, doc, qual, entrada, pais, rep, nome_rep, qual_rep, faixa)


def zip_com(caminho: Path, linhas: list[str], entrada="K3241.K03200Y4.D61114.CSV") -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    corpo = ("\r\n".join(linhas) + "\r\n").encode("latin-1")
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(entrada, corpo)
    return caminho


def zip_bytes(linhas: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("QUALQUER.NOME", ("\r\n".join(linhas) + "\r\n").encode("latin-1"))
    return buf.getvalue()


def montar_competencia(pasta: Path, empresas: list[list[str]], estabs: list[list[str]],
                       socios: list[list[str]], qualificacoes=None, municipios=None) -> Path:
    """Escreve os zips (uma lista de linhas por partição) em `pasta`."""
    for i, ls in enumerate(empresas):
        zip_com(pasta / f"Empresas{i}.zip", ls, f"K.EMPRECSV{i}")
    for i, ls in enumerate(estabs):
        zip_com(pasta / f"Estabelecimentos{i}.zip", ls, f"K.ESTABELE{i}")
    for i, ls in enumerate(socios):
        zip_com(pasta / f"Socios{i}.zip", ls, f"K.SOCIOCSV{i}")
    zip_com(pasta / "Qualificacoes.zip", [linha(c, d) for c, d in (qualificacoes or QUALIFICACOES)],
            "F.K03200$Z.D61114.QUALSCSV")
    zip_com(pasta / "Municipios.zip", [linha(c, d) for c, d in (municipios or MUNICIPIOS)],
            "F.K03200$Z.D61114.MUNICCSV")
    return pasta


QUALIFICACOES = [("49", "Sócio-Administrador"), ("22", "Sócio"), ("05", "Administrador")]
MUNICIPIOS = [("4123", "MONTES CLAROS"), ("7107", "SÃO PAULO")]
