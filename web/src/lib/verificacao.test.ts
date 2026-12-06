import { describe, expect, it } from "vitest";
import {
  formataData,
  formataTeto,
  linhasMetricas,
  listaTipos,
  nivelMaximoR01,
  nomeRegra,
  periodoColeta,
  R01_CF_BASE,
  R01_FATOR_POUCOS_VOTOS,
  R01_LIMIAR,
  R01_VOTOS_PARA_SEM_PENALIDADE,
  resumoColeta,
  rotuloFonte,
  rotuloMetrica,
  textoColeta,
} from "./verificacao";

describe("resumoColeta e textoColeta", () => {
  // como a produção em 06/12/2026: 9 fontes com a última coleta em 27/11 e só a Receita em 30/11
  const producao = [
    ...["camara_api_v2", "camara_ceap", "cgu_ceis", "cgu_cnep", "cgu_emendas", "opensanctions_br_pep", "tse_consulta_cand", "tse_prestacao_contas", "tse_votacao_munzona"].map(
      (fonte) => ({ fonte, coletado_em_max: "2026-11-27T19:59:20.543907Z" }),
    ),
    { fonte: "receita_dados_abertos_cnpj", coletado_em_max: "2026-11-30T14:09:57.773465Z" },
  ];

  it("a data que importa é a mais antiga: intervalo e quantas fontes estão nela", () => {
    expect(resumoColeta(producao)).toEqual({ maisAntiga: "27/11/2026", maisRecente: "30/11/2026", naMaisAntiga: 9, comData: 10, semData: [] });
    expect(textoColeta(producao)).toBe("Dados coletados entre 27/11/2026 e 30/11/2026. A coleta mais antiga é de 27/11/2026 (9 de 10 fontes).");
  });

  it("fonte sem data (ausente ou inválida) aparece como 'sem data de coleta' e conta no total", () => {
    const fontes = [
      { fonte: "camara_api_v2", coletado_em_max: "2026-11-27T19:59:20Z" },
      { fonte: "receita_dados_abertos_cnpj", coletado_em_max: "2026-11-30T14:09:57Z" },
      { fonte: "camara_ceap", coletado_em_max: null },
      { fonte: "cgu_ceis", coletado_em_max: "ontem" },
    ];
    expect(resumoColeta(fontes).semData).toEqual(["Câmara dos Deputados: cota parlamentar (CEAP)", "CGU: empresas sancionadas (CEIS/CNEP)"]);
    expect(textoColeta(fontes)).toBe(
      "Dados coletados entre 27/11/2026 e 30/11/2026. A coleta mais antiga é de 27/11/2026 (1 de 4 fontes). " +
        "Sem data de coleta: Câmara dos Deputados: cota parlamentar (CEAP); CGU: empresas sancionadas (CEIS/CNEP).",
    );
  });

  it("todas no mesmo dia (horário de Brasília): uma data só", () => {
    const mesmoDia = [
      { fonte: "camara_api_v2", coletado_em_max: "2026-11-27T18:00:00Z" },
      { fonte: "camara_ceap", coletado_em_max: "2026-11-28T02:00:00Z" }, // 27/11 23h em Brasília
    ];
    expect(textoColeta(mesmoDia)).toBe("Dados coletados em 27/11/2026.");
    expect(textoColeta([...mesmoDia, { fonte: "x_y", coletado_em_max: null }])).toBe("Dados coletados em 27/11/2026. Sem data de coleta: x y.");
  });

  it("sem nenhuma data válida não inventa data", () => {
    expect(resumoColeta([{ fonte: "x", coletado_em_max: null }])).toEqual({ maisAntiga: null, maisRecente: null, naMaisAntiga: 0, comData: 0, semData: ["x"] });
    expect(textoColeta([])).toBe("A base não informou a data de coleta de nenhuma fonte.");
    expect(textoColeta([{ fonte: "x", coletado_em_max: "xx" }])).toBe("A base não informou a data de coleta de nenhuma fonte.");
  });
});

describe("formataData", () => {
  it("data pura (AAAA-MM-DD) não muda de dia por fuso", () => {
    expect(formataData("2025-02-04")).toBe("04/02/2025");
    expect(formataData("2025-03-27")).toBe("27/03/2025");
  });

  it("instante com hora vira a data no horário de Brasília", () => {
    expect(formataData("2026-11-23T01:10:04.431378Z")).toBe("22/11/2026");
    expect(formataData("2026-11-23T15:00:00Z")).toBe("23/11/2026");
  });

  it("vazio ou inválido vira travessão, nunca 'Invalid Date'", () => {
    expect(formataData(null)).toBe("—");
    expect(formataData(undefined)).toBe("—");
    expect(formataData("ontem")).toBe("—");
  });
});

