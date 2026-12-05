import { describe, expect, it } from "vitest";
import { rotuloCertezaBem, rotuloTipoBem, valorDoBem } from "./bens";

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
