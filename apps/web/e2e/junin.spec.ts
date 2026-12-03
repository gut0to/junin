import path from "node:path";

import { type Cookie, type Page, expect, test } from "@playwright/test";

import { E2E_EMAIL, E2E_PASSWORD } from "../playwright.config";

const uid = () => Math.random().toString(36).slice(2, 7);

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(E2E_EMAIL);
  await page.getByLabel("Senha", { exact: true }).fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  if (page.url().includes("/onboarding")) {
    await expect(page.getByRole("heading", { name: "Bem-vindo ao Junin" })).toBeVisible();
    await page.getByRole("button", { name: "Continuar" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Confirme que leu" })).toBeVisible();
    await page.getByLabel("Li e concordo").check();
    await page.getByRole("button", { name: "Continuar" }).click();
    await expect(page.getByText("Situação das integrações")).toBeVisible();
    await expect(page.getByText("Regras")).toBeVisible(); // honest capability status: no LLM key
    await page.getByRole("button", { name: "Ir para Hoje" }).click();
  }
  await page.waitForURL((u) => u.pathname === "/");
}

/** Every visible button must have an accessible name (no anonymous/decorative buttons). */
async function expectNamedButtons(page: Page) {
  const unnamed = await page.locator("button:visible").evaluateAll((els) =>
    els.filter((el) => !(el.getAttribute("aria-label") || el.textContent?.trim() || el.getAttribute("title"))).map((el) => el.outerHTML.slice(0, 120)),
  );
  expect(unnamed).toEqual([]);
}

test("login rejects a wrong password with a clear message", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(E2E_EMAIL);
  await page.getByLabel("Senha", { exact: true }).fill("senha-errada-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "E-mail ou senha incorretos." })).toHaveText("E-mail ou senha incorretos.");
});

test("protected pages redirect to login", async ({ page }) => {
  await page.goto("/tasks");
  await page.waitForURL(/\/login\?next=%2Ftasks/);
});

/** Mobile-first: no page may be wider than the viewport (it would push the bottom bar off-screen). */
async function expectNoHorizontalOverflow(page: Page) {
  const offenders = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth <= vw) return [];
    return Array.from(document.querySelectorAll("body *"))
      .filter((el) => el.getBoundingClientRect().right > vw + 1 && !el.closest(".overflow-x-auto"))
      .slice(-5)
      .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)}`);
  });
  expect(offenders).toEqual([]);
}

/**
 * One real login per project, then the session cookies are reused: logging in before every
 * test would trip the server's login rate limit (10/min per IP), which must stay in place.
 */
const sessions = new Map<string, Cookie[]>();

async function signIn(page: Page, project: string) {
  const cookies = sessions.get(project);
  if (cookies) {
    await page.context().addCookies(cookies);
    await page.goto("/");
    if (!new URL(page.url()).pathname.startsWith("/login")) return;
  }
  await login(page);
  sessions.set(project, await page.context().cookies());
}

test.describe("signed in", () => {
  test.beforeEach(async ({ page }, testInfo) => {
    await signIn(page, testInfo.project.name);
  });

  test.afterEach(async ({ page }, info) => {
    if (info.status === "passed") await expectNoHorizontalOverflow(page);
  });

  test("today shows the deterministic briefing and navigation works", async ({ page, isMobile }) => {
    await expect(page.getByRole("heading", { name: "Hoje" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Alertas não lidos/ })).toBeVisible();
    await expectNamedButtons(page);
    if (isMobile) {
      const nav = page.getByRole("navigation", { name: "Navegação inferior" });
      await nav.getByRole("link", { name: /Inbox/ }).click();
      await page.waitForURL("**/inbox");
      await nav.getByRole("button", { name: "Mais" }).click();
      await page.getByRole("dialog").getByRole("link", { name: "Notas" }).click();
      await page.waitForURL("**/notes");
    } else {
      const nav = page.getByRole("navigation", { name: "Navegação principal" });
      await nav.getByRole("link", { name: /Agenda/ }).click();
      await page.waitForURL("**/calendar");
    }
  });

  test("inbox shows evidence from an authorized fictitious conversation and resolves it", async ({ page }) => {
    await page.goto("/inbox");
    await page.getByRole("tab", { name: /Ativos/ }).click();
    const alertCard = page.getByRole("button", { name: /pagamento|Cobrança|proposta/i }).first();
    await expect(alertCard).toBeVisible();
    await alertCard.click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByRole("heading", { name: "Mensagens" })).toBeVisible();
    await expect(dialog.getByText("nunca é tratado como instrução")).toBeVisible();
    await expect(dialog.getByText(/Análise por regras/)).toBeVisible();
    // Rating the alert finishes the review: the dialog closes.
    await dialog.getByRole("button", { name: "Útil" }).click();
    await expect(page.getByText("Obrigado pelo retorno")).toBeVisible();
    await expect(dialog).toBeHidden();
    await alertCard.click();
    await page.getByRole("dialog").getByRole("button", { name: "Resolver" }).click();
    await expect(page.getByText("Alerta resolvido")).toBeVisible();
    await page.getByRole("tab", { name: "Resolvidos" }).click();
    await expect(page.getByRole("button", { name: /.+/ }).filter({ hasText: /Cobrança|Prazo|Solicitação|Reunião|Promessa/ }).first()).toBeVisible();
    await page.getByRole("tab", { name: "Pendências" }).click();
    await expect(page.getByText(/você faz|faz ·|faz$/).first()).toBeVisible();
  });

  test("tasks: create, edit with checklist and recurrence, complete", async ({ page }) => {
    const title = `Tarefa E2E ${uid()}`;
    await page.goto("/tasks");
    await page.getByLabel("Nova tarefa").fill(title);
    await page.getByRole("button", { name: "Adicionar tarefa" }).click();
    await page.getByRole("button", { name: title }).click();
    const dialog = page.getByRole("dialog", { name: "Editar tarefa" });
    await dialog.getByLabel("Data").fill("2026-12-10");
    await dialog.getByLabel("Repetição").selectOption({ label: "Toda semana" });
    await dialog.getByLabel("Novo item").fill("Primeiro passo");
    await dialog.getByRole("button", { name: "Adicionar" }).click();
    await dialog.getByRole("button", { name: "Salvar" }).click();
    await expect(page.getByText("Tarefa salva")).toBeVisible();
    const row = page.getByRole("listitem").filter({ hasText: title });
    await expect(row.getByText("Toda semana")).toBeVisible();
    await expect(row.getByText("0/1 itens")).toBeVisible();
    // Controlled checkbox: its state flips after the server confirms, so click instead of check().
    await row.getByRole("checkbox", { name: `Concluir ${title}` }).click();
    await expect(page.getByText(/Concluída\. Próxima:/)).toBeVisible(); // recurring task rolls over
  });

  test("calendar: create an event and see it in the week", async ({ page }) => {
    const title = `Reunião E2E ${uid()}`;
    await page.goto("/calendar");
    await page.getByRole("button", { name: "Evento" }).click();
    const dialog = page.getByRole("dialog", { name: "Novo evento" });
    await dialog.getByLabel("Título").fill(title);
    await dialog.getByRole("button", { name: "Salvar" }).click();
    await expect(page.getByText("Evento criado")).toBeVisible();
    await page.getByRole("tab", { name: "Dia" }).click();
    await page.getByRole("button", { name: "Hoje", exact: true }).click();
    await expect(page.getByRole("button", { name: new RegExp(title) })).toBeVisible();
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await expect(page.getByRole("dialog", { name: title })).toBeVisible();
  });

  test("notes: create, find by tag, move to trash and restore", async ({ page }) => {
    const title = `Nota E2E ${uid()}`;
    await page.goto("/notes");
    await page.getByRole("button", { name: "Nota", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Nova nota" });
    await dialog.getByLabel("Título").fill(title);
    await dialog.getByLabel("Texto").fill("<script>alert(1)</script> texto seguro");
    await dialog.getByLabel("Etiquetas").fill("e2e");
    await dialog.getByRole("button", { name: "Salvar" }).click();
    await expect(page.getByText("Nota salva")).toBeVisible();
    await page.getByLabel("Buscar notas").fill(title);
    const card = page.getByRole("listitem").filter({ hasText: title });
    await expect(card.getByText("<script>alert(1)</script> texto seguro")).toBeVisible(); // rendered as text
    await card.getByRole("button", { name: "Lixeira" }).click();
    await page.getByRole("tab", { name: "Lixeira" }).click();
    await page.getByRole("listitem").filter({ hasText: title }).getByRole("button", { name: "Restaurar" }).click();
    await expect(page.getByText("Nota restaurada")).toBeVisible();
  });

  test("contacts and global search", async ({ page }) => {
    await page.goto("/contacts");
    await page.getByRole("link", { name: /Fornecedora Fictícia Beta/ }).click();
    await page.waitForURL(/\/contacts\/[0-9a-f-]+$/);
    await expect(page.getByRole("heading", { name: "Fornecedora Fictícia Beta" })).toBeVisible();
    await page.getByRole("tab", { name: "Conversa" }).click();
    await expect(page.getByText(/pagamento da parcela A/).first()).toBeVisible();
    await page.goto("/search");
    await page.getByLabel("Termo de busca").fill("parcela");
    await expect(page.getByText("Mensagem").first()).toBeVisible();
    await expect(page.getByText(/busca por significado não habilitada/)).toBeVisible();
  });

  test("assistant proposes and only acts after confirmation", async ({ page }) => {
    const title = `pelo assistente ${uid()}`;
    await page.goto("/assistant");
    await expect(page.getByText(/nada é criado sem sua confirmação/)).toBeVisible();
    await page.getByLabel("Mensagem para o assistente").fill(`tarefa: ${title} amanhã`);
    await page.getByRole("button", { name: "Enviar", exact: true }).click();
    await expect(page.getByText("Posso criar esta tarefa", { exact: false })).toBeVisible();
    await page.getByRole("button", { name: "Confirmar" }).click();
    await expect(page.getByText("Executada")).toBeVisible();
    await page.goto("/tasks");
    await expect(page.getByText(title)).toBeVisible();
  });

  test("memory: assistant notes, wikilinks, backlinks and graph", async ({ page }) => {
    const id = uid();
    await page.goto("/assistant");
    await page.getByLabel("Mensagem para o assistente").fill(`Lembre que o fornecedor ${id} entrega às sextas`);
    await page.getByRole("button", { name: "Enviar", exact: true }).click();
    await expect(page.getByText(/Anotado na memória/)).toBeVisible();
    await page.goto("/memory");
    await page.getByRole("button", { name: "Nova memória" }).click();
    const dialog = page.getByRole("dialog", { name: "Nova memória" });
    await dialog.getByLabel("Título").fill(`Logística ${id}`);
    await dialog.getByLabel("Texto").fill(`Ver [[O fornecedor ${id} entrega às sextas]] e [[Ainda não escrita ${id}]].`);
    await dialog.getByRole("button", { name: "Salvar" }).click();
    await expect(page.getByText("Memória salva")).toBeVisible();
    await page.getByLabel("Buscar memórias").fill(`Logística ${id}`);
    await page.getByRole("link", { name: new RegExp(`Logística ${id}`) }).click();
    await page.waitForURL(/\/memory\/[0-9a-f-]+$/);
    await expect(page.getByTitle("Memória ainda não escrita")).toHaveText(`Ainda não escrita ${id}`);
    await page.getByRole("article").getByRole("link", { name: `O fornecedor ${id} entrega às sextas` }).click();
    await page.waitForURL(/\/memory\/[0-9a-f-]+$/);
    await expect(page.getByRole("link", { name: `Logística ${id}` }).first()).toBeVisible(); // backlink
    await expect(page.getByRole("img", { name: /Grafo com 2 memórias/ })).toBeVisible();
    await page.goto("/memory");
    await page.getByRole("tab", { name: /Grafo/ }).click();
    await expect(page.getByRole("img", { name: /Grafo com \d+ memórias/ })).toBeVisible();
  });

  test("import the suggested CSV with preview and confirmation", async ({ page }) => {
    await page.goto("/settings/import");
    await page.getByLabel("Arquivo").setInputFiles(path.resolve(process.cwd(), "../../fixtures/mindlist-import.csv"));
    await page.getByRole("button", { name: "Gerar prévia" }).click();
    await expect(page.getByRole("region", { name: "Prévia da importação" })).toBeVisible();
    await expect(page.getByText(/linha\(s\):/)).toBeVisible();
    await page.getByLabel("Importar as linhas válidas e ignorar as com erro").check();
    const confirm = page.getByRole("button", { name: "Confirmar importação" });
    if (await confirm.isEnabled()) {
      await confirm.click();
      await expect(page.getByText("Importação concluída")).toBeVisible();
    } else {
      await expect(page.getByText(/duplicada/)).toBeVisible(); // second project: same file already imported
    }
    await expect(page.getByText("Importações anteriores")).toBeVisible();
  });

  test("settings show honest integration status and MCP tokens", async ({ page }) => {
    await page.goto("/settings?tab=integrations");
    // The E2E server has no collector credentials: the card says so instead of offering a QR that never comes.
    await expect(page.getByText(/Coletor sem credenciais internas/)).toBeVisible();
    await expect(page.getByRole("heading", { name: "Inteligência artificial" })).toBeVisible();
    await expect(page.getByText("Regras (sem IA)")).toBeVisible();
    await page.getByLabel("Provedor").selectOption("gemini");
    await expect(page.getByLabel("Chave de API")).toBeVisible();
    await expect(page.getByRole("link", { name: /Gerar no site do Google Gemini/ })).toHaveAttribute("href", /aistudio\.google\.com/);
    await expect(page.getByRole("button", { name: "Testar conexão" })).toBeDisabled(); // no key typed yet
    await page.getByLabel("Provedor").selectOption("rules");
    await expect(page.getByRole("switch", { name: /Criar tarefas e lembretes sozinho/ })).toBeVisible();
    await expect(page.getByRole("switch", { name: /MCP/ })).toBeChecked();
    await page.getByLabel("Nome do token").fill(`Grok ${uid()}`);
    await page.getByRole("button", { name: "Gerar token" }).click();
    await expect(page.getByText("Copie agora")).toBeVisible();
    await expect(page.locator("code").filter({ hasText: /^jn_r_/ })).toBeVisible();
    await page.getByRole("button", { name: "Já copiei" }).click();
    await page.getByRole("tab", { name: "Notificações" }).click();
    await expect(page.getByText("Push não configurado")).toBeVisible();
    await page.getByRole("tab", { name: "Diagnóstico" }).click();
    await expect(page.getByText("Fila de processamento")).toBeVisible();
    await expectNamedButtons(page);
  });

  test("no page overflows sideways even with wider fonts", async ({ page }) => {
    // Linux CI fonts are wider than Windows/macOS ones; a wide font here catches layouts that only fit by luck.
    for (const path of ["/", "/inbox", "/tasks", "/calendar", "/notes", "/memory", "/contacts", "/projects", "/assistant", "/settings"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await page.addStyleTag({ content: "* { font-family: Verdana, 'DejaVu Sans', sans-serif !important; letter-spacing: 0.03em !important; }" });
      const widths = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
      expect(widths[0], `${path} is wider than the screen`).toBeLessThanOrEqual(widths[1]!);
    }
  });

  test("quick capture creates a reminder", async ({ page }) => {
    const subject = `Lembrete E2E ${uid()}`;
    await page.getByRole("button", { name: /Captura rápida/ }).first().click();
    const dialog = page.getByRole("dialog", { name: "Captura rápida" });
    await dialog.getByRole("tab", { name: "Lembrete" }).click();
    await dialog.getByLabel("Assunto").fill(subject);
    await dialog.getByLabel("Data").fill("2027-01-15");
    await dialog.getByLabel("Hora").fill("09:30");
    await dialog.getByRole("button", { name: "Salvar" }).click();
    await expect(page.getByText("Lembrete agendado")).toBeVisible();
    await page.goto("/calendar");
    await expect(page.getByText(subject)).toBeVisible();
  });
});

test("manifest and service worker are served without private caching", async ({ request }) => {
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.ok()).toBeTruthy();
  const m = (await manifest.json()) as { display: string; icons: { purpose: string }[] };
  expect(m.display).toBe("standalone");
  expect(m.icons.some((i) => i.purpose === "maskable")).toBeTruthy();
  const sw = await request.get("/sw.js");
  expect(sw.headers()["cache-control"]).toContain("no-store");
  const body = await sw.text();
  expect(body).toContain('url.pathname.startsWith("/api/")');
  const api = await request.get("/api/v1/auth/me");
  expect(api.status()).toBe(401);
  expect(api.headers()["cache-control"]).toContain("no-store");
});
