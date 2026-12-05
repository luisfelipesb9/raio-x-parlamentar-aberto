"""`bem_declarado` (ADR-013) diante da pseudonimização e da varredura de CPF.

Os números que fecham como CPF são calculados aqui (nunca escritos por extenso): o repositório é
varrido por `scripts/checa_pii.py` e um CPF válido literal neste arquivo reprovaria o CI.
"""
from contracts import Fact
from ingest.pseudonimizar import dv_ok, hash_cpf, pseudonimizar_fatos
from ingest.varredura import cpfs_integros

SAL = "sal-de-teste"


def cpf(base9: str) -> str:
    d = [int(c) for c in base9]
    for n in (9, 10):
        soma = sum(v * p for v, p in zip(d, range(n + 1, 1, -1), strict=True))
        d.append((soma * 10 % 11) % 10)
    return "".join(map(str, d))


SQ = cpf("900000017")  # SQ_CANDIDATO (id público do TSE) que fecha como CPF por coincidência
CPF_TERCEIRO = cpf("529982247")
assert dv_ok(SQ) and dv_ok(CPF_TERCEIRO)


def bem(**atributos) -> Fact:
    base = {"ano": 2022, "sq_candidato": SQ, "ordem": 1, "tipo_bem_codigo": 12, "tipo_bem": "Casa",
            "valor": 350000.5}
    return Fact(tipo="bem_declarado", chave=f"2022:{SQ}:1", fonte="tse_bem_candidato",
                id_oficial=f"{SQ}:1", url="https://exemplo/bem_candidato_2022.zip",
                atributos={**base, **atributos})


def test_sq_que_fecha_como_cpf_na_chave_no_id_oficial_e_no_atributo_nao_e_acusado():
    assert cpfs_integros([bem()]) == []


def test_sq_candidato_nao_e_trocado_por_hash_no_bem():
    assert pseudonimizar_fatos([bem()], SAL)[0].atributos["sq_candidato"] == SQ


def test_valor_em_reais_de_nove_digitos_nao_e_confundido_com_cpf():
    valor = float(f"{SQ[:9]}.{SQ[9:]}")  # ex.: 900000017.xx, só com ponto e 2 casas
    assert cpfs_integros([bem(valor=valor)]) == []


def test_cpf_dentro_de_um_atributo_de_texto_do_bem_e_acusado_pela_varredura():
    achados = cpfs_integros([bem(tipo_bem=f"Casa de {CPF_TERCEIRO}")])
    assert [(a.tipo, a.campo) for a in achados] == [("bem_declarado", "tipo_bem")]


def test_pseudonimizacao_troca_cpf_que_aparecer_em_texto_do_bem_e_a_varredura_fecha():
    [f] = pseudonimizar_fatos([bem(tipo_bem=f"Casa de {CPF_TERCEIRO}")], SAL)
    assert f.atributos["tipo_bem"] == f"Casa de {hash_cpf(CPF_TERCEIRO, SAL)}"
    assert cpfs_integros([f]) == []


# ---------- a exceção do float vale só para bem_declarado.valor ----------

def test_cpf_gravado_como_float_em_outro_tipo_continua_acusado():
    f = Fact(tipo="despesa_ceap", chave="d1", fonte="t", id_oficial="d1", url="https://x",
             atributos={"cpf": float(f"{CPF_TERCEIRO}.00")})
    assert [(a.tipo, a.campo) for a in cpfs_integros([f])] == [("despesa_ceap", "cpf")]


def test_cpf_em_float_em_outro_campo_do_proprio_bem_tambem_e_acusado():
    achados = cpfs_integros([bem(tipo_bem_codigo=float(f"{CPF_TERCEIRO}.00"))])
    assert [(a.tipo, a.campo) for a in achados] == [("bem_declarado", "tipo_bem_codigo")]


def test_cpf_em_float_em_valor_de_outro_tipo_continua_acusado():
    f = Fact(tipo="doacao", chave="r1", fonte="t", id_oficial="r1", url="https://x",
             atributos={"valor": float(f"{CPF_TERCEIRO}.00")})
    assert [(a.tipo, a.campo) for a in cpfs_integros([f])] == [("doacao", "valor")]
