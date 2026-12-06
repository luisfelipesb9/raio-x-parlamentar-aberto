"""Impressão digital do sal da pseudonimização (`RAIO_X_ID_SALT`), para conferir que é o MESMO da produção.

Impressão = HMAC-SHA256 com o sal como chave sobre o texto fixo `TEXTO_FIXO` (hex, 64 caracteres). Não
revela o sal: invertê-la exigiria adivinhar o sal inteiro (o `deploy-check` já exige 32+ caracteres
aleatórios). Pode ficar numa variável de repositório (`RAIO_X_ID_SALT_FP`), que não é segredo.

O sal é lido SÓ do ambiente (nunca de argumento, que apareceria na lista de processos e no histórico) e
nunca é impresso. Só biblioteca padrão.

Uso:
    RAIO_X_ID_SALT=<sal> python -m scripts.impressao_sal                 # imprime a impressão
    RAIO_X_ID_SALT=<sal> python -m scripts.impressao_sal --conferir FP   # 0 se bate, 1 se não, 2 se falta algo

Para gerar localmente, com o sal da produção (o mesmo da Vercel) exportado só nesse comando:
    RAIO_X_ID_SALT='<sal>' python3 -m scripts.impressao_sal
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import re
import sys

TEXTO_FIXO = b"raio-x-parlamentar:impressao-do-sal:v1"
VAR_SAL = "RAIO_X_ID_SALT"
OK, DIFERENTE, AUSENTE = 0, 1, 2


def impressao(sal: str) -> str:
    """HMAC-SHA256(chave=sal, mensagem=TEXTO_FIXO) em hex minúsculo."""
    if not sal:
        raise ValueError("sal vazio")
    return hmac.new(sal.encode("utf-8"), TEXTO_FIXO, hashlib.sha256).hexdigest()


def confere(sal: str, esperada: str) -> bool:
    """A impressão do sal bate com a esperada? Comparação em tempo constante; formato errado é False."""
    esperada = esperada.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", esperada):
        return False
    return hmac.compare_digest(impressao(sal), esperada)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.impressao_sal", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--conferir", metavar="FP", help="impressão esperada (ex.: $RAIO_X_ID_SALT_FP)")
    a = ap.parse_args(argv)
    sal = os.environ.get(VAR_SAL, "")
    if not sal:
        print(f"{VAR_SAL} ausente no ambiente", file=sys.stderr)
        return AUSENTE
    if a.conferir is None:
        print(impressao(sal))
        return OK
    if not a.conferir.strip():
        print("impressão esperada ausente (variável RAIO_X_ID_SALT_FP vazia)", file=sys.stderr)
        return AUSENTE
    if confere(sal, a.conferir):
        print("sal confere com a impressão esperada")
        return OK
    print("o sal NÃO confere com a impressão esperada (não é o sal da produção, ou a impressão está errada)",
          file=sys.stderr)
    return DIFERENTE


if __name__ == "__main__":
    sys.exit(main())
