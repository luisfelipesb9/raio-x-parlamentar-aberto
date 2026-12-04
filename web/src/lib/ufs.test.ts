import { describe, expect, it } from "vitest";
import { nomeDaUf, NOMES_UF, rotuloUf } from "./ufs";

describe("nomeDaUf", () => {
  it("devolve o nome por extenso das 27 UFs", () => {
    expect(Object.keys(NOMES_UF)).toHaveLength(27);
    expect(nomeDaUf("MG")).toBe("Minas Gerais");
    expect(nomeDaUf("DF")).toBe("Distrito Federal");
  });

  it("aceita minúsculas e espaços", () => {
    expect(nomeDaUf(" sp ")).toBe("São Paulo");
  });

  it("devolve null para sigla desconhecida", () => {
    expect(nomeDaUf("XX")).toBeNull();
    expect(nomeDaUf("UF não informada")).toBeNull();
  });
});

describe("rotuloUf", () => {
  it("começa pela sigla visível, sem depender de parênteses (WCAG 2.5.3 Rótulo no nome)", () => {
    // O axe e alguns leitores ignoram o que está entre parênteses ao comparar com o texto visível.
    expect(rotuloUf("MG")).toBe("MG, Minas Gerais");
    expect(rotuloUf("DF")).toBe("DF, Distrito Federal");
  });

  it("devolve undefined para sigla desconhecida (o link fica só com o texto visível)", () => {
    expect(rotuloUf("XX")).toBeUndefined();
  });
});
