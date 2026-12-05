import type { Nivel } from "@/types/contracts";
import { NIVEIS } from "./nivel";

const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** Valor como o candidato declarou (com centavos). Ausente nunca vira zero. */
export const valorDoBem = (valor: number | null): string => (valor === null ? "valor não informado" : reais.format(valor));

export const rotuloTipoBem = (tipo: string | null): string => tipo?.trim() || "Categoria não informada";

/** O nível aqui é da ligação candidato → deputado, não do bem: o texto diz isso. */
export const rotuloCertezaBem = (nivel: Nivel): string => `${NIVEIS[nivel].rotulo} de que o candidato do TSE é este deputado`;
