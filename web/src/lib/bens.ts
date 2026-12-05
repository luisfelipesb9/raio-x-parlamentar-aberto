import type { BensDeclaradosResposta, Nivel } from "@/types/contracts";
import { NIVEIS } from "./nivel";

const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** Valor como o candidato declarou (com centavos). Ausente nunca vira zero. */
export const valorDoBem = (valor: number | null): string => (valor === null ? "valor não informado" : reais.format(valor));

export const rotuloTipoBem = (tipo: string | null): string => tipo?.trim() || "Categoria não informada";

/** O nível aqui é da ligação candidato → deputado, não do bem: o texto diz isso. */
export const rotuloCertezaBem = (nivel: Nivel): string => `${NIVEIS[nivel].rotulo} de que o candidato do TSE é este deputado`;

export type SituacaoBens = "oculto" | "sem_bens" | "com_bens";

/** Sem bens ingeridos na base (coleta opcional) a lista vazia não diz nada: o bloco nem aparece. */
export const situacaoBens = (d: BensDeclaradosResposta): SituacaoBens =>
  !d.fonte_na_base ? "oculto" : d.declaracoes.length === 0 ? "sem_bens" : "com_bens";

export const TEXTO_SEM_BENS =
  "Não há bens declarados ligados a este deputado na base. Isso não permite concluir nada: pode não ter sido possível ligar a candidatura a ele com certeza.";
