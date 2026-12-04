import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { API, deputadoComAlerta } from "./helpers";

/**
 * Acessibilidade automática (issue #21): roda o axe-core nas telas principais e reprova
 * violação de impacto "serious" ou "critical" nas regras WCAG 2.x A/AA.
 *
 * O axe pega só uma parte dos problemas (algo como um terço); ele NÃO substitui o teste manual
 * com leitor de tela (docs/ux/roteiro-leitor-de-tela.md).
 *
 * As animações de entrada são desligadas (prefers-reduced-motion) para o axe medir o contraste
 * do estado final, e não de um quadro no meio de um fade.
 */
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const IMPACTOS_QUE_REPROVAM = ["serious", "critical"];

async function violacoesGraves(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  return violations
    .filter((v) => IMPACTOS_QUE_REPROVAM.includes(v.impact ?? ""))
    .map((v) => {
      const alvos = v.nodes.slice(0, 5).map((n) => `    ${n.target.join(" ")}\n      ${n.failureSummary?.split("\n").join("\n      ")}`);
      return `[${v.impact}] ${v.id}: ${v.help} (${v.nodes.length} elemento(s))\n${alvos.join("\n")}`;
    });
}

async function semViolacoesGraves(page: Page): Promise<void> {
  // Volta ao topo: com a página rolada, o cabeçalho fixo cobre parte dos botões que estão embaixo
  // dele e o axe (regra target-size) acusa "alvo parcialmente coberto", que depende da rolagem e
  // não do produto. No topo o resultado é o mesmo em toda execução.
  await page.evaluate(() => window.scrollTo(0, 0));
  const achadas = await violacoesGraves(page);
  expect(achadas, `violações do axe:\n${achadas.join("\n")}`).toEqual([]);
}

test.describe("axe: sem violações sérias ou críticas (WCAG 2.x A/AA)", () => {
  test.beforeEach(async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
  });

  test("início", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("lista de deputados", async ({ page }) => {
    await page.goto("/deputados");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("ficha de um deputado com alerta, com a trilha aberta", async ({ page, request }) => {
    const alvo = await deputadoComAlerta(request);
    await page.goto(`/deputado/${alvo.id}`);
    await expect(page.getByRole("heading", { level: 1, name: alvo.nome })).toBeVisible();
    await page.getByRole("button", { name: /como sabemos disso\?/i }).first().click();
    await expect(page.getByRole("region", { name: /como sabemos disso/i }).first()).toBeVisible();
    await page.getByRole("button", { name: /verificar na fonte/i }).first().click();
    await expect(page.getByRole("region", { name: /verificar na fonte/i }).first()).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("perguntar, já com a resposta e a trilha da prova", async ({ page, request }) => {
    const alvo = await deputadoComAlerta(request);
    await page.goto(`/perguntar?deputado=${alvo.id}`);
    await page.getByLabel(/o que você quer saber/i).selectOption("merece_atencao_fiscalizacao");
    await page.getByRole("button", { name: /perguntar/i }).click();
    await expect(page.getByRole("region", { name: /resposta do sistema/i })).toBeVisible();
    await expect(page.getByRole("tree", { name: /trilha da prova/i })).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("grafo (mapa) com o painel do nó aberto pela lista", async ({ page, request }) => {
    const alvo = await deputadoComAlerta(request);
    await page.goto(`/grafo?centro=deputado:${alvo.id}`);
    await expect(page.getByRole("img", { name: /mapa de relações/i })).toBeVisible();
    await page.waitForFunction(() => Boolean((window as unknown as { __raioXCy?: unknown }).__raioXCy));
    await page.getByRole("button", { name: /ver os nós como lista/i }).click();
    await page.getByRole("list", { name: /nós do grafo/i }).getByRole("button").first().click();
    await expect(page.getByRole("complementary", { name: /detalhes do nó/i })).toBeVisible();
    // O desenho do Cytoscape é um <canvas>: o axe não enxerga dentro dele. O equivalente
    // acessível (a lista de nós e o painel) está na página e é verificado aqui.
    await semViolacoesGraves(page);
  });

  test("comparar dois deputados", async ({ page, request }) => {
    const r = await request.get(`${API}/deputados?page_size=2`);
    const { items } = (await r.json()) as { items: { id: string; nome: string }[] };
    const [a, b] = items as [{ id: string; nome: string }, { id: string; nome: string }];
    await page.goto(`/comparar?a=${a.id}&b=${b.id}`);
    await expect(page.getByRole("heading", { level: 1, name: /comparar/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: b.nome, exact: true })).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("fontes e método", async ({ page }) => {
    await page.goto("/fontes");
    await expect(page.getByRole("table", { name: /fontes oficiais usadas/i })).toBeVisible();
    await semViolacoesGraves(page);
  });

  test("glossário", async ({ page }) => {
    await page.goto("/glossario");
    await expect(page.getByRole("heading", { level: 1, name: /glossário/i })).toBeVisible();
    await semViolacoesGraves(page);
  });
});

test.describe("axe no tema escuro", () => {
  test.beforeEach(async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
  });

  for (const [nome, rota] of [
    ["início", "/"],
    ["fontes e método", "/fontes"],
    ["glossário", "/glossario"],
  ] as const) {
    test(nome, async ({ page }) => {
      await page.goto(rota);
      await page.getByRole("button", { name: /tema escuro/i }).click();
      await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
      await semViolacoesGraves(page);
    });
  }

  test("ficha de um deputado com alerta", async ({ page, request }) => {
    const alvo = await deputadoComAlerta(request);
    await page.goto(`/deputado/${alvo.id}`);
    await page.getByRole("button", { name: /tema escuro/i }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByRole("button", { name: /como sabemos disso\?/i }).first().click();
    await semViolacoesGraves(page);
  });
});
