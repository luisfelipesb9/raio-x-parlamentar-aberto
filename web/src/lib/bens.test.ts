import { describe, expect, it } from "vitest";
import type { BensDeclaradosResposta } from "@/types/contracts";
import { TEXTO_SEM_BENS, rotuloCertezaBem, rotuloTipoBem, situacaoBens, valorDoBem } from "./bens";

describe("valorDoBem (valor declarado, com centavos)", () => {
  it("formata em reais, com vírgula decimal e centavos (não arredonda o que o candidato declarou)", () => {
    expect(valorDoBem(350000.5).replace(/\s/g, " ")).toBe("R$ 350.000,50");
    expect(valorDoBem(0).replace(/\s/g, " ")).toBe("R$ 0,00");
  });

  it("valor ausente é dito com todas as letras, nunca vira zero", () => {
    expect(valorDoBem(null)).toBe("valor não informado");
  });
});

describe("rotuloTipoBem", () => {
  it("usa o texto da categoria do TSE", () => {
    expect(rotuloTipoBem("Casa")).toBe("Casa");
  });
  it("categoria ausente tem rótulo neutro", () => {
    expect(rotuloTipoBem(null)).toBe("Categoria não informada");
  });
});

describe("rotuloCertezaBem (certeza de que o candidato é este deputado, não do bem)", () => {
  it("diz de qual certeza se trata, em linguagem simples", () => {
    expect(rotuloCertezaBem("alta")).toBe("Certeza alta de que o candidato do TSE é este deputado");
    expect(rotuloCertezaBem("media")).toBe("Certeza média de que o candidato do TSE é este deputado");
  });
});

const resposta = (fonte_na_base: boolean, n: number): BensDeclaradosResposta => ({
  deputado_id: "1",
  fonte_na_base,
  aviso: "x",
  declaracoes: Array.from({ length: n }, () => ({
    ano: 2022,
    sq_candidato: "1",
    itens: [],
    cf: 1,
    nivel: "alta" as const,
    url_fonte: null,
    url_consulta: "https://x",
  })),
});

describe("situacaoBens (a ausência só diz algo quando a coleta foi feita)", () => {
  it("esconde o bloco quando a base não tem bens ingeridos: lista vazia não quer dizer que não declarou", () => {
    expect(situacaoBens(resposta(false, 0))).toBe("oculto");
  });
  it("com a fonte na base e sem bens ligados ao deputado, mostra o aviso de que nada se conclui", () => {
    expect(situacaoBens(resposta(true, 0))).toBe("sem_bens");
    expect(TEXTO_SEM_BENS).toMatch(/não permite concluir nada/);
    expect(TEXTO_SEM_BENS).toMatch(/ligar a candidatura/);
  });
  it("com bens ligados, mostra as declarações", () => {
    expect(situacaoBens(resposta(true, 1))).toBe("com_bens");
  });
});