describe("periodoColeta", () => {
  it("mesmo dia vira 'em' e dias diferentes viram 'de … a …'", () => {
    expect(periodoColeta("2026-11-23T15:00:00Z", "2026-11-23T16:00:00Z")).toBe("em 23/11/2026");
    expect(periodoColeta("2026-11-20T15:00:00Z", "2026-11-23T15:00:00Z")).toBe("de 20/11/2026 a 23/11/2026");
  });

  it("sem datas diz que não há registro", () => {
    expect(periodoColeta(null, null)).toBe("sem data registrada");
  });
});

describe("rotuloFonte", () => {
  it("troca o id técnico por um nome que a pessoa reconhece", () => {
    expect(rotuloFonte("camara_ceap")).toMatch(/cota parlamentar/i);
    expect(rotuloFonte("receita_dados_abertos_cnpj")).toBe("Receita Federal, dados abertos do CNPJ");
    expect(rotuloFonte("tse_prestacao_contas")).toMatch(/doa/i);
  });

  it("fonte desconhecida não quebra: mostra o id legível", () => {
    expect(rotuloFonte("fonte_nova")).toBe("fonte nova");
  });
});

describe("listaTipos", () => {
  it("troca tipos de fato por palavras comuns e junta em uma frase", () => {
    expect(listaTipos(["despesa_ceap"])).toBe("despesas da cota");
    expect(listaTipos(["autoria", "deputado", "voto"])).toBe("autorias, deputados, votos");
    expect(listaTipos(["tipo_novo"])).toBe("tipo novo");
    expect(listaTipos([])).toBe("—");
  });
});

describe("rotuloMetrica e linhasMetricas", () => {
  it("traduz as chaves do motor", () => {
    expect(rotuloMetrica("n_votacoes")).toBe("Votações consideradas");
    expect(rotuloMetrica("chave_desconhecida")).toBe("chave desconhecida");
  });

  it("formata valores por tipo (porcentagem, reais, contagem) e esconde a duplicata taxa_pct", () => {
    const linhas = linhasMetricas({ taxa_governismo: 0.846, taxa_pct: 85, n_votacoes: 13, valor_emendas: 256801560.16, categoria_top: "Combustíveis" });
    expect(linhas.map((l) => l.chave)).not.toContain("taxa_pct");
    const por = Object.fromEntries(linhas.map((l) => [l.chave, l.valor]));
    expect(por["taxa_governismo"]).toBe("85%");
    expect(por["n_votacoes"]).toBe("13");
    expect(por["valor_emendas"]).toMatch(/R\$\s?256\.801\.560/);
    expect(por["categoria_top"]).toBe("Combustíveis");
  });

  it("métricas da R06/R06b têm rótulo de leigo e valores em reais", () => {
    for (const chave of ["n_circuitos", "n_confirmados", "valor_ceap", "valor_doado"]) {
      expect(rotuloMetrica(chave)).not.toBe(chave.replaceAll("_", " "));
    }
    const linhas = linhasMetricas({ n_circuitos: 2, n_confirmados: 1, valor_ceap: 15234.5, valor_doado: 3000 });
    const por = Object.fromEntries(linhas.map((l) => [l.chave, l.valor]));
    expect(por["n_circuitos"]).toBe("2");
    expect(por["n_confirmados"]).toBe("1");
    expect(por["valor_ceap"]).toMatch(/^R\$\s?15\.235$/);
    expect(por["valor_doado"]).toMatch(/^R\$\s?3\.000$/);
  });

  it("emendas por habitante aparecem em reais com centavos e com texto de leigo (#22)", () => {
    const linhas = linhasMetricas({ emendas_por_habitante: 87.5, populacao_destino: 26500, n_municipios_populacao: 2, ano_populacao: 2026 });
    const por = Object.fromEntries(linhas.map((l) => [l.chave, l.valor]));
    expect(por["emendas_por_habitante"]).toMatch(/^R\$\s?87,50$/);
    expect(por["populacao_destino"]).toBe("26.500");
    expect(por["n_municipios_populacao"]).toBe("2");
    expect(por["ano_populacao"]).toBe("2026");
    for (const chave of ["emendas_por_habitante", "populacao_destino", "n_municipios_populacao", "ano_populacao"]) {
      expect(rotuloMetrica(chave)).not.toBe(chave.replaceAll("_", " "));
    }
    expect(rotuloMetrica("emendas_por_habitante")).toMatch(/por habitante/i);
  });

  it("a conta por habitante mostra numerador, período e cidades sem sugerir valor anual (#22)", () => {
    const linhas = linhasMetricas({
      valor_emendas_com_populacao: 250000, ano_emenda_min: 2015, ano_emenda_max: 2026,
      n_municipios_populacao: 8, emendas_por_habitante: 9.43396, populacao_destino: 26500, ano_populacao: 2026,
    });
    const por = Object.fromEntries(linhas.map((l) => [l.chave, l.valor]));
    expect(por["valor_emendas_com_populacao"]).toMatch(/^R\$\s?250\.000$/);
    expect(por["ano_emenda_min"]).toBe("2015");
    expect(por["ano_emenda_max"]).toBe("2026");
    expect(por["emendas_por_habitante"]).toMatch(/^R\$\s?9,43$/);
    expect(rotuloMetrica("valor_emendas_com_populacao")).toMatch(/cidade identificada/i);
    expect(rotuloMetrica("valor_emendas_com_populacao")).toMatch(/popula/i);
    expect(rotuloMetrica("ano_emenda_min")).toMatch(/primeiro ano/i);
    expect(rotuloMetrica("ano_emenda_max")).toMatch(/último ano/i);
    // a soma é de todos os anos, não anual
    expect(rotuloMetrica("emendas_por_habitante")).toMatch(/soma de todos os anos/i);
    expect(rotuloMetrica("emendas_por_habitante")).toMatch(/não é valor por ano/i);
    // inclui cidades sem voto registrado: não é a mesma contagem de "Cidades que receberam emendas"
    expect(rotuloMetrica("n_municipios_populacao")).toMatch(/mesmo as sem voto registrado/i);
    expect(rotuloMetrica("n_municipios_populacao")).not.toBe(rotuloMetrica("n_municipios_destino"));
  });

  it("valor por habitante abaixo de um centavo vira 'menos de R$ 0,01', não R$ 0,00 (#22)", () => {
    const por = (v: number) => linhasMetricas({ emendas_por_habitante: v })[0]?.valor;
    expect(por(0.002)).toBe("menos de R$ 0,01");
    expect(por(0.0049)).toBe("menos de R$ 0,01");
    expect(por(0.005)).toMatch(/^R\$\s?0,01$/);
    expect(por(7.54717)).toMatch(/^R\$\s?7,55$/);
  });

  it("a fonte do IBGE tem nome de leigo e o tipo, palavra comum (#22)", () => {
    expect(rotuloFonte("ibge_agregados_populacao")).toMatch(/IBGE/);
    expect(listaTipos(["populacao_municipio"])).toBe("população dos municípios");
  });

  it("sem valores devolve lista vazia", () => {
    expect(linhasMetricas({})).toEqual([]);
  });
});

