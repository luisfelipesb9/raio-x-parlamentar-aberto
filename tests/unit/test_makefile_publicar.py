"""Makefile: `make publicar` e o novo passo de `make sample-publico` (ADR-011)."""
from pathlib import Path

MAKEFILE = (Path(__file__).resolve().parents[2] / "Makefile").read_text(encoding="utf-8")
ORIGEM = "$(or $(TMPDIR),/tmp)/raio_x_publico_origem.duckdb"  # fora da árvore: o deploy-check não reprova
PUBLICO = "data/sample/raio_x_publico.duckdb"


def _alvo(nome: str) -> str:
    linhas = MAKEFILE.splitlines()
    ini = next(i for i, ln in enumerate(linhas) if ln.startswith(f"{nome}:"))
    corpo = []
    for ln in linhas[ini + 1:]:
        if not ln.startswith(("\t", " ")):
            break
        corpo.append(ln)
    return "\n".join(corpo)


def test_publicar_chama_o_modulo_com_origem_e_destino_padrao():
    alvo = _alvo("publicar")
    assert "python -m publicar" in alvo and "--origem $(ORIGEM)" in alvo and "--destino $(DESTINO)" in alvo
    assert f"ORIGEM ?= {ORIGEM}" in MAKEFILE and f"DESTINO ?= {PUBLICO}" in MAKEFILE


def test_publicar_esta_declarado_como_phony():
    assert "publicar" in MAKEFILE.splitlines()[0].split()


def test_sample_publico_gera_a_origem_pseudonimizada_e_termina_em_publicar():
    alvo = _alvo("sample-publico")
    assert "--pseudonimizar --db $(ORIGEM)" in alvo
    assert "RAIO_X_DB=$(ORIGEM) uv run python -m engine.run" in alvo
    assert "python -m ingest.varredura --db $(ORIGEM)" in alvo
    assert alvo.rstrip().splitlines()[-1].strip() == "$(MAKE) publicar"
    assert f"--db {PUBLICO}" not in alvo
    assert "data/" not in ORIGEM  # o arquivo público só nasce em `publicar`


# ---------- make verifica-publico (ADR-011: conferir o público contra a origem) ----------
def test_verifica_publico_confere_o_destino_contra_a_origem():
    alvo = _alvo("verifica-publico")
    assert "python -m scripts.verifica_publico" in alvo
    assert "--origem $(ORIGEM)" in alvo and "--publico $(DESTINO)" in alvo
    assert "verifica-publico" in MAKEFILE.splitlines()[0].split()


def test_verifica_publico_nacional_usa_as_variaveis_do_nacional():
    alvo = _alvo("verifica-publico-nacional")
    assert "--origem $(ORIGEM_NACIONAL)" in alvo and "--publico $(DESTINO_NACIONAL)" in alvo
    assert "verifica-publico-nacional" in MAKEFILE.splitlines()[0].split()
