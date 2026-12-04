/** Nome por extenso de cada UF (rótulo acessível dos links da lista de deputados). */
export const NOMES_UF: Readonly<Record<string, string>> = {
  AC: "Acre", AL: "Alagoas", AP: "Amapá", AM: "Amazonas", BA: "Bahia", CE: "Ceará", DF: "Distrito Federal",
  ES: "Espírito Santo", GO: "Goiás", MA: "Maranhão", MT: "Mato Grosso", MS: "Mato Grosso do Sul", MG: "Minas Gerais",
  PA: "Pará", PB: "Paraíba", PR: "Paraná", PE: "Pernambuco", PI: "Piauí", RJ: "Rio de Janeiro", RN: "Rio Grande do Norte",
  RS: "Rio Grande do Sul", RO: "Rondônia", RR: "Roraima", SC: "Santa Catarina", SP: "São Paulo", SE: "Sergipe", TO: "Tocantins",
};

export function nomeDaUf(sigla: string): string | null {
  return NOMES_UF[sigla.trim().toUpperCase()] ?? null;
}

/**
 * Rótulo acessível do link de uma UF: começa pela sigla que aparece na tela e traz o nome por extenso.
 * A sigla vem primeiro, e não entre parênteses, porque o axe e alguns leitores ignoram parênteses ao
 * conferir se o texto visível está no nome (WCAG 2.5.3, Rótulo no nome).
 */
export function rotuloUf(sigla: string): string | undefined {
  const nome = nomeDaUf(sigla);
  return nome ? `${sigla.trim().toUpperCase()}, ${nome}` : undefined;
}