describe("nomeRegra", () => {
  it("dá nome de leigo às regras e não quebra com regra nova", () => {
    expect(nomeRegra("R01")).toMatch(/governo/i);
    expect(nomeRegra("R07")).toMatch(/emendas/i);
    expect(nomeRegra("R99")).toBe("Regra R99");
  });
});

describe("formataTeto", () => {
  it("mostra 0,665 sem arredondar para 0,67 e 0,95 com duas casas", () => {
    expect(formataTeto(0.95 * 0.7)).toBe("0,665");
    expect(formataTeto(0.95)).toBe("0,95");
  });
});

describe("nivelMaximoR01", () => {
  it("com menos de 30 votações com orientação a penalidade de 0,7 limita a certeza a 0,665", () => {
    expect(nivelMaximoR01(22)).toBeCloseTo(0.665, 5);
    expect(nivelMaximoR01(29)).toBeCloseTo(0.665, 5);
  });

  it("com 30 ou mais votações o teto é o CF base da regra (0,95)", () => {
    expect(nivelMaximoR01(30)).toBe(0.95);
    expect(nivelMaximoR01(150)).toBe(0.95);
  });
});

describe("constantes e teto da R01", () => {
  it("exporta os números da regra para o texto da página de fontes", () => {
    expect(R01_CF_BASE).toBe(0.95);
    expect(R01_LIMIAR).toBe(0.7);
    expect(R01_FATOR_POUCOS_VOTOS).toBe(0.7);
    expect(R01_VOTOS_PARA_SEM_PENALIDADE).toBe(30);
  });

  it("o teto é 0,665 com poucos votos possíveis e volta a 0,95 com 30 ou mais", () => {
    expect(formataTeto(nivelMaximoR01(13))).toBe("0,665");
    expect(nivelMaximoR01(30)).toBe(0.95);
  });
});
