import { Browser, BrowserContext, Locator, Page, expect, test } from "@playwright/test";

import { createClientId, type ClientCrypto } from "../src/clientId";
import { createServer } from "vite";
import type { CommunicationBatch, ProjectCommunicationPreview } from "../src/communicationsApi";

const BASE_URL = process.env.RESOURCEPLANNER_E2E_BASE_URL || "http://127.0.0.1:8765";
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

type Role =
  | "ADMIN"
  | "PROJECT_MANAGER"
  | "PROJECT_MANAGER_OTHER"
  | "COORDINATOR"
  | "TECHNICIAN";

const TEST_DOMAIN = "example.test";

function testEmail(localPart: string) {
  return `${localPart}${String.fromCharCode(64)}${TEST_DOMAIN}`;
}

function testPhone() {
  return ["450", "555", "0199"].join("-");
}

const DISPLAY_NAMES: Record<Role, string> = {
  ADMIN: "Administrateur E2E",
  PROJECT_MANAGER: "Chargé E2E",
  PROJECT_MANAGER_OTHER: "Chargé externe 826",
  COORDINATOR: "Coordonnateur E2E",
  TECHNICIAN: "Technicien Alice",
};

function addDays(value: Date, days: number) {
  const next = new Date(value);
  next.setDate(next.getDate() + days);
  return next;
}

function localIso(value: Date) {
  const adjusted = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return adjusted.toISOString().slice(0, 10);
}

function startOfWeek(value: Date) {
  const day = value.getDay();
  return addDays(value, -(day === 0 ? 6 : day - 1));
}

function acceptanceDates() {
  const today = new Date();
  const nextMonday = addDays(startOfWeek(today), 7);
  return {
    today: localIso(today),
    d1: localIso(nextMonday),
    d2: localIso(addDays(nextMonday, 1)),
    d3: localIso(addDays(nextMonday, 2)),
    d4: localIso(addDays(nextMonday, 3)),
    d5: localIso(addDays(nextMonday, 4)),
    d6: localIso(addDays(nextMonday, 5)),
  };
}

async function openAs(
  browser: Browser,
  role?: Role,
  options: { disableRandomUUID?: boolean } = {},
) {
  const context = await browser.newContext({
    baseURL: BASE_URL,
    locale: "fr-CA",
    extraHTTPHeaders: role ? { "X-E2E-Role": role } : { "X-E2E-Anonymous": "1" },
  });
  if (options.disableRandomUUID) {
    await context.addInitScript(() => {
      Object.defineProperty(globalThis.crypto, "randomUUID", {
        configurable: true,
        value: undefined,
      });
    });
  }
  const page = await context.newPage();
  await page.goto("/");
  if (role) await expect(page.locator(".sidebar-footer")).toContainText(DISPLAY_NAMES[role]);
  return { context, page };
}

async function closeContext(context: BrowserContext) {
  await context.close();
}

async function navigateMain(page: Page, label: string) {
  await page.locator(".main-nav").getByRole("button", { name: new RegExp(label, "i") }).click();
}

function labelled(scope: Locator, label: string, control: "select" | "input" | "textarea") {
  return scope.locator("label").filter({ hasText: label }).first().locator(control);
}

function periodSelect(scope: Locator, label: string) {
  return scope.locator("span", { hasText: label }).first().locator("..").locator("select");
}

function combobox(scope: Locator, label: string) {
  return scope.getByRole("combobox", { name: label, exact: true }).first();
}

async function chooseCombobox(
  scope: Locator,
  label: string,
  query: string,
  optionName: string,
) {
  const input = combobox(scope, label);
  await input.click();
  await input.fill(query);
  const listbox = scope.getByRole("listbox", { name: `${label} options`, exact: true }).first();
  const option = listbox.getByRole("option", { name: optionName, exact: false }).first();
  await expect(option).toBeVisible();
  await option.click();
  return input;
}

async function dragWithDataTransfer(page: Page, source: Locator, target: Locator) {
  const dataTransfer = await page.evaluateHandle(() => new DataTransfer());
  await source.dispatchEvent("dragstart", { dataTransfer });
  await target.dispatchEvent("dragenter", { dataTransfer });
  await target.dispatchEvent("dragover", { dataTransfer });
  await target.dispatchEvent("drop", { dataTransfer });
  await source.dispatchEvent("dragend", { dataTransfer });
  await dataTransfer.dispose();
}

async function erpRunState(page: Page, runId: string) {
  const response = await page.request.get(
    `/api/v1/integrations/acumatica/erp-sync/runs/${encodeURIComponent(runId)}`,
  );
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<{
    run_id: string;
    occurrence_id: string;
    status: string;
    phase: string;
  }>;
}

async function waitForErpRun(
  page: Page,
  runId: string,
  predicate: (run: { status: string; phase: string }) => boolean,
) {
  let current = await erpRunState(page, runId);
  await expect.poll(async () => {
    current = await erpRunState(page, runId);
    return predicate(current);
  }, { timeout: 15_000 }).toBeTruthy();
  return current;
}

async function selectOptionContaining(select: Locator, text: string) {
  const option = select.locator("option", { hasText: text }).first();
  await expect(option).toBeAttached();
  const value = await option.getAttribute("value");
  expect(value).not.toBeNull();
  await select.selectOption(value!);
}

function demandNumberFrom(text: string | null) {
  const match = String(text || "").match(/\b(DMO-[A-Za-z0-9-]+)\b/);
  expect(match, `Numéro de demande introuvable dans: ${text}`).not.toBeNull();
  return match![1];
}

async function createDemand(
  page: Page,
  input: {
    start: string;
    end: string;
    priority?: string;
    hours: string;
    activeDays: string;
    description: string;
    proposedResource?: string;
    workPackage?: string;
  },
) {
  await navigateMain(page, "Demandes");
  await expect(page.getByRole("heading", { name: "Demandes", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /Nouvelle demande/ }).click();
  const editor = page.locator(".demand-editor-form");
  await expect(editor.getByRole("heading", { name: "Nouvelle demande" })).toBeVisible();

  await chooseCombobox(editor, "Projet", "251", "P-251");
  await expect(editor.getByText("Recherche catalogue ERP", { exact: true })).toHaveCount(0);
  await chooseCombobox(editor, "Tâche ERP", "AUT", "210 — AUTOMATISATION E2E");
  if (input.workPackage) {
    await chooseCombobox(
      editor,
      "Plage moyen terme / WorkPackage",
      input.workPackage,
      input.workPackage,
    );
  }
  await labelled(editor, "Priorité", "select").selectOption(input.priority || "Normale");
  await labelled(editor, "Confirmation", "select").selectOption("Confirmée");
  await labelled(editor, "Début souhaité", "input").fill(input.start);
  await labelled(editor, "Fin souhaitée", "input").fill(input.end);
  await labelled(editor, "Heures estimées totales", "input").fill(input.hours);
  await labelled(editor, "Jours actifs souhaités", "input").fill(input.activeDays);
  await labelled(editor, "Description", "textarea").fill(input.description);
  if (input.proposedResource) {
    await chooseCombobox(
      editor,
      "Ressource proposée",
      input.proposedResource.toLocaleUpperCase("fr-CA"),
      input.proposedResource,
    );
  }
  return editor;
}

async function openDemandDetail(page: Page, demandNumber: string) {
  await navigateMain(page, "Demandes");
  const demandSubnav = page.locator(".demands-subnav");
  if (await demandSubnav.isVisible()) {
    const requestsButton = demandSubnav.getByRole("button", { name: "Demandes", exact: true });
    if (await requestsButton.count()) {
      await requestsButton.click();
    }
  }
  const card = page.locator(".demand-card").filter({ hasText: demandNumber }).first();
  await expect(card).toBeVisible();
  await card.click();
  await expect(page.locator(`.demand-detail-context[data-demand-number="${demandNumber}"]`)).toBeVisible();
}

async function workflowSelect(page: Page, demandNumber: string) {
  await openDemandDetail(page, demandNumber);
  const section = page.locator(".demand-detail-section").filter({ hasText: "Workflow et impact" }).first();
  const isOpen = await section.evaluate((node) => (node as HTMLDetailsElement).open);
  if (!isOpen) {
    await section.locator("summary").click();
  }
  await expect(section.locator(".workflow-detail-panel")).toBeVisible();
}

async function periodsSelect(page: Page, demandNumber: string) {
  await openDemandDetail(page, demandNumber);
  const section = page.locator(".demand-detail-section").filter({ hasText: "Périodes de travail" }).first();
  const isOpen = await section.evaluate((node) => (node as HTMLDetailsElement).open);
  if (!isOpen) {
    await section.locator("summary").click();
  }
  await expect(section.locator(".period-demand-summary")).toBeVisible();
}

test("client IDs use crypto.randomUUID when it is callable", () => {
  const nativeId = "11111111-1111-4111-8111-111111111111";
  const cryptoApi: ClientCrypto = {
    randomUUID: () => nativeId,
    getRandomValues: () => {
      throw new Error("getRandomValues should not be used when randomUUID is callable");
    },
  };

  expect(createClientId(cryptoApi)).toBe(nativeId);
});

test("client IDs fall back to crypto.getRandomValues when randomUUID is unavailable", () => {
  let calls = 0;
  const cryptoApi: ClientCrypto = {
    randomUUID: undefined,
    getRandomValues: (array) => {
      calls += 1;
      array.set(Array.from({ length: 16 }, (_, index) => index));
      return array;
    },
  };

  expect(createClientId(cryptoApi)).toBe("00010203-0405-4607-8809-0a0b0c0d0e0f");
  expect(calls).toBe(1);
});

test("#826 project manager creates on another manager's active project without scope escalation", async ({ browser }) => {
  const { d1 } = acceptanceDates();
  const requester = await openAs(browser, "PROJECT_MANAGER_OTHER");

  try {
    const mineBefore = await requester.page.request.get(
      "/api/v1/projects?scope=mine&active_only=true",
    );
    expect(mineBefore.ok(), await mineBefore.text()).toBeTruthy();
    expect(
      (await mineBefore.json() as Array<{ number: string }>).map((row) => row.number),
    ).not.toContain("P-251");

    const demandsBefore = await requester.page.request.get(
      "/api/v1/demands?scope=mine",
    );
    expect(demandsBefore.ok(), await demandsBefore.text()).toBeTruthy();
    expect(
      (await demandsBefore.json() as Array<{ project_number: string | null }>)
        .map((row) => row.project_number),
    ).not.toContain("P-251");

    const candidates = await requester.page.request.get(
      "/api/v1/demand-project-candidates",
    );
    expect(candidates.ok(), await candidates.text()).toBeTruthy();
    expect(
      (await candidates.json() as Array<{ number: string; active: boolean }>)
        .some((row) => row.number === "P-251" && row.active),
    ).toBeTruthy();

    const editor = await createDemand(requester.page, {
      start: d1,
      end: d1,
      hours: "8",
      activeDays: "1",
      description: "Demande inter-projet #826",
    });
    await expect(editor.getByLabel("Demandeur")).toHaveValue("Chargé externe 826");
    await editor.getByRole("button", { name: "Créer le brouillon" }).click();

    const notice = requester.page.locator(".demand-notice");
    await expect(notice).toContainText("créée en brouillon");
    const number = demandNumberFrom(await notice.textContent());

    const reread = await requester.page.request.get(
      `/api/v1/demands/${encodeURIComponent(number)}`,
    );
    expect(reread.ok(), await reread.text()).toBeTruthy();
    const demand = await reread.json() as {
      project_number: string | null;
      project_manager: string | null;
      requester: string | null;
      requester_user_id: string | null;
    };
    expect(demand.project_number).toBe("P-251");
    expect(demand.project_manager).toBe("Chargé E2E");
    expect(demand.requester).toBe("Chargé externe 826");
    expect(demand.requester_user_id).toBeTruthy();

    const mineAfter = await requester.page.request.get(
      "/api/v1/projects?scope=mine&active_only=true",
    );
    expect(mineAfter.ok(), await mineAfter.text()).toBeTruthy();
    expect(
      (await mineAfter.json() as Array<{ number: string }>).map((row) => row.number),
    ).not.toContain("P-251");

    const scopedDemandsAfter = await requester.page.request.get(
      "/api/v1/demands?scope=mine",
    );
    expect(scopedDemandsAfter.ok(), await scopedDemandsAfter.text()).toBeTruthy();
    const p251Drafts = (
      await scopedDemandsAfter.json() as Array<{
        number: string;
        project_number: string | null;
      }>
    ).filter((row) => row.project_number === "P-251");
    expect(p251Drafts.map((row) => row.number)).toEqual([number]);

    const primaryActions = requester.page.getByTestId("primary-demand-actions");
    await expect(primaryActions.getByRole("button", { name: "Soumettre" })).toBeVisible();
    await primaryActions.getByRole("button", { name: "Soumettre" }).click();
    await expect(requester.page.locator(".demand-editor-heading .eyebrow")).toContainText("Soumise");

    const scopedDemandsSubmitted = await requester.page.request.get(
      "/api/v1/demands?scope=mine",
    );
    expect(
      scopedDemandsSubmitted.ok(),
      await scopedDemandsSubmitted.text(),
    ).toBeTruthy();
    const p251Submitted = (
      await scopedDemandsSubmitted.json() as Array<{
        number: string;
        project_number: string | null;
        status: string;
      }>
    ).filter((row) => row.project_number === "P-251");
    expect(p251Submitted).toEqual([
      expect.objectContaining({ number, status: "Soumise" }),
    ]);
  } finally {
    await closeContext(requester.context);
  }
});

test("V2 local acceptance path runs through React, Chromium, FastAPI and SQLite", async ({ browser }) => {
  test.setTimeout(240_000);
  const { today, d1, d2, d3, d4, d5, d6 } = acceptanceDates();
  let demandNumber = "";
  let urgentNumber = "";

  await test.step("401 and role-guided shell are visible in React", async () => {
    const anonymous = await openAs(browser);
    await expect(anonymous.page.getByRole("heading", { name: "Connexion requise" })).toBeVisible();
    await expect(anonymous.page.getByText("session RessourcePlanner est absente ou expirée", { exact: false })).toBeVisible();
    await closeContext(anonymous.context);

    const admin = await openAs(browser, "ADMIN");
    await expect(admin.page.locator(".main-nav").getByText("Ressources", { exact: true })).toBeVisible();
    await expect(admin.page.locator(".main-nav").getByText("Utilisateurs", { exact: true })).toBeVisible();
    await expect(admin.page.locator(".main-nav").getByText("Configuration", { exact: true })).toBeVisible();

    await navigateMain(admin.page, "Configuration");
    await expect(admin.page.getByRole("heading", { name: "Configuration", level: 2 })).toBeVisible();
    const smtpForm = admin.page.locator(".smtp-form");
    await labelled(smtpForm, "Serveur SMTP", "input").fill("smtp.example.invalid");
    await labelled(smtpForm, "Port", "input").fill("587");
    await labelled(smtpForm, "Sécurité", "select").selectOption("STARTTLS");
    await labelled(smtpForm, "Courriel expéditeur", "input").fill(testEmail("planning"));
    await smtpForm.getByLabel("Envoi SMTP activé").check();
    await smtpForm.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(admin.page.locator(".configuration-notice")).toContainText("Configuration SMTP enregistrée");
    await smtpForm.getByRole("button", { name: "Tester la connexion enregistrée" }).click();
    await expect(admin.page.locator(".configuration-notice")).toContainText("Connexion SMTP réussie");

    await navigateMain(admin.page, "Utilisateurs");
    await expect(admin.page.getByRole("heading", { name: "Utilisateurs et rôles", level: 2 })).toBeVisible();
    const pendingErpRow = admin.page
      .locator(".erp-user-directory-table tbody tr")
      .filter({ hasText: "ERP-OIDC-PENDING" });
    await expect(pendingErpRow).toContainText("Actif");
    await expect(pendingErpRow).toContainText("TECHNICIAN");
    await expect(pendingErpRow).toContainText("En attente de première connexion");
    const appUserId = (await pendingErpRow.locator("td").nth(5).innerText()).trim();
    expect(appUserId).not.toBe("Non provisionné");

    const pendingAppUser = admin.page
      .locator(".user-admin-user-list > button")
      .filter({ hasText: "Utilisateur OIDC E2E" });
    await expect(pendingAppUser).toContainText("Compte · Actif");
    await expect(pendingAppUser).toContainText("OIDC · En attente de première connexion");
    await pendingAppUser.click();
    const pendingStatus = admin.page.getByTestId("app-user-identity-status");
    await expect(pendingStatus).toContainText("Compte");
    await expect(pendingStatus).toContainText("Actif");
    await expect(pendingStatus).toContainText("En attente de première connexion");
    await expect(pendingStatus).toContainText(appUserId);
    await expect(pendingStatus).toContainText("ERP-OIDC-PENDING");

    const linkResponse = await admin.context.request.get("/__e2e__/identity/link-pending");
    expect(linkResponse.ok()).toBeTruthy();
    const linkedIdentity = (await linkResponse.json()) as {
      app_user_id: string;
      erp_user_id: string;
      oidc_state: string;
    };
    expect(linkedIdentity.app_user_id).toBe(appUserId);
    expect(linkedIdentity.erp_user_id).toBe("ERP-OIDC-PENDING");
    expect(linkedIdentity.oidc_state).toBe("linked");

    await admin.page.reload();
    await navigateMain(admin.page, "Utilisateurs");
    const linkedErpRow = admin.page
      .locator(".erp-user-directory-table tbody tr")
      .filter({ hasText: "ERP-OIDC-PENDING" });
    await expect(linkedErpRow).toContainText(appUserId);
    await expect(linkedErpRow).toContainText("Lié");
    const linkedAppUser = admin.page
      .locator(".user-admin-user-list > button")
      .filter({ hasText: "Utilisateur OIDC E2E" });
    await expect(linkedAppUser).toContainText("Compte · Actif");
    await expect(linkedAppUser).toContainText("OIDC · Lié");
    await closeContext(admin.context);

    const projectManager = await openAs(browser, "PROJECT_MANAGER");
    await expect(projectManager.page.locator(".main-nav").getByText("Communications", { exact: true })).toHaveCount(0);
    await expect(projectManager.page.locator(".main-nav").getByText("Ressources", { exact: true })).toHaveCount(0);
    await expect(projectManager.page.locator(".main-nav").getByText("Utilisateurs", { exact: true })).toHaveCount(0);
    await expect(projectManager.page.locator(".main-nav").getByText("Configuration", { exact: true })).toHaveCount(0);
    await closeContext(projectManager.context);
  });

  await test.step("admin synchronizes active project tasks through React and FastAPI", async () => {
    const { context, page } = await openAs(browser, "ADMIN");
    await navigateMain(page, "Projets");
    await expect(page.getByRole("heading", { name: "Projets", level: 1 })).toBeVisible();

    const syncButton = page.getByRole("button", {
      name: "Synchroniser les tâches des projets actifs",
    });
    await expect(syncButton).toBeVisible();

    const launchResponsePromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname === "/api/v1/integrations/acumatica/projects/tasks/sync"
    ));
    await syncButton.click();
    const launchResponse = await launchResponsePromise;
    expect(launchResponse.status()).toBe(202);
    const launchedRun = await launchResponse.json() as { run_id: string; status: string };
    expect(launchedRun.run_id).toBeTruthy();
    expect(launchedRun.status).toBe("PENDING");

    const runningButton = page.getByRole("button", { name: "Synchronisation en cours…" });
    await expect(runningButton).toBeVisible();
    await expect(runningButton).toBeDisabled();
    const status = page.locator(".projects-sync-message");
    await expect(status).toContainText("Synchronisation en cours");
    await expect(status).toContainText("projets traités");

    const duplicateLaunch = await context.request.post(
      "/api/v1/integrations/acumatica/projects/tasks/sync",
    );
    expect(duplicateLaunch.status()).toBe(202);
    const duplicateRun = await duplicateLaunch.json() as { run_id: string };
    expect(duplicateRun.run_id).toBe(launchedRun.run_id);

    await page.reload();
    await navigateMain(page, "Projets");
    await expect(page.locator(".projects-sync-message")).toContainText("Synchronisation en cours");

    const currentRun = await context.request.get(
      "/api/v1/integrations/acumatica/projects/tasks/sync/current",
    );
    expect(currentRun.ok()).toBeTruthy();
    expect((await currentRun.json() as { run_id: string }).run_id).toBe(launchedRun.run_id);

    await expect(page.locator(".projects-sync-message").first()).toContainText(
      "Synchronisation complétée",
      { timeout: 10_000 },
    );
    await expect(page.locator(".projects-sync-message").first()).toContainText("1 synchronisés");
    await expect(page.locator(".projects-sync-message").first()).toContainText("1 tâches reçues");
    await expect(page.locator(".projects-sync-message").first()).toContainText("1 créées");
    await expect(page.locator(".projects-sync-message").first()).toContainText("1 requête(s) ERP");
    await expect(page.locator(".projects-sync-message").first()).toContainText("lignes ERP parcourues");

    const ordering = await context.request.get("/__e2e__/erp-sync/events");
    expect(ordering.ok()).toBeTruthy();
    expect((await ordering.json() as { events: string[] }).events).toEqual([
      "projects",
      "tasks",
    ]);
    await closeContext(context);
  });

  await test.step("project manager creates WorkPackage, demand, periods and selected alternative", async () => {
    const { context, page } = await openAs(browser, "PROJECT_MANAGER", { disableRandomUUID: true });

    const createIdempotencyKeys: string[] = [];
    const createPayloads: Array<Record<string, unknown>> = [];
    let failCreateOnce = true;
    const createRoute = "**/api/v1/work-packages**";
    await page.route(createRoute, async (route) => {
      const request = route.request();
      if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/work-packages") {
        createIdempotencyKeys.push(request.headers()["idempotency-key"] || "");
        createPayloads.push(request.postDataJSON() as Record<string, unknown>);
        if (failCreateOnce) {
          failCreateOnce = false;
          await route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({ detail: "E2E transient create failure" }),
          });
          return;
        }
      }
      await route.continue();
    });

    const taskCatalogRoute = "**/api/v1/task-catalog?**";
    await page.route(taskCatalogRoute, async (route) => {
      const response = await route.fetch();
      const rows = await response.json() as Array<Record<string, unknown>>;
      await route.fulfill({
        response,
        json: rows.map((row) => (
          row.code === "210"
            ? { ...row, resource_class_code: "PROGRAMMEUR" }
            : row
        )),
      });
    });

    await navigateMain(page, "Moyen terme");
    await page.getByRole("button", { name: /WorkPackage/ }).click();
    const workPackageDialog = page.getByRole("dialog", { name: "Créer un lot" });
    await labelled(workPackageDialog, "Projet", "select").selectOption("P-251");
    const workPackageTask = labelled(workPackageDialog, "Tâche ERP", "select");
    await expect(
      workPackageTask.locator("option", { hasText: "210 — AUTOMATISATION E2E" }),
    ).toBeAttached();
    await workPackageTask.selectOption({ label: "210 — AUTOMATISATION E2E" });
    const workPackageClass = labelled(workPackageDialog, "Classe de ressource", "select");
    await expect(workPackageClass).toHaveValue("PROGRAMMEUR");
    await expect(workPackageDialog).toContainText("Classe de la tâche ERP : Programmeur (PROGRAMMEUR)");
    await labelled(workPackageDialog, "Nom", "input").fill("Lot acceptation Playwright");
    await labelled(workPackageDialog, "Début", "input").fill(d1);
    await labelled(workPackageDialog, "Fin", "input").fill(d5);
    await labelled(workPackageDialog, "Heures prévues", "input").fill("40");
    await labelled(workPackageDialog, "Description", "textarea").fill("Parcours React V2 avec Chromium");
    const createButton = workPackageDialog.getByRole("button", { name: "Créer le WorkPackage" });
    await createButton.click();
    await expect.poll(() => createIdempotencyKeys.length).toBe(1);
    await expect(createButton).toBeEnabled();
    await createButton.click();
    await expect(workPackageDialog).toBeHidden();
    expect(createIdempotencyKeys).toHaveLength(2);
    expect(createIdempotencyKeys[0]).toBe(createIdempotencyKeys[1]);
    expect(createIdempotencyKeys[0]).toMatch(UUID_V4);
    expect(createPayloads[1].resource_class_code).toBe("PROGRAMMEUR");
    expect(createPayloads[1]).not.toHaveProperty("code");
    await page.unroute(createRoute);
    await page.unroute(taskCatalogRoute);
    await expect(page.getByText("Lot acceptation Playwright", { exact: true }).first()).toBeVisible();

    const mediumTermCapacity = page.locator(".mt-capacity-panel");
    await expect(mediumTermCapacity).toContainText("Charge / capacité · utilisation");
    await expect(mediumTermCapacity).not.toContainText("Charge inconnue");
    await expect(mediumTermCapacity).not.toContainText("Charge WorkPackage non disponible");

    const workPackageRow = page.locator(".mt-timeline-row").filter({ hasText: "Lot acceptation Playwright" });
    await expect(workPackageRow).toContainText("Classe de ressource : Programmeur (PROGRAMMEUR)");
    await expect(workPackageRow).toContainText("Classe WorkPackage différente de la tâche ERP");
    await workPackageRow.getByRole("button", { name: "Modifier / répartir" }).click();
    const loadEditor = page.getByRole("dialog", { name: "Modifier le lot" });
    await expect(loadEditor).toContainText("Répartition facultative");
    await expect(loadEditor).toContainText("Aucun intervalle explicite");
    await expect(loadEditor).toContainText("Solde automatique : 40 h");
    await expect(labelled(loadEditor, "Classe de ressource", "select")).toHaveValue("PROGRAMMEUR");
    const editTask = labelled(loadEditor, "Tâche ERP", "select");
    await editTask.selectOption({ label: "110 — INSTALLATION ÉLECTRIQUE E2E" });
    await expect(labelled(loadEditor, "Classe de ressource", "select")).toHaveValue("PROGRAMMEUR");
    await editTask.selectOption({ label: "210 — AUTOMATISATION E2E" });

    const updatePayloads: Array<Record<string, unknown>> = [];
    const updateRoute = /\/api\/v1\/work-packages\/[^/?]+$/;
    await page.route(updateRoute, async (route) => {
      const request = route.request();
      if (request.method() === "PATCH") {
        updatePayloads.push(request.postDataJSON() as Record<string, unknown>);
      }
      await route.continue();
    });

    await loadEditor.getByRole("button", { name: "+ Ajouter un intervalle" }).click();
    const explicitInterval = loadEditor.locator(".wp-weekly-row").first();
    await explicitInterval.locator('input[type="date"]').nth(0).fill(d1);
    await explicitInterval.locator('input[type="date"]').nth(1).fill(d5);
    await explicitInterval.locator('input[type="number"]').fill("10");
    await expect(loadEditor).toContainText("Charge explicite");
    await expect(loadEditor).toContainText("10 h");
    await expect(loadEditor).toContainText("Solde automatique : 30 h");

    await loadEditor.getByRole("button", { name: "Enregistrer le WorkPackage" }).click();
    await expect(loadEditor).toBeHidden();
    expect(updatePayloads).toHaveLength(1);
    expect(updatePayloads[0].expected_version).toBe(1);
    expect(updatePayloads[0].planned_hours).toBe(40);
    expect(updatePayloads[0].load_intervals).toEqual([
      {
        start_date: d1,
        end_date: d5,
        hours: 10,
      },
    ]);
    await page.unroute(updateRoute);
    await page.evaluate(() => {
      delete (globalThis.crypto as unknown as { randomUUID?: () => string }).randomUUID;
    });

    const refreshedWorkPackageRow = page.locator(".mt-timeline-row").filter({ hasText: "Lot acceptation Playwright" });
    await expect(refreshedWorkPackageRow).toBeVisible();
    await refreshedWorkPackageRow.getByRole("button", { name: "Modifier / répartir" }).click();
    const persistedLoadEditor = page.getByRole("dialog", { name: "Modifier le lot" });
    await expect(persistedLoadEditor.locator(".wp-weekly-row")).toHaveCount(1);
    await expect(persistedLoadEditor).toContainText("Charge explicite");
    await expect(persistedLoadEditor).toContainText("10 h");
    await expect(persistedLoadEditor).toContainText("Solde automatique : 30 h");
    await persistedLoadEditor.getByRole("button", { name: "Retour" }).click();
    await expect(persistedLoadEditor).toBeHidden();
    await expect(page.locator(".mt-task-strip").filter({ hasText: "210" })).toContainText("Budget");

    const mediumTermFilters = page.locator(".mt-filters");
    const portfolioProjectFilter = labelled(mediumTermFilters, "Projet", "select");
    await portfolioProjectFilter.selectOption("");
    await expect(portfolioProjectFilter).toHaveValue("");
    const portfolioProjectGroup = page.locator(".mt-project-strip").filter({ hasText: "P-251" }).first();
    await expect(portfolioProjectGroup).toContainText("P-251");
    await expect(portfolioProjectGroup).toContainText("Projet Playwright V2");

    const mediumTermTaskFilter = labelled(mediumTermFilters, "Tâche ERP", "select");
    await expect(
      mediumTermTaskFilter.locator("option", { hasText: "210 — AUTOMATISATION E2E" }),
    ).toBeAttached();
    await mediumTermTaskFilter.selectOption({ label: "210 — AUTOMATISATION E2E" });
    await expect(refreshedWorkPackageRow).toBeVisible();

    const mediumTermClassFilter = labelled(mediumTermFilters, "Classe de ressource", "select");
    await mediumTermClassFilter.selectOption("PROGRAMMEUR");
    await expect(mediumTermCapacity).toContainText("Programmeur");
    await expect(mediumTermCapacity).toContainText(/Disponible|Attention|Surchargé|Indisponible/);
    await expect(refreshedWorkPackageRow).toBeVisible();

    await portfolioProjectFilter.selectOption("P-251");
    await expect(portfolioProjectFilter).toHaveValue("P-251");

    const editor = await createDemand(page, {
      start: d1,
      end: d5,
      hours: "20",
      activeDays: "6",
      description: "Demande acceptation navigateur V2",
      proposedResource: "Alice",
      workPackage: "Lot acceptation Playwright",
    });
    await editor.getByRole("button", { name: "Créer le brouillon" }).click();
    await expect(page.locator(".error-panel")).toContainText("cible de 6 jours actifs dépasse les 5 dates");

    await labelled(editor, "Jours actifs souhaités", "input").fill("4");
    await editor.getByRole("button", { name: "Créer le brouillon" }).click();
    const createdNotice = page.locator(".demand-notice");
    await expect(createdNotice).toContainText("créée en brouillon");
    demandNumber = demandNumberFrom(await createdNotice.textContent());
    await expect(page.locator(".demand-editor-panel")).toContainText(demandNumber);

    await periodsSelect(page, demandNumber);
    await page.getByRole("button", { name: /Période cumulative/ }).click();
    await page.getByRole("button", { name: /Groupe alternatif/ }).click();

    const cumulative = page.locator(".period-card.cumulative").first();
    await labelled(cumulative, "Début", "input").fill(d1);
    await labelled(cumulative, "Fin", "input").fill(d3);
    await labelled(cumulative, "Heures totales", "input").fill("12");
    await expect(cumulative.getByText("Quantité effective", { exact: true })).toBeVisible();
    await expect(cumulative.getByText("Ressources simultanées", { exact: true })).toHaveCount(0);
    await labelled(cumulative, "Jours actifs souhaités", "input").fill("3");
    await labelled(cumulative, "Mode de confirmation", "select").selectOption("EXPLICIT");
    await labelled(cumulative, "Confirmation propre", "select").selectOption("Tentative");
    await labelled(cumulative, "Mode de ressource", "select").selectOption("EXPLICIT");
    const aliceResource = periodSelect(cumulative, "Ressource spécifique");
    await aliceResource.selectOption("R-ALICE");
    await expect(aliceResource).toHaveValue("R-ALICE");

    const alternatives = page.locator(".alternative-option");
    await expect(alternatives).toHaveCount(2);
    for (const [card, day, confirmation] of [
      [alternatives.nth(0).locator(".period-card"), d4, "Confirmée"],
      [alternatives.nth(1).locator(".period-card"), d6, "Tentative"],
    ] as const) {
      await labelled(card, "Début", "input").fill(day);
      await labelled(card, "Fin", "input").fill(day);
      await labelled(card, "Heures totales", "input").fill("8");
      await labelled(card, "Jours actifs souhaités", "input").fill("1");
      await labelled(card, "Mode de confirmation", "select").selectOption("EXPLICIT");
      await labelled(card, "Confirmation propre", "select").selectOption(confirmation);
      await labelled(card, "Mode de ressource", "select").selectOption("EXPLICIT");
      const bobResource = periodSelect(card, "Ressource spécifique");
      await bobResource.selectOption("R-BOB");
      await expect(bobResource).toHaveValue("R-BOB");
    }

    const rootPeriodId = (await cumulative.locator(".period-card-heading span").textContent())?.trim();
    expect(rootPeriodId).toBeTruthy();
    await page.getByRole("button", { name: /Période cumulative/ }).click();
    const linked = page.locator(".period-card.cumulative").nth(1);
    const linkedPeriodId = (await linked.locator(".period-card-heading span").textContent())?.trim();
    expect(linkedPeriodId).toBeTruthy();
    await labelled(linked, "Début", "input").fill(d6);
    await labelled(linked, "Fin", "input").fill(d6);
    await labelled(linked, "Heures totales", "input").fill("1");
    await labelled(linked, "Jours actifs souhaités", "input").fill("1");
    await labelled(linked, "Mode de ressource", "select").selectOption("SAME_AS_PERIOD");
    await periodSelect(linked, "Même ressource que").selectOption(rootPeriodId!);

    await page.getByRole("button", { name: "Enregistrer les périodes" }).click();
    await expect(page.locator(".demand-notice").filter({ hasText: "Périodes enregistrées." })).toHaveText("Périodes enregistrées.");
    await expect(linked).toContainText(`Même personne obligatoire que ${rootPeriodId}`);
    const persistedPeriods = await context.request.get(
      `/api/v1/demands/${encodeURIComponent(demandNumber)}/periods`,
    );
    expect(persistedPeriods.ok()).toBeTruthy();
    const persistedPeriodRows = await persistedPeriods.json() as Array<{
      period_id: string;
      proposed_resource_mode: string | null;
      same_as_period_id: string | null;
      resource_count_provenance: string | null;
    }>;
    const persistedLinked = persistedPeriodRows.find((row) => row.period_id === linkedPeriodId);
    expect(persistedLinked?.proposed_resource_mode).toBe("SAME_AS_PERIOD");
    expect(persistedLinked?.same_as_period_id).toBe(rootPeriodId);
    expect(persistedLinked?.resource_count_provenance).toBe("MASTER");

    await linked.getByRole("button", { name: "Retirer" }).click();
    await page.getByRole("button", { name: "Enregistrer les périodes" }).click();
    await expect(page.locator(".demand-notice").filter({ hasText: "Périodes enregistrées." })).toHaveText("Périodes enregistrées.");
    await alternatives.nth(0).getByRole("button", { name: "Retenir cette option" }).click();
    await expect(alternatives.nth(0).getByRole("button", { name: "Option retenue" })).toBeVisible();

    await labelled(editor, "Description / contexte de la demande", "textarea").fill(
      "Demande acceptation navigateur V2 modifiée avant soumission",
    );
    const headerActions = page.getByTestId("demand-header-actions");
    const submitButton = headerActions.getByRole("button", { name: "Soumettre", exact: true });
    await expect(submitButton).toBeDisabled();
    await expect(
      headerActions.getByText("Enregistre les modifications avant de poursuivre.", { exact: true }),
    ).toBeVisible();

    await editor.getByRole("button", { name: "Enregistrer les modifications" }).click();
    await expect(
      page.locator(".demand-notice").filter({ hasText: "Modification enregistrée." }),
    ).toBeVisible();
    await expect(submitButton).toBeEnabled();
    await submitButton.click();
    await expect(page.locator(".demand-notice").filter({ hasText: "soumise pour approbation" })).toContainText("soumise pour approbation");
    await expect(page.getByTestId("plan-delta-preview")).toBeVisible();

    await navigateMain(page, "Moyen terme");
    const demandGanttRows = page.locator(".mt-demand-timeline-row").filter({ hasText: demandNumber });
    await expect(demandGanttRows).toHaveCount(3);
    await expect(demandGanttRows.filter({ hasText: "Période cumulative" })).toHaveCount(1);
    await expect(demandGanttRows.filter({ hasText: "Alternative" })).toHaveCount(2);
    await expect(
      demandGanttRows.filter({ hasText: "Dépasse après le WorkPackage" }),
    ).toHaveCount(1);
    await demandGanttRows.first().getByRole("button", { name: new RegExp(demandNumber) }).first().click();
    await expect(
      page.getByRole("dialog", { name: `Détail de la demande ${demandNumber}` }),
    ).toBeVisible();
    await page.getByRole("dialog", { name: `Détail de la demande ${demandNumber}` })
      .getByRole("button", { name: "Fermer" })
      .click();
    await navigateMain(page, "Demandes");
    await workflowSelect(page, demandNumber);

    await expect(
      page.getByRole("button", { name: "Approuver", exact: true }),
    ).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Segments", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Urgence", exact: true })).toHaveCount(0);

    await closeContext(context);
  });

  await test.step("coordinator approves, sees generated segments and current plan", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    await navigateMain(page, "Demandes");
    await workflowSelect(page, demandNumber);
    await expect(page.getByTestId("plan-delta-preview")).toContainText("Plan actuel → plan proposé");
    await page.getByLabel(/Commentaire d’approbation/).fill("Acceptation initiale Playwright");
    await page.getByRole("button", { name: "Approuver", exact: true }).click();
    await expect(page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText("Demande approuvée");

    await page.getByRole("button", { name: "Segments", exact: true }).click();
    await page.locator(".segment-demand-card").filter({ hasText: demandNumber }).click();
    const segmentCards = page.locator(".segment-list .segment-card");
    await expect(segmentCards).toHaveCount(2);
    const cumulativeCard = segmentCards.filter({ hasText: d1 }).filter({ hasText: d3 }).first();
    const alternativeCard = segmentCards.filter({ hasText: d4 }).first();
    await expect(cumulativeCard).toContainText("12 h");
    await expect(cumulativeCard).toContainText("Tentative");
    await expect(cumulativeCard).toContainText("Cible 3 jour(s) actif(s)");
    await expect(alternativeCard).toContainText("8 h");
    await expect(alternativeCard).toContainText("Confirmée");

    const beforePlacementShifts = await page.request.get(
      `/api/v1/shifts?start=${d1}&end=${d5}`,
    );
    expect(beforePlacementShifts.ok(), await beforePlacementShifts.text()).toBeTruthy();
    expect(
      (await beforePlacementShifts.json() as Array<{ demand_number: string | null }>)
        .filter((row) => row.demand_number === demandNumber),
    ).toHaveLength(0);

    const planningActions = await page.request.get(
      `/api/v1/planning/actions?start=${d1}&end=${d5}&scope=global`,
    );
    expect(planningActions.ok(), await planningActions.text()).toBeTruthy();
    const assignments = (await planningActions.json() as Array<{
      kind: string;
      demand_number: string | null;
      segment_id: string | null;
      start_date: string;
      end_date: string;
      planned_hours: number;
    }>).filter((row) => row.kind === "ASSIGNMENT" && row.demand_number === demandNumber);
    expect(assignments).toHaveLength(2);

    const cumulativeAssignment = assignments.find(
      (row) => row.start_date === d1 && row.end_date === d3 && row.planned_hours === 12,
    );
    const alternativeAssignment = assignments.find(
      (row) => row.start_date === d4 && row.end_date === d4 && row.planned_hours === 8,
    );
    expect(cumulativeAssignment?.segment_id).toBeTruthy();
    expect(alternativeAssignment?.segment_id).toBeTruthy();

    for (const [assignment, resourceId] of [
      [cumulativeAssignment!, "R-ALICE"],
      [alternativeAssignment!, "R-BOB"],
    ] as const) {
      const assigned = await page.request.post(
        `/api/v1/segments/${encodeURIComponent(String(assignment.segment_id))}/assign`,
        { data: { resource_id: resourceId } },
      );
      expect(assigned.status(), await assigned.text()).toBe(200);
    }

    await navigateMain(page, "Planning opérationnel");
    await page.getByRole("button", { name: /Suivante/ }).click();
    await page.getByRole("button", { name: /^Filtres/ }).click();
    await page.getByLabel("Recherche").fill(demandNumber);
    await expect(page.locator(".shift-card")).toHaveCount(4);
    await expect(page.locator(".shift-card").filter({ hasText: "Tentative" }).first()).toBeVisible();
    await expect(page.locator(".shift-card").filter({ hasText: "Confirmée" }).first()).toBeVisible();

    const demandShift = page.locator(".shift-card").filter({ hasText: demandNumber }).first();
    await demandShift.locator(".shift-card-main").click();
    const shiftDialog = page.getByRole("dialog", { name: "Modifier le quart" });
    await shiftDialog.getByRole("button", { name: `demande ${demandNumber}` }).click();

    const planningDemandDialog = page.getByRole("dialog", {
      name: `Détail de la demande ${demandNumber}`,
    });
    await expect(planningDemandDialog).toBeVisible();
    await planningDemandDialog.getByRole("button", { name: "Ouvrir dans Demandes" }).click();

    await expect(planningDemandDialog).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Demandes", level: 1 })).toBeVisible();
    await expect(
      page.locator(`.demand-detail-context[data-demand-number="${demandNumber}"]`),
    ).toBeVisible();

    await closeContext(context);
  });

  await test.step("approved envelope change shows read-only delta before reapproval", async () => {
    const projectManager = await openAs(browser, "PROJECT_MANAGER");
    await navigateMain(projectManager.page, "Demandes");
    await periodsSelect(projectManager.page, demandNumber);
    const cumulative = projectManager.page.locator(".period-card.cumulative").first();
    await labelled(cumulative, "Heures totales", "input").fill("16");
    await projectManager.page.getByRole("button", { name: "Enregistrer les périodes" }).click();
    await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "doit être approuvée de nouveau" })).toContainText("doit être approuvée de nouveau");

    const firstAlternative = projectManager.page.locator(".alternative-option").nth(0);
    await firstAlternative.getByRole("button", { name: "Retenir cette option" }).click();
    await expect(firstAlternative.getByRole("button", { name: "Option retenue" })).toBeVisible();

    await workflowSelect(projectManager.page, demandNumber);
    await expect(projectManager.page.getByTestId("approval-state")).toContainText("CAPTURED");
    await expect(projectManager.page.getByTestId("envelope-decision")).toContainText(
      "Réapprobation requise",
    );
    await expect(projectManager.page.getByTestId("envelope-decision")).toContainText(
      "l’ancien plan reste la référence",
    );
    const delta = projectManager.page.getByTestId("plan-delta-preview");
    await expect(delta).toContainText("Plan actuel → plan proposé");
    await expect(delta.locator(".plan-delta-row").first()).toBeVisible();
    await closeContext(projectManager.context);

    const coordinator = await openAs(browser, "COORDINATOR");
    await navigateMain(coordinator.page, "Demandes");
    await workflowSelect(coordinator.page, demandNumber);
    await expect(coordinator.page.getByTestId("plan-delta-preview").locator(".plan-delta-row").first()).toBeVisible();
    await coordinator.page.getByLabel(/Commentaire d’approbation/).fill("Réapprobation après delta Playwright");
    await coordinator.page.getByRole("button", { name: "Approuver", exact: true }).click();
    await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText("Demande approuvée");
    await closeContext(coordinator.context);
  });

  await test.step("segment profile, active days and audit are editable through React", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    await navigateMain(page, "Demandes");
    await page.getByRole("button", { name: "Segments", exact: true }).click();
    await page.locator(".segment-demand-card").filter({ hasText: demandNumber }).click();
    const cumulativeCard = page.locator(".segment-list .segment-card").filter({ hasText: d1 }).filter({ hasText: d3 }).first();
    await expect(cumulativeCard).toContainText("16 h");
    await cumulativeCard.click();

    const dialog = page.getByRole("dialog", { name: "Modifier le segment" });
    await labelled(dialog, "Profil de charge", "select").selectOption("BELL");
    await labelled(dialog, "Description", "textarea").fill("Profil en cloche validé par Playwright");
    await dialog.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(dialog).toBeHidden();

    const refreshedCard = page.locator(".segment-list .segment-card").filter({ hasText: d1 }).filter({ hasText: d3 }).first();
    await expect(refreshedCard).toContainText("Charge en cloche");
    await expect(refreshedCard).toContainText("Cible 3 jour(s) actif(s)");
    await refreshedCard.click();
    const reopened = page.getByRole("dialog", { name: "Modifier le segment" });
    await expect(labelled(reopened, "Profil de charge", "select")).toHaveValue("BELL");
    await expect(reopened.getByLabel("Historique des changements")).toContainText("Coordonnateur E2E");

    let segmentPatchAttempts = 0;
    let acknowledgedPayload: Record<string, unknown> | null = null;
    await page.route("**/api/v1/segments/*", async (route) => {
      if (route.request().method() !== "PATCH") {
        await route.continue();
        return;
      }
      const payload = route.request().postDataJSON() as Record<string, unknown>;
      if (typeof payload.planned_hours !== "number") {
        await route.continue();
        return;
      }
      segmentPatchAttempts += 1;
      if (segmentPatchAttempts === 1) {
        await route.fulfill({
          status: 422,
          contentType: "application/json",
          body: JSON.stringify({
            error: {
              code: "segment_overallocation_choice_required",
              message: "Choix explicite requis.",
              context: {
                segment_id: "SEG-E2E-778",
                planned_hours: 14,
                current_planned_hours: 16,
                locked_hours: 18,
                current_locked_hours: 18,
                projected_locked_hours: 18,
                current_excess_hours: 0,
                excess_hours: 4,
              },
            },
          }),
        });
        return;
      }
      acknowledgedPayload = payload;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ planning_version: 778 }),
      });
    });

    await labelled(reopened, "Heures de base opérationnelles", "input").fill("14");
    await reopened.getByRole("button", { name: "Enregistrer", exact: true }).click();
    const segmentChoice = reopened.getByRole("alert");
    await expect(segmentChoice).toContainText("Base opérationnelle proposée : 14 h · besoin résultant après ajustements : 14 h");
    await expect(segmentChoice).toContainText("excédent : +4 h");
    await segmentChoice.getByRole("button", { name: /Conserver la dérogation/ }).click();
    await expect(reopened).toContainText("Dérogation de surallocation sélectionnée");
    await reopened.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(reopened).toBeHidden();
    expect(segmentPatchAttempts).toBe(2);
    expect(acknowledgedPayload?.allow_locked_overallocation).toBe(true);
    await page.unroute("**/api/v1/segments/*");

    await closeContext(context);
  });

  await test.step("editing a shift forces an explicit overallocation decision and keeps audit visible", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    await navigateMain(page, "Planning opérationnel");
    await page.getByRole("button", { name: /Suivante/ }).click();
    await page.getByRole("button", { name: /^Filtres/ }).click();
    await page.getByLabel("Recherche").fill(demandNumber);

    const bobRow = page.locator(".resource-row").filter({ hasText: "Bob" });
    await expect(bobRow).toBeVisible();
    await bobRow.getByRole("button", { name: /Modifier le quart P-251, 8 heures/ }).first().click();
    let dialog = page.getByRole("dialog", { name: "Modifier le quart" });
    await labelled(dialog, "Heures", "input").fill("10");
    await dialog.getByRole("button", { name: "Enregistrer les modifications" }).click();
    const choice = dialog.getByRole("alert");
    await expect(choice).toContainText("dépasse les heures prévues du segment");
    await choice.getByRole("button", { name: /Conserver la dérogation/ }).click();
    await expect(dialog).toBeHidden();

    const updatedBobRow = page.locator(".resource-row").filter({ hasText: "Bob" });
    await updatedBobRow.getByRole("button", { name: /Modifier le quart P-251, 10 heures/ }).first().click();
    dialog = page.getByRole("dialog", { name: "Modifier le quart" });
    await expect(dialog).toContainText("Surallocation manuelle active : +2 h");
    await expect(dialog.getByLabel("Historique des changements")).toContainText("Coordonnateur E2E");
    await dialog.getByRole("button", { name: "Fermer" }).first().click();

    await closeContext(context);
  });

  await test.step("communications use principal plus co-managers in To and resources in CC", async () => {
    const admin = await openAs(browser, "ADMIN");
    const contactsResponse = await admin.context.request.get(
      "/api/v1/business-contacts?active_only=true&user_backed_only=false",
    );
    expect(contactsResponse.ok()).toBeTruthy();
    const contacts = await contactsResponse.json() as Array<{
      id: string;
      display_name: string;
      email: string | null;
    }>;
    const coManager = contacts.find((row) => row.display_name === "Coordonnateur Démo");
    expect(coManager).toBeDefined();
    expect(coManager?.email).toBe(testEmail("coord"));

    const managersResponse = await admin.context.request.get(
      "/api/v1/projects/P-251/managers?scope=global",
    );
    expect(managersResponse.ok()).toBeTruthy();
    const managers = await managersResponse.json() as { co_managers_version: number };
    const addResponse = await admin.context.request.put(
      `/api/v1/projects/P-251/co-managers/${encodeURIComponent(coManager!.id)}`,
      {
        headers: { "Idempotency-Key": "e2e-611-co-manager" },
        data: { expected_version: managers.co_managers_version },
      },
    );
    expect(addResponse.ok()).toBeTruthy();
    await closeContext(admin.context);

    const { context, page } = await openAs(browser, "COORDINATOR");

    await openDemandDetail(page, demandNumber);
    const requestEditor = page.locator(".demand-editor-form");
    const managerPhoneOption = requestEditor.getByRole("checkbox", {
      name: "Include project manager's contact number",
    });
    const managerPhoneInput = requestEditor
      .locator("label")
      .filter({ hasText: "Include project manager's contact number" })
      .locator('input[type="tel"]');
    await expect(managerPhoneOption).not.toBeChecked();
    await expect(managerPhoneInput).toHaveValue("");
    await expect(managerPhoneInput).toBeDisabled();

    await navigateMain(page, "Communications");
    let holdPreview: (() => Promise<void>) | undefined;
    let authoritativePreview: ProjectCommunicationPreview | undefined;
    let lastSnapshot: string | undefined;
    let lastPreviewIdentity: { week_start: string; mode: string; snapshot_fingerprint: string; baseline_fingerprint: string | null; add_generator_cc: boolean; generator_identity_fingerprint: string | null } | undefined;
    await page.route("**/api/v1/communications/project-preview?**", async (route) => {
      const response = await route.fetch();
      const payload = await response.json() as {
        snapshot_fingerprint: string;
        week_start: string;
        mode: string;
        baseline_fingerprint: string | null;
        add_generator_cc: boolean;
        generator_identity_fingerprint: string | null;
        drafts?: Array<{
          project_id: string;
          to_recipients: Array<{ display_name: string; email: string | null }>;
        }>;
      };
      authoritativePreview = await response.json() as ProjectCommunicationPreview;
      lastSnapshot = payload.snapshot_fingerprint;
      lastPreviewIdentity = {
        week_start: payload.week_start,
        mode: payload.mode,
        snapshot_fingerprint: payload.snapshot_fingerprint,
        baseline_fingerprint: payload.baseline_fingerprint,
        add_generator_cc: payload.add_generator_cc,
        generator_identity_fingerprint: payload.generator_identity_fingerprint,
      };
      await holdPreview?.();
      const projectDraft = payload.drafts?.find((row) => row.project_id === "P-251");
      const managerRecipient = projectDraft?.to_recipients.find(
        (recipient) => recipient.email === testEmail("pm"),
      );
      if (managerRecipient && !managerRecipient.display_name.startsWith("12345 - ")) {
        managerRecipient.display_name = `12345 - ${managerRecipient.display_name}`;
      }
      await route.fulfill({
        response,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    });
    await expect(page.getByRole("heading", { name: "Communications de planification" })).toBeVisible();
    await expect(page.getByText("Destinataires gérés dans Utilisateurs")).toBeVisible();
    await expect(page.locator(".contact-row")).toHaveCount(0);

    const addGeneratorCc = page.getByRole("checkbox", {
      name: "M'ajouter en CC dans les communications",
    });
    await expect(addGeneratorCc).not.toBeChecked();
    await addGeneratorCc.check();
    await expect(addGeneratorCc).toBeChecked();
    await addGeneratorCc.uncheck();
    await expect(addGeneratorCc).not.toBeChecked();

    await page.getByLabel("Semaine du").fill(d1);
    const deltaPreviewButton = page.getByRole("button", {
      name: "Générer uniquement les modifications",
    });
    await expect(deltaPreviewButton).toBeDisabled();
    await expect(page.getByText("Aucune communication de référence n’existe encore pour cette semaine.")).toBeVisible();
    await page.getByRole("button", { name: "Générer la prévisualisation" }).click();

    const draft = page.locator(".draft-card").filter({ hasText: "Projet P-251" }).first();
    await expect(draft).toBeVisible();
    const inclusion = draft.getByRole("checkbox", { name: "Inclure le courriel du projet P-251" });
    await expect(inclusion).toBeChecked();
    await expect(page.locator(".preview-summary")).toContainText("courriel(s) sélectionné(s)");
    await inclusion.uncheck();
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeDisabled();
    await expect(page.locator(".communications-actions")).toContainText("Sélectionnez au moins un courriel");
    await expect(draft).toContainText("Exclu du lot");
    const generate = page.getByRole("button", { name: "Générer la prévisualisation" });
    const originalSnapshot = lastSnapshot;
    const originalIdentity = lastPreviewIdentity;
    expect(originalSnapshot).toBeTruthy();
    // Exercise the production reconciler with the actual server result, not a modified response.
    // A hypothetical unrelated local review must not be matched by list position.
    const serverPreview = authoritativePreview!;
    // Load the production pure function through Vite so its API module receives import.meta.env.
    const loader = await createServer({
      configFile: false,
      server: { middlewareMode: true, hmr: false },
      optimizeDeps: { noDiscovery: true, include: [] },
      appType: "custom",
    });
    let reconcilePreviewReview: typeof import("../src/CommunicationsPage").reconcilePreviewReview;
    try {
      ({ reconcilePreviewReview } = await loader.ssrLoadModule("/src/CommunicationsPage.tsx"));
    } finally {
      await loader.close();
    }
    const initialReview = reconcilePreviewReview({ preview: null, drafts: [] }, serverPreview);
    const messageKey = await draft.getAttribute("data-message-key");
    const localDraft = initialReview.drafts.find((row) => row.message_key === messageKey)!;
    expect(localDraft).toBeDefined();
    const editedReview = { ...localDraft, include: false, subject: "Révision locale distincte" };
    const unrelatedReview = { ...editedReview, message_key: "unrelated-local-review" };
    expect(reconcilePreviewReview({ preview: serverPreview, drafts: [unrelatedReview] }, serverPreview).drafts).toEqual(initialReview.drafts);
    const matchingReview = reconcilePreviewReview({ preview: serverPreview, drafts: [editedReview] }, serverPreview);
    expect(matchingReview.drafts.find((row) => row.message_key === localDraft.message_key)?.subject).toBe(editedReview.subject);
    expect(matchingReview.drafts.find((row) => row.message_key === localDraft.message_key)?.include).toBe(false);

    const controlledRefresh = async (edit: () => Promise<void>) => {
      let releasePreview!: () => void;
      let previewArrived!: () => void;
      const held = new Promise<void>((resolve) => { releasePreview = resolve; });
      const arrived = new Promise<void>((resolve) => { previewArrived = resolve; });
      holdPreview = async () => { previewArrived(); await held; };
      await generate.click();
      try {
        await arrived;
        expect(lastPreviewIdentity).toEqual(originalIdentity);
        await expect(generate).toBeDisabled();
        await edit();
      } finally {
        holdPreview = undefined;
        releasePreview();
      }
      // The generation owns busy until the replacement has been applied.
      await expect(generate).toBeEnabled();
    };
    await controlledRefresh(async () => {});
    await expect(inclusion).not.toBeChecked(); // Same snapshot after replacement: preserve the review.
    await controlledRefresh(async () => {
      await expect(inclusion).not.toBeChecked();
      await inclusion.check();
      await expect(inclusion).toBeChecked();
    });
    await expect(inclusion).toBeChecked();
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeEnabled();
    const originalSubject = await draft.locator(".draft-subject").inputValue();
    const originalBody = await draft.locator("textarea").inputValue();
    await controlledRefresh(async () => {
      await draft.locator(".draft-subject").fill("Révision pendant la génération");
      await draft.locator("textarea").fill(originalBody + "\nRévision pendant la génération");
      await inclusion.uncheck();
    });
    await expect(inclusion).not.toBeChecked();
    await expect(draft.locator(".draft-subject")).toHaveValue("Révision pendant la génération");
    await expect(draft.locator("textarea")).toHaveValue(originalBody + "\nRévision pendant la génération");
    await expect(draft.getByTestId("project-html-preview")).toHaveCount(0);
    await inclusion.check();
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeDisabled();
    await draft.getByRole("button", { name: "Actualiser l’aperçu HTML" }).click();
    await expect(draft.getByTestId("project-html-preview")).toContainText("Révision pendant la génération");
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeEnabled();
    await controlledRefresh(async () => {});
    await expect(draft.getByTestId("project-html-preview")).toContainText("Révision pendant la génération");
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeEnabled();
    // An HTML render owned by the old draft cannot become the replacement draft's current HTML.
    let releaseHtml!: () => void;
    let htmlArrived!: () => void;
    const heldHtml = new Promise<void>((resolve) => { releaseHtml = resolve; });
    const arrivedHtml = new Promise<void>((resolve) => { htmlArrived = resolve; });
    await page.route("**/api/v1/communications/project-preview-html", async (route) => {
      const response = await route.fetch();
      htmlArrived();
      await heldHtml;
      await route.fulfill({ response });
    });
    await draft.locator("textarea").fill(originalBody + "\nAncien rendu");
    await draft.getByRole("button", { name: "Actualiser l’aperçu HTML" }).click();
    const obsoleteHtml = page.waitForResponse((response) => response.url().endsWith("project-preview-html"));
    try {
      await arrivedHtml;
      await controlledRefresh(async () => {
        await draft.locator("textarea").fill(originalBody + "\nNouveau rendu");
      });
    } finally {
      releaseHtml();
    }
    await (await obsoleteHtml).finished();
    await page.unroute("**/api/v1/communications/project-preview-html");
    await expect(draft.getByTestId("project-html-preview")).toHaveCount(0);
    await expect(draft.locator("textarea")).toHaveValue(originalBody + "\nNouveau rendu");
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeDisabled();
    await draft.getByRole("button", { name: "Actualiser l’aperçu HTML" }).click();
    await expect(draft.getByTestId("project-html-preview")).toContainText("Nouveau rendu");
    await expect(draft.getByTestId("project-html-preview")).not.toContainText("Ancien rendu");
    await draft.locator(".draft-subject").fill(originalSubject);
    await draft.locator("textarea").fill(originalBody);
    await expect(draft.locator(".draft-recipients")).toContainText(testEmail("pm"));
    await expect(draft.locator(".draft-recipients")).toContainText(testEmail("coord"));
    await expect(draft.locator(".draft-recipients")).toContainText(testEmail("alice"));
    await expect(draft.locator(".draft-recipients")).toContainText(testEmail("bob"));
    const recipientGroups = draft.locator(".draft-recipients > div");
    const toRecipientText = (await recipientGroups.nth(0).innerText()).toLocaleLowerCase();
    const ccRecipientText = (await recipientGroups.nth(1).innerText()).toLocaleLowerCase();
    for (const address of [testEmail("pm"), testEmail("coord")]) {
      expect(toRecipientText).toContain(address.toLocaleLowerCase());
      expect(ccRecipientText).not.toContain(address.toLocaleLowerCase());
    }
    expect(toRecipientText).not.toContain("12345 -");
    expect(toRecipientText).toContain("chargé de projet démo");
    await expect(draft.getByText("Courriel manquant")).toHaveCount(0);
    await expect(draft.locator("textarea")).toHaveValue(/Chargé de projet Démo/);
    await expect(draft.locator("textarea")).not.toHaveValue(new RegExp(testPhone()));

    await draft.locator(".draft-subject").fill("Révision sans ajout du générateur");
    await addGeneratorCc.check();
    await expect(draft).toHaveCount(0);
    await generate.click();
    await expect(generate).toBeEnabled();
    expect(lastPreviewIdentity?.add_generator_cc).toBe(true);
    expect(lastPreviewIdentity?.generator_identity_fingerprint).not.toBe(originalIdentity?.generator_identity_fingerprint);
    const generatorIdentity = lastPreviewIdentity!.generator_identity_fingerprint;
    // Isolate generator identity independently of the CC option using hypothetical prior local state.
    expect(reconcilePreviewReview({
      preview: { ...serverPreview, generator_identity_fingerprint: generatorIdentity },
      drafts: [editedReview],
    }, serverPreview).drafts).toEqual(initialReview.drafts);
    await expect(draft.locator(".draft-subject")).not.toHaveValue("Révision sans ajout du générateur");
    await addGeneratorCc.uncheck();
    await generate.click();
    await expect(generate).toBeEnabled();
    expect(lastPreviewIdentity).toEqual(originalIdentity);

    await draft.locator(".draft-subject").fill("Révision du snapshot précédent");
    const editorContext = await openAs(browser, "COORDINATOR");
    await openDemandDetail(editorContext.page, demandNumber);
    const optedInEditor = editorContext.page.locator(".demand-editor-form");
    const optedInCheckbox = optedInEditor.getByRole("checkbox", {
      name: "Include project manager's contact number",
    });
    const optedInPhone = optedInEditor
      .locator("label")
      .filter({ hasText: "Include project manager's contact number" })
      .locator('input[type="tel"]');
    await optedInCheckbox.check();
    await expect(optedInPhone).toBeEnabled();
    await optedInPhone.fill(testPhone());
    await optedInEditor.getByRole("button", { name: "Enregistrer les modifications" }).click();
    await expect(
      editorContext.page.locator(".demand-notice").filter({ hasText: "Modification enregistrée." }),
    ).toBeVisible();
    await closeContext(editorContext.context);

    await generate.click();
    await expect(generate).toBeEnabled();
    expect(lastSnapshot).not.toBe(originalSnapshot);
    await expect(draft.locator(".draft-subject")).not.toHaveValue("Révision du snapshot précédent");
    await expect(draft.locator("textarea")).toHaveValue(/Chargé de projet Démo/);
    await expect(draft.locator("textarea")).toHaveValue(new RegExp(testPhone()));
    await draft.locator(".draft-subject").fill("Confirmation E2E — P-251 — révisée");
    const generatedBody = await draft.locator("textarea").inputValue();
    const generatedLines = generatedBody.split("\n");
    const dateLine = generatedLines.find((line) =>
      /^(Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi|Dimanche) le /.test(line),
    );
    expect(dateLine).toBeTruthy();
    const structuredBody = generatedBody
      .replace("Chargé de projet Démo", "Chargé de projet Démo — révisé")
      + "\nTexte libre ajouté <équipe>."
      + "\n• Puce ajoutée par la coordonnatrice"
      + "\n<script>not-html-authority</script> & texte sécurisé";
    await draft.locator("textarea").fill(structuredBody);
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeDisabled();
    await draft.getByRole("button", { name: "Actualiser l’aperçu HTML" }).click();
    const htmlPreview = draft.getByTestId("project-html-preview");
    await expect(htmlPreview.locator("strong").first()).toContainText("P-251");
    await expect(htmlPreview.locator("strong u", { hasText: "Responsable projet" })).toBeVisible();
    await expect(htmlPreview.locator("strong u", { hasText: "Description" })).toBeVisible();
    await expect(htmlPreview.locator("strong u", { hasText: "Contact chantier" })).toBeVisible();
    await expect(htmlPreview.locator("strong u", { hasText: "Horaire" })).toBeVisible();
    await expect(htmlPreview.locator("strong", { hasText: dateLine! })).toBeVisible();
    await expect(htmlPreview.locator("li", { hasText: "Puce ajoutée par la coordonnatrice" })).toBeVisible();
    await expect(htmlPreview).toContainText("Texte libre ajouté <équipe>.");
    await expect(htmlPreview).toContainText(
      "<script>not-html-authority</script> & texte sécurisé",
    );
    await expect(htmlPreview.locator("script")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Préparer le lot" })).toBeEnabled();

    const prepareRequestPromise = page.waitForRequest((request) => (
      request.method() === "POST"
      && request.url().includes("/api/v1/communications/project-batches")
    ));
    await page.getByRole("button", { name: "Préparer le lot" }).click();
    const prepareRequest = await prepareRequestPromise;
    const preparePayload = prepareRequest.postDataJSON() as {
      mode: string;
      expected_baseline_fingerprint: string | null;
      reviews: Array<Record<string, unknown>>;
    };
    expect(preparePayload.mode).toBe("project_confirmation");
    expect(preparePayload.expected_baseline_fingerprint).toBeNull();
    expect(preparePayload.reviews.length).toBeGreaterThan(0);
    for (const review of preparePayload.reviews) {
      expect(Object.keys(review).sort()).toEqual([
        "body",
        "include",
        "message_key",
        "subject",
      ]);
    }
    await expect(page.locator(".communications-notice")).toContainText("Lot projet préparé");
    await expect(addGeneratorCc).not.toBeChecked();

    const batch = page.locator(".batch-row").first();
    await expect(batch).toContainText("Sujet : Confirmation E2E — P-251 — révisée");
    await expect(batch).toContainText(
      `To : ${testEmail("pm")}, ${testEmail("coord")}`,
    );
    await expect(batch).toContainText(testEmail("alice"));
    await expect(batch).toContainText(testEmail("bob"));

    await batch.getByRole("button", { name: "Approuver" }).click();
    await expect(page.locator(".communications-notice")).toContainText("Lot projet approuvé");
    page.once("dialog", (dialog) => dialog.accept());
    const automaticDownload = page.waitForEvent("download");
    await page.locator(".batch-row").first().getByRole("button", { name: "Créer brouillons M365" }).click();
    const createdDraftDownload = await automaticDownload;
    expect(createdDraftDownload.suggestedFilename()).toMatch(/\.eml$/);
    await expect(page.locator(".communications-notice")).toContainText("brouillon(s) M365 créé(s)");
    await expect(page.locator(".communications-notice")).toContainText("Copie téléchargée");

    const retryDownload = page.waitForEvent("download");
    await page.locator(".batch-row").first().getByRole("button", { name: "Télécharger brouillons" }).click();
    const retriedDraftDownload = await retryDownload;
    expect(retriedDraftDownload.suggestedFilename()).toBe(createdDraftDownload.suggestedFilename());
    await expect(page.locator(".communications-notice")).toContainText("sans recréer de brouillon M365");

    page.once("dialog", (dialog) => dialog.accept());
    await page.locator(".batch-row").first().getByRole("button", { name: "Envoyer par SMTP" }).click();
    await expect(page.locator(".communications-notice")).toContainText("Envoi SMTP complété");
    await expect(page.locator(".batch-row").first()).toContainText("COMMUNICATED");
    await expect(page.locator(".batch-row").first()).toContainText("SMTP : SENT");
    await expect(page.locator(".batch-row").first().getByRole("button", { name: "Envoyer par SMTP" })).toHaveCount(0);

    await generate.click();
    await expect(generate).toBeEnabled();
    const fullSubject = await draft.locator(".draft-subject").inputValue();
    await draft.locator(".draft-subject").fill("Révision seulement en confirmation");
    await expect(deltaPreviewButton).toBeEnabled();
    await deltaPreviewButton.click();
    await expect(page.locator(".preview-summary")).toContainText("Modification de planning");
    await expect(page.getByText(
      "Aucune modification depuis la dernière communication pour cette semaine.",
    )).toBeVisible();
    await expect(page.locator(".draft-card")).toHaveCount(0);

    await page.getByRole("button", { name: "Générer la prévisualisation" }).click();
    await expect(page.locator(".preview-summary")).toContainText("Confirmation par projet");
    await expect(page.locator(".draft-card").filter({ hasText: "Projet P-251" }).first()).toBeVisible();
    await expect(draft.locator(".draft-subject")).toHaveValue(fullSubject);

    // Advance an actual communicated baseline in the disposable fixture. The current snapshot is
    // unchanged between the two delta previews, but the reference snapshot is not.
    const baselineEditor = await openAs(browser, "COORDINATOR");
    await openDemandDetail(baselineEditor.page, demandNumber);
    const baselinePhone = baselineEditor.page.locator(".demand-editor-form label")
      .filter({ hasText: "Include project manager's contact number" }).locator('input[type="tel"]');
    await baselinePhone.fill(testPhone().replace("0199", "0198"));
    await baselineEditor.page.locator(".demand-editor-form").getByRole("button", { name: "Enregistrer les modifications" }).click();
    await expect(baselineEditor.page.locator(".demand-notice").filter({ hasText: "Modification enregistrée." })).toBeVisible();
    await generate.click();
    await expect(generate).toBeEnabled();
    const changedFull = authoritativePreview!;
    await draft.locator(".draft-subject").fill("Révision réservée au mode complet");
    await deltaPreviewButton.click();
    await expect(generate).toBeEnabled();
    const deltaBefore = authoritativePreview!;
    expect(deltaBefore.mode).toBe("project_planning_change");
    expect(deltaBefore.snapshot_fingerprint).toBe(changedFull.snapshot_fingerprint);
    await expect(draft.locator(".draft-subject")).not.toHaveValue("Révision réservée au mode complet");
    await draft.locator(".draft-subject").fill("Révision avant changement de référence");

    await navigateMain(baselineEditor.page, "Communications");
    await baselineEditor.page.getByLabel("Semaine du").fill(d1);
    await baselineEditor.page.getByRole("button", { name: "Générer la prévisualisation" }).click();
    await expect(baselineEditor.page.getByRole("button", { name: "Préparer le lot" })).toBeEnabled();
    await baselineEditor.page.getByRole("button", { name: "Préparer le lot" }).click();
    await expect(baselineEditor.page.locator(".communications-notice")).toContainText("Lot projet préparé");
    const referenceBatch = baselineEditor.page.locator(".batch-row").filter({ hasText: "PREPARED" }).first();
    await referenceBatch.getByRole("button", { name: "Approuver" }).click();
    await expect(baselineEditor.page.locator(".communications-notice")).toContainText("Lot projet approuvé");
    const approvedReference = baselineEditor.page.locator(".batch-row").filter({ hasText: "APPROVED" }).first();
    await approvedReference.getByRole("button", { name: "Confirmer communiqué" }).click();
    await expect(baselineEditor.page.locator(".communications-notice")).toContainText("Lot projet confirmé comme communiqué");
    await closeContext(baselineEditor.context);

    await deltaPreviewButton.click();
    await expect(generate).toBeEnabled();
    const deltaAfter = authoritativePreview!;
    expect(deltaAfter.snapshot_fingerprint).toBe(deltaBefore.snapshot_fingerprint);
    expect(deltaAfter.baseline_fingerprint).not.toBe(deltaBefore.baseline_fingerprint);
    await expect(page.locator(".draft-card")).toHaveCount(0);
    // Independently exercise the baseline predicate with real reference identities and a
    // hypothetical prior local review. This does not alter any server response.
    const deltaReview = reconcilePreviewReview({ preview: null, drafts: [] }, deltaBefore);
    const localDelta = { ...deltaReview.drafts[0], include: false, subject: "Révision ancienne référence" };
    expect(reconcilePreviewReview({
      preview: { ...deltaBefore, baseline_fingerprint: deltaAfter.baseline_fingerprint },
      drafts: [localDelta],
    }, deltaBefore).drafts).toEqual(deltaReview.drafts);
    await generate.click();
    await expect(generate).toBeEnabled();
    const currentFullSubject = await draft.locator(".draft-subject").inputValue();

    // A real old-week response must not replace the new week's review or end its generation.
    await expect(generate).toBeEnabled();
    await page.unroute("**/api/v1/communications/project-preview?**");
    const otherWeek = new Date(Date.parse(d1) + 7 * 86400000).toISOString().slice(0, 10);
    const gate = () => {
      let release!: () => void;
      let arrive!: () => void;
      const held = new Promise<void>((resolve) => { release = resolve; });
      const arrived = new Promise<void>((resolve) => { arrive = resolve; });
      return { release, arrive, held, arrived };
    };
    // Observe consumption (JSON parsing or fetch rejection) in the actual browser,
    // rather than treating delivery of network bytes as completion of the UI handler.
    // Two animation frames give the resulting React update a render opportunity.
    // No response, promise result, or application state is replaced.
    await page.evaluate(() => {
      const originalFetch = window.fetch;
      const observed = (week: string) => {
        requestAnimationFrame(() => requestAnimationFrame(() => {
          document.documentElement.setAttribute("data-preview-settled-week", week);
        }));
      };
      window.fetch = (...args) => {
        const pending = originalFetch(...args);
        const url = new URL(String(args[0]), location.href);
        if (url.pathname !== "/api/v1/communications/project-preview") return pending;
        const week = url.searchParams.get("week_start")!;
        void pending.then((response) => {
          const json = response.json.bind(response);
          response.json = () => {
            const parsed = json();
            void parsed.then(() => observed(week), () => observed(week));
            return parsed;
          };
        }, () => observed(week));
        return pending;
      };
    });
    const root = page.locator("html");
    const capture = async (response: { ok(): boolean; json(): Promise<unknown> }, week: string) => {
      expect(response.ok()).toBeTruthy();
      const payload = await response.json() as ProjectCommunicationPreview;
      expect(payload.week_start).toBe(week);
      expect(payload.mode).toBe("project_confirmation");
      expect(payload.drafts.every((row) => row.week_start === week)).toBeTruthy();
      console.log("Obsolete-week response", JSON.stringify({
        week, snapshot: payload.snapshot_fingerprint,
        drafts: payload.drafts.map(({ message_key, subject, content_fingerprint }) =>
          ({ message_key, subject, content_fingerprint })),
      }));
      return payload;
    };
    const assertReview = async (payload: ProjectCommunicationPreview) => {
      await expect(generate).toBeEnabled();
      await expect(page.getByLabel("Semaine du")).toHaveValue(payload.week_start);
      await expect(page.locator(".preview-summary")).toContainText("Confirmation par projet");
      await expect(page.locator(".preview-summary")).toContainText(`${payload.drafts.length} projet(s) à communiquer`);
      const cards = page.locator(".draft-card");
      await expect(cards).toHaveCount(payload.drafts.length);
      expect(await cards.evaluateAll((rows) => rows.map((row) => row.getAttribute("data-message-key"))))
        .toEqual(payload.drafts.map((row) => row.message_key));
      for (const [index, row] of payload.drafts.entries()) {
        const card = cards.nth(index);
        await expect(card.locator(".draft-subject")).toHaveValue(row.subject);
        await expect(card.locator("textarea")).toHaveValue(row.body);
        await expect(card.locator(".draft-include input")).toBeChecked();
      }
      if (payload.drafts.length === 0) {
        await expect(page.locator(".preview-card .communications-empty"))
          .toContainText("Aucun projet à communiquer pour cette version du planning.");
      }
      await expect(page.locator(".error-panel")).toHaveCount(0);
    };
    const assertPending = async () => {
      await expect(generate).toBeDisabled();
      await expect(page.locator(".preview-card .communications-empty")).toContainText("Aucune prévisualisation générée.");
      await expect(page.locator(".draft-card")).toHaveCount(0);
      await expect(page.locator(".preview-summary")).toHaveCount(0);
      await expect(page.locator(".error-panel")).toHaveCount(0);
    };
    const oldWeek = gate();
    const newWeek = gate();
    let oldPayload!: ProjectCommunicationPreview;
    let newPayload!: ProjectCommunicationPreview;
    await page.route("**/api/v1/communications/project-preview?**", async (route) => {
      const response = await route.fetch();
      const week = new URL(route.request().url()).searchParams.get("week_start");
      expect([d1, otherWeek]).toContain(week);
      const pending = week === d1 ? oldWeek : newWeek;
      if (week === d1) oldPayload = await capture(response, d1);
      else newPayload = await capture(response, otherWeek);
      pending.arrive();
      await pending.held;
      await route.fulfill({ response });
    });
    await generate.click();
    try {
      await oldWeek.arrived;
      await page.getByLabel("Semaine du").fill(otherWeek);
      await expect(page.locator(".preview-card .communications-empty")).toContainText("Aucune prévisualisation générée.");
      await generate.click();
      await newWeek.arrived;
      expect(oldPayload.drafts.length).toBeGreaterThan(0);
      expect(newPayload.snapshot_fingerprint).not.toBe(oldPayload.snapshot_fingerprint);
      expect(newPayload.drafts.map(({ message_key, subject, body }) => ({ message_key, subject, body })))
        .not.toEqual(oldPayload.drafts.map(({ message_key, subject, body }) => ({ message_key, subject, body })));
      await assertPending();
      await root.evaluate((element) => element.removeAttribute("data-preview-settled-week"));
      oldWeek.release();
      await expect(root).toHaveAttribute("data-preview-settled-week", d1);
      await assertPending();
    } finally {
      oldWeek.release();
      newWeek.release();
    }
    await expect(root).toHaveAttribute("data-preview-settled-week", otherWeek);
    await assertReview(newPayload);

    // A failed obsolete request must also leave the newer generation's ownership intact.
    await page.unroute("**/api/v1/communications/project-preview?**");
    const oldFailure = gate();
    const newerSuccess = gate();
    let returnPayload!: ProjectCommunicationPreview;
    await page.route("**/api/v1/communications/project-preview?**", async (route) => {
      const week = new URL(route.request().url()).searchParams.get("week_start");
      expect([d1, otherWeek]).toContain(week);
      if (week === otherWeek) {
        oldFailure.arrive();
        await oldFailure.held;
        await route.abort("failed");
      } else {
        const response = await route.fetch();
        returnPayload = await capture(response, d1);
        newerSuccess.arrive();
        await newerSuccess.held;
        await route.fulfill({ response });
      }
    });
    await generate.click();
    try {
      await oldFailure.arrived;
      await page.getByLabel("Semaine du").fill(d1);
      await generate.click();
      await newerSuccess.arrived;
      await assertPending();
      await root.evaluate((element) => element.removeAttribute("data-preview-settled-week"));
      oldFailure.release();
      await expect(root).toHaveAttribute("data-preview-settled-week", otherWeek);
      await assertPending();
    } finally {
      oldFailure.release();
      newerSuccess.release();
    }
    await expect(root).toHaveAttribute("data-preview-settled-week", d1);
    await assertReview(returnPayload);
    expect(returnPayload.snapshot_fingerprint).toBe(oldPayload.snapshot_fingerprint);
    await expect(draft.locator(".draft-subject")).toHaveValue(currentFullSubject);
    await closeContext(context);
  });

  await test.step("preparation and batch reloads retain originating week and submitted review ownership", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    const origin = localIso(addDays(new Date(d1 + "T12:00:00"), 35));
    const later = localIso(addDays(new Date(d1 + "T12:00:00"), 42));
    const seeded = await page.request.post("/api/v1/quick-shifts", {
      data: { project_number: "P-251", technician: "Alice", day: origin, hours: 1 },
    });
    expect(seeded.status(), await seeded.text()).toBe(201);
    const listUrl = (week: string) => `/api/v1/communications/project-batches?week_start=${week}`;
    const list = async (week: string): Promise<CommunicationBatch[]> => {
      const response = await page.request.get(listUrl(week));
      expect(response.ok()).toBeTruthy();
      const rows = await response.json() as CommunicationBatch[];
      expect(rows.every((row) => row.week_start === week)).toBeTruthy();
      return rows;
    };
    expect(await list(origin)).toEqual([]);
    expect(await list(later)).toEqual([]);
    await navigateMain(page, "Communications");
    const week = page.getByLabel("Semaine du");
    const generate = page.getByRole("button", { name: "Générer la prévisualisation" });
    const prepare = page.getByRole("button", { name: "Préparer le lot" });
    const cards = page.locator(".draft-card");
    const draft = cards.filter({ hasText: "Projet P-251" });
    const subject = draft.locator(".draft-subject");
    const body = draft.locator("textarea");
    const inclusion = draft.locator(".draft-include input");
    const batches = page.locator(".batch-row");
    const error = page.locator(".error-panel");
    const notice = page.locator(".communications-notice");
    // Observe actual JSON consumption (including error payloads), then a render opportunity.
    // The observer never replaces a response or an application promise result.
    await page.evaluate(() => {
      const original = window.fetch;
      let sequence = 0;
      window.fetch = (...args) => {
        const pending = original(...args);
        const url = new URL(String(args[0]), location.href);
        if (!url.pathname.startsWith("/api/v1/communications/project-batches")) return pending;
        const id = ++sequence;
        const root = document.documentElement;
        root.setAttribute(`data-batch-request-${id}`, `${args[1]?.method ?? "GET"}:${url.pathname}${url.search}`);
        const settled = () => requestAnimationFrame(() => requestAnimationFrame(() => {
          root.setAttribute(`data-batch-settled-${id}`, "true");
        }));
        void pending.then((response) => {
          const json = response.json.bind(response);
          response.json = () => {
            const parsed = json();
            void parsed.then(settled, settled);
            return parsed;
          };
        }, settled);
        return pending;
      };
    });
    const holdResponse = async (pattern: string, status: number, abortDelivery = false) => {
      let arrive!: () => void;
      let release!: () => void;
      const arrived = new Promise<void>((resolve) => { arrive = resolve; });
      const held = new Promise<void>((resolve) => { release = resolve; });
      let payload: unknown;
      let requestId: string | undefined;
      await page.route(pattern, async (route) => {
        try {
          const url = new URL(route.request().url());
          const key = `${route.request().method()}:${url.pathname}${url.search}`;
          requestId = await page.locator("html").evaluate((node, value) =>
            Array.from(node.attributes).reverse().find((attr) =>
              attr.name.startsWith("data-batch-request-") && attr.value === value
            )?.name.slice("data-batch-request-".length), key);
          expect(requestId).toBeDefined();
          const response = await route.fetch();
          expect(response.status()).toBe(status);
          payload = await response.json();
          arrive();
          await held;
          if (abortDelivery) await route.abort("failed");
          else await route.fulfill({ response });
        } finally {
          arrive();
        }
      }, { times: 1 });
      return { arrived, release, payload: () => payload, requestId: () => requestId };
    };
    const releaseAndObserve = async (gate: { release(): void; requestId(): string | undefined }) => {
      const id = gate.requestId();
      expect(id).toBeDefined();
      gate.release();
      await expect(page.locator("html")).toHaveAttribute(`data-batch-settled-${id}`, "true");
    };
    const selectWeek = async (date: string) => {
      const response = page.waitForResponse((row) => row.url().endsWith(listUrl(date)));
      await week.fill(date);
      const actual = await response;
      expect(actual.ok()).toBeTruthy();
      return await actual.json() as CommunicationBatch[];
    };
    const generateReview = async (text: string) => {
      await generate.click();
      await expect(prepare).toBeEnabled();
      await expect(draft).toHaveCount(1);
      await subject.fill(text);
    };
    const assertLocked = async (text: string, submittedBody: string) => {
      await expect(subject).toHaveValue(text);
      await expect(body).toHaveValue(submittedBody);
      await expect(inclusion).toBeChecked();
      await expect(subject).toBeDisabled();
      await expect(body).toBeDisabled();
      await expect(inclusion).toBeDisabled();
      await expect(week).toBeEnabled();
      await expect(generate).toBeDisabled();
    };
    const assertUncontaminated = async (date: string, count: number) => {
      await expect(week).toHaveValue(date);
      await expect(batches).toHaveCount(count);
      await expect(cards).toHaveCount(0);
      await expect(notice).toHaveCount(0);
      await expect(error).toHaveCount(0);
    };
    const postPattern = "**/api/v1/communications/project-batches";
    const firstSubject = "R1b review submitted";
    try {
      expect(await selectWeek(origin)).toEqual([]);
      await generateReview(firstSubject);
      const submittedBody = await body.inputValue();
      const prepared = await holdResponse(postPattern, 201);
      await prepare.click();
      try {
        await prepared.arrived;
        const saved = prepared.payload() as CommunicationBatch;
        expect(saved.week_start).toBe(origin);
        expect(saved.messages[0].subject).toBe(firstSubject);
        expect(saved.messages[0].body).toBe(submittedBody);
        await assertLocked(firstSubject, submittedBody);
        expect(await selectWeek(later)).toEqual([]);
        await assertUncontaminated(later, 0);
        await expect(generate).toBeDisabled();
        await releaseAndObserve(prepared);
        await expect(generate).toBeEnabled();
        await assertUncontaminated(later, 0);
        await expect(page.getByRole("button", { name: "Approuver" })).toHaveCount(0);
        expect((await list(origin)).map((row) => row.id)).toContain(saved.id);
        expect((await selectWeek(origin)).map((row) => row.id)).toContain(saved.id);
        await expect(batches).toContainText(firstSubject);
        await expect(page.getByRole("button", { name: "Approuver" })).toBeEnabled();
      } finally {
        prepared.release();
      }

      // A genuine duplicate response is a real backend rejection, not fabricated success.
      const failedSubject = "R1b rejected review retained";
      await generateReview(failedSubject);
      const failedBody = await body.inputValue();
      const rejected = await holdResponse(postPattern, 409);
      await prepare.click();
      try {
        await rejected.arrived;
        expect(rejected.payload()).toMatchObject({ error: { code: "project_communication_batch_duplicate" } });
        await assertLocked(failedSubject, failedBody);
        await releaseAndObserve(rejected);
        await expect(error).toContainText("Un lot projet existe déjà");
        await expect(subject).toBeEnabled();
        await expect(body).toBeEnabled();
        await expect(inclusion).toBeEnabled();
        await expect(subject).toHaveValue(failedSubject);
        await expect(body).toHaveValue(failedBody);
        await expect(inclusion).toBeChecked();
        await subject.fill("R1b editable after rejection");
        await expect(subject).toHaveValue("R1b editable after rejection");
      } finally {
        rejected.release();
      }

      const obsoleteFailure = await holdResponse(postPattern, 409);
      await prepare.click();
      try {
        await obsoleteFailure.arrived;
        expect(await selectWeek(later)).toEqual([]);
        await assertUncontaminated(later, 0);
        const returned = await selectWeek(origin);
        await expect(batches).toContainText(firstSubject);
        await expect(generate).toBeDisabled();
        await releaseAndObserve(obsoleteFailure);
        await expect(generate).toBeEnabled();
        await assertUncontaminated(origin, returned.length);
      } finally {
        obsoleteFailure.release();
      }

      // Shared batch-action caller: the actual cancellation commits, but its response
      // cannot repopulate a different selected week's list or publish a stale notice.
      const persisted = (await list(origin))[0];
      const cancelled = await holdResponse(`**/project-batches/${persisted.id}/cancel`, 200);
      await batches.getByRole("button", { name: "Annuler", exact: true }).click();
      try {
        await cancelled.arrived;
        expect((cancelled.payload() as CommunicationBatch).status).toBe("CANCELLED");
        expect(await selectWeek(later)).toEqual([]);
        await releaseAndObserve(cancelled);
        await expect(generate).toBeEnabled();
        await assertUncontaminated(later, 0);
      } finally {
        cancelled.release();
      }

      // Hold the earlier list captured on returning to the same week, then let a
      // new preparation and its fresh reload finish before releasing that stale list.
      const oldList = await holdResponse(`**${listUrl(origin)}`, 200);
      await week.fill(origin);
      try {
        await oldList.arrived;
        expect((oldList.payload() as CommunicationBatch[]).map((row) => row.status)).toEqual(["CANCELLED"]);
        await generateReview("R1b same-week replacement");
        await prepare.click();
        await expect(notice).toContainText("Lot projet préparé");
        await expect(generate).toBeEnabled();
        const latest = await list(origin);
        expect(latest.map((row) => row.status).sort()).toEqual(["CANCELLED", "PREPARED"]);
        await expect(batches).toHaveCount(latest.length);
        await expect(batches.filter({ hasText: "R1b same-week replacement" })).toContainText("PREPARED");
        await releaseAndObserve(oldList);
        await expect(batches).toHaveCount(latest.length);
        await expect(batches.filter({ hasText: "R1b same-week replacement" })).toContainText("PREPARED");
      } finally {
        oldList.release();
      }

      // Return to the originating week before the persisted preparation response
      // arrives: the current selection may refresh, but the old action cannot own
      // a notice or the returned review.
      const latestPrepared = (await list(origin)).find((row) => row.status === "PREPARED")!;
      const cancelForReturn = await page.request.post(
        `/api/v1/communications/project-batches/${latestPrepared.id}/cancel`,
      );
      expect(cancelForReturn.ok(), await cancelForReturn.text()).toBeTruthy();
      await generateReview("R1b preparation after week return");
      const returningPreparation = await holdResponse(postPattern, 201);
      await prepare.click();
      try {
        await returningPreparation.arrived;
        const saved = returningPreparation.payload() as CommunicationBatch;
        expect(saved.week_start).toBe(origin);
        expect(await selectWeek(later)).toEqual([]);
        const returned = await selectWeek(origin);
        expect(returned.map((row) => row.id)).toContain(saved.id);
        await expect(batches.filter({ hasText: "R1b preparation after week return" })).toContainText("PREPARED");
        await expect(generate).toBeDisabled();
        const freshReload = page.waitForResponse((row) => row.url().endsWith(listUrl(origin)));
        await releaseAndObserve(returningPreparation);
        expect((await (await freshReload).json() as CommunicationBatch[]).map((row) => row.id)).toContain(saved.id);
        await expect(generate).toBeEnabled();
        await assertUncontaminated(origin, returned.length);
        await expect(batches.filter({ hasText: "R1b preparation after week return" })).toContainText("PREPARED");
      } finally {
        returningPreparation.release();
      }

      // A stale list can also arrive after navigating away and back to the same date.
      expect(await selectWeek(later)).toEqual([]);
      const returningList = await holdResponse(`**${listUrl(origin)}`, 200);
      await week.fill(origin);
      try {
        await returningList.arrived;
        expect(await selectWeek(later)).toEqual([]);
        const current = (await list(origin)).find((row) => row.status === "PREPARED")!;
        const cancelledByAnotherContext = await page.request.post(
          `/api/v1/communications/project-batches/${current.id}/cancel`,
        );
        expect(cancelledByAnotherContext.ok(), await cancelledByAnotherContext.text()).toBeTruthy();
        const rows = await selectWeek(origin);
        expect(rows.every((row) => row.status === "CANCELLED")).toBeTruthy();
        await expect(batches.filter({ hasText: "CANCELLED" })).toHaveCount(rows.length);
        await releaseAndObserve(returningList);
        await expect(batches.filter({ hasText: "CANCELLED" })).toHaveCount(rows.length);
        await expect(page.getByRole("button", { name: "Approuver" })).toHaveCount(0);
      } finally {
        returningList.release();
      }
      // A discarded list's network failure must not overwrite the current list or its errors.
      expect(await selectWeek(later)).toEqual([]);
      const obsoleteListFailure = await holdResponse(`**${listUrl(origin)}`, 200, true);
      await week.fill(origin);
      try {
        await obsoleteListFailure.arrived;
        expect(await selectWeek(later)).toEqual([]);
        await releaseAndObserve(obsoleteListFailure);
        await assertUncontaminated(later, 0);
      } finally {
        obsoleteListFailure.release();
      }
      console.log("R1b preparation ownership verified", origin, later);
    } finally {
      await closeContext(context);
    }
  });

  await test.step("canonical communication weeks preserve calendar selection and reconcile a late commit", async () => {
    const context = await browser.newContext({
      baseURL: BASE_URL, locale: "fr-CA", timezoneId: "America/Toronto",
      extraHTTPHeaders: { "X-E2E-Role": "COORDINATOR" },
    });
    const page = await context.newPage();
    const endpoint = "/api/v1/communications/project-batches";
    const listUrl = (date: string) => endpoint + "?week_start=" + date;
    const requests: { method: string; path: string }[] = [];
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.startsWith(endpoint)) requests.push({ method: request.method(), path: url.pathname + url.search });
    });
    const count = (method: string, path: string) => requests.filter((row) => row.method === method && row.path === path).length;
    const persisted = async (date: string): Promise<CommunicationBatch[]> => {
      const response = await page.request.get(listUrl(date));
      expect(response.ok(), await response.text()).toBeTruthy();
      return await response.json();
    };
    let year = new Date().getFullYear() + 2;
    // Pick a week that genuinely spans the year boundary.
    while (new Date(year, 0, 1, 12).getDay() === 1) year += 1;
    const boundary = startOfWeek(new Date(year, 0, 1, 12));
    const firstSunday = (month: number) => {
      const first = new Date(year, month, 1, 12);
      return addDays(first, (7 - first.getDay()) % 7);
    };
    const spring = startOfWeek(addDays(firstSunday(2), 7));
    const fall = startOfWeek(firstSunday(10));
    const date = (monday: Date, offset = 0) => localIso(addDays(monday, offset));
    const origins = [boundary, spring, fall, addDays(fall, 14)];
    try {
      for (const monday of origins) {
        const seed = await page.request.post("/api/v1/quick-shifts", {
          data: { project_number: "P-251", technician: "Alice", day: date(monday), hours: 1 },
        });
        expect(seed.status(), await seed.text()).toBe(201);
        expect(await persisted(date(monday))).toEqual([]);
      }
      await page.goto("/");
      await navigateMain(page, "Communications");
      const week = page.getByLabel("Semaine du");
      const generate = page.getByRole("button", { name: "Générer la prévisualisation" });
      const prepare = page.getByRole("button", { name: "Préparer le lot" });
      const rows = page.locator(".batch-row");
      const notice = page.locator(".communications-notice");
      const error = page.locator(".error-panel");
      const select = async (monday: Date, offset: number) => {
        const target = date(monday, offset);
        const response = page.waitForResponse((row) => row.url().endsWith(listUrl(date(monday))));
        await week.fill(target);
        const actual = await response;
        expect(actual.ok()).toBeTruthy();
        const result = await actual.json() as CommunicationBatch[];
        expect(result.every((row) => row.week_start === date(monday))).toBeTruthy();
        await expect(week).toHaveValue(target);
        await expect(rows).toHaveCount(result.length);
        return result;
      };
      const review = async (monday: Date, text: string) => {
        const response = page.waitForResponse((row) => row.url().includes("/project-preview?"));
        await generate.click();
        const actual = await response;
        expect(actual.ok()).toBeTruthy();
        const preview = await actual.json() as ProjectCommunicationPreview;
        expect(preview.week_start).toBe(date(monday));
        expect(preview.drafts.map((draft) => draft.project_number)).toContain("P-251");
        await expect(prepare).toBeEnabled();
        await page.locator(".draft-card").filter({ hasText: "Projet P-251" }).locator(".draft-subject").fill(text);
      };
      const post = async (path: string, button: Locator, status: number) => {
        const before = count("POST", path);
        const pending = page.waitForResponse((row) => row.url().endsWith(path) && row.request().method() === "POST");
        await expect(button).toBeEnabled();
        await button.click();
        const actual = await pending;
        expect(actual.status(), await actual.text()).toBe(status);
        await expect(generate).toBeEnabled();
        expect(count("POST", path)).toBe(before + 1);
        return await actual.json() as CommunicationBatch;
      };

      // Genuine Tuesday preview/preparation, Wednesday approval, and Sunday mark.
      await select(boundary, 1);
      await review(boundary, "Canonical boundary preparation");
      const first = await post(endpoint, prepare, 201);
      expect(first.week_start).toBe(date(boundary));
      expect((await select(boundary, 2)).map((row) => row.id)).toEqual([first.id]);
      const approve = await post(endpoint + "/" + first.id + "/approve", rows.getByRole("button", { name: "Approuver", exact: true }), 200);
      expect(approve.status).toBe("APPROVED");
      await select(boundary, 6);
      const marked = await post(endpoint + "/" + first.id + "/mark-communicated", rows.getByRole("button", { name: "Confirmer communiqué" }), 200);
      expect(marked.status).toBe("COMMUNICATED");
      expect((await persisted(date(boundary, 6))).map((row) => [row.id, row.status])).toEqual([[first.id, "COMMUNICATED"]]);

      // Shared action eligibility and confirmed fake providers across a DST-season week.
      await select(spring, 6);
      await review(spring, "Canonical provider preparation");
      const second = await post(endpoint, prepare, 201);
      await select(spring, 3);
      await post(endpoint + "/" + second.id + "/approve", rows.getByRole("button", { name: "Approuver", exact: true }), 200);
      const graph = endpoint + "/" + second.id + "/create-drafts";
      const smtp = endpoint + "/" + second.id + "/send-smtp";
      const download = endpoint + "/" + second.id + "/draft-download";
      for (const [name, path] of [["Créer brouillons M365", graph], ["Envoyer par SMTP", smtp]]) {
        const before = count("POST", path);
        page.once("dialog", (dialog) => dialog.dismiss());
        await rows.getByRole("button", { name }).click();
        expect(count("POST", path)).toBe(before);
      }
      page.once("dialog", (dialog) => dialog.accept());
      const automatic = page.waitForEvent("download");
      const created = await post(graph, rows.getByRole("button", { name: "Créer brouillons M365" }), 200);
      const file = await automatic;
      expect(created.drafts_created_count).toBeGreaterThan(0);
      await select(spring, 4);
      const downloads = count("GET", download);
      const retry = page.waitForEvent("download");
      await rows.getByRole("button", { name: "Télécharger brouillons" }).click();
      expect((await retry).suggestedFilename()).toBe(file.suggestedFilename());
      await expect(notice).toContainText("sans recréer de brouillon M365");
      expect(count("POST", graph)).toBe(1);
      expect(count("GET", download)).toBe(downloads + 1);
      expect((await persisted(date(spring)))[0].drafts_created_count).toBe(created.drafts_created_count);
      page.once("dialog", (dialog) => dialog.accept());
      const sent = await post(smtp, rows.getByRole("button", { name: "Envoyer par SMTP" }), 200);
      expect(sent.status).toBe("COMMUNICATED");
      expect(sent.messages.filter((message) => message.included).every((message) => message.deliveries.some((delivery) => delivery.provider === "SMTP" && delivery.status === "SENT"))).toBeTruthy();

      await select(fall, 6);
      await review(fall, "Canonical cancellation");
      const third = await post(endpoint, prepare, 201);
      await select(fall, 1);
      const cancelled = await post(endpoint + "/" + third.id + "/cancel", rows.getByRole("button", { name: "Annuler", exact: true }), 200);
      expect(cancelled.status).toBe("CANCELLED");
      expect((await persisted(date(fall)))[0].status).toBe("CANCELLED");

      // Hold BEFORE execution. The returning selection's genuine list must finish
      // empty, then a fresh reload (not the stale action response) reveals the commit.
      const origin = origins[3];
      await select(origin, 0);
      await review(origin, "Canonical before-commit return");
      let arrived!: () => void;
      let release!: () => void;
      const intercepted = new Promise<void>((resolve) => { arrived = resolve; });
      const held = new Promise<void>((resolve) => { release = resolve; });
      await page.route("**" + endpoint, async (route) => {
        arrived();
        await held;
        await route.continue();
      }, { times: 1 });
      const before = count("POST", endpoint);
      await prepare.click();
      try {
        await intercepted;
        expect(await select(addDays(origin, 7), 0)).toEqual([]);
        expect(await select(origin, 1)).toEqual([]);
        expect(await persisted(date(origin))).toEqual([]);
        await expect(generate).toBeDisabled();
        const listCount = count("GET", listUrl(date(origin)));
        const response = page.waitForResponse((row) => row.url().endsWith(endpoint) && row.request().method() === "POST");
        const fresh = page.waitForResponse((row) => row.url().endsWith(listUrl(date(origin))));
        release();
        const actual = await response;
        expect(actual.status()).toBe(201);
        const saved = await actual.json() as CommunicationBatch;
        const reloaded = await fresh;
        expect(reloaded.ok()).toBeTruthy();
        expect((await reloaded.json() as CommunicationBatch[]).map((row) => row.id)).toEqual([saved.id]);
        await expect(generate).toBeEnabled();
        await expect(week).toHaveValue(date(origin, 1));
        await expect(rows).toHaveCount(1);
        await expect(rows).toContainText("Canonical before-commit return");
        await expect(rows).toContainText("PREPARED");
        await expect(notice).toHaveCount(0);
        await expect(error).toHaveCount(0);
        await expect(page.locator(".draft-card")).toHaveCount(0);
        expect((await persisted(date(origin, 1))).map((row) => row.id)).toEqual([saved.id]);
        expect(count("POST", endpoint)).toBe(before + 1);
        expect(count("GET", listUrl(date(origin)))).toBe(listCount + 1);
        expect(requests.filter((row) => row.method === "POST" && /create-drafts|send-smtp/.test(row.path))).toHaveLength(2);
      } finally {
        release();
      }
      console.log("Canonical communication weeks verified", origins.map((monday) => date(monday)));
    } finally {
      await closeContext(context);
    }
  });

  await test.step("demand history exposes backend audit actors", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    await openDemandDetail(page, demandNumber);
    const historySection = page.locator(".demand-detail-section").filter({ hasText: "Historique" }).first();
    const isOpen = await historySection.evaluate((node) => (node as HTMLDetailsElement).open);
    if (!isOpen) {
      await historySection.locator("summary").click();
    }
    await expect(historySection.locator(".demand-history-timeline")).toContainText("Coordonnateur E2E");
    await expect(historySection.locator(".demand-history-timeline li").first()).toBeVisible();
    await closeContext(context);
  });

  await test.step("React-created Urgente demand can use emergency override and regular approval", async () => {
    const projectManager = await openAs(browser, "PROJECT_MANAGER");
    const editor = await createDemand(projectManager.page, {
      start: today,
      end: today,
      priority: "Urgente",
      hours: "4",
      activeDays: "1",
      description: "Intervention urgente créée dans React",
      proposedResource: "Alice",
    });
    await editor.getByRole("button", { name: "Créer le brouillon" }).click();
    const urgentNotice = projectManager.page.locator(".demand-notice");
    await expect(urgentNotice).toContainText("créée en brouillon");
    urgentNumber = demandNumberFrom(await urgentNotice.textContent());
    await workflowSelect(projectManager.page, urgentNumber);
    await projectManager.page.getByRole("button", { name: "Soumettre", exact: true }).click();
    await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "soumise pour approbation" })).toContainText("soumise pour approbation");
    await closeContext(projectManager.context);

    const coordinator = await openAs(browser, "COORDINATOR");
    await navigateMain(coordinator.page, "Demandes");
    await coordinator.page.getByRole("button", { name: "Urgence", exact: true }).click();
    const urgentPanel = coordinator.page.locator(".workflow-list-panel");
    await labelled(urgentPanel, "Demande urgente", "select").selectOption(urgentNumber);
    await expect(coordinator.page.locator(".workflow-detail-panel")).toContainText("Urgente");
    await coordinator.page.getByLabel(/Justification de l’urgence/).fill("Intervention requise aujourd'hui");
    coordinator.page.once("dialog", (dialog) => dialog.accept());
    await coordinator.page.getByRole("button", { name: "Planifier en urgence" }).click();
    await expect(coordinator.page.getByTestId("emergency-override-active")).toContainText("Dérogation d’approbation active");
    await expect(coordinator.page.getByTestId("emergency-override-active")).toContainText("Coordonnateur E2E");

    await workflowSelect(coordinator.page, urgentNumber);
    await coordinator.page.getByLabel(/Commentaire d’approbation/).fill("Régularisation après urgence");
    await coordinator.page.getByRole("button", { name: "Approuver", exact: true }).click();
    await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText("Demande approuvée");

    const urgentActions = await coordinator.page.request.get(
      `/api/v1/planning/actions?start=${today}&end=${today}&scope=global`,
    );
    expect(urgentActions.ok(), await urgentActions.text()).toBeTruthy();
    const urgentAssignment = (await urgentActions.json() as Array<{
      kind: string;
      demand_number: string | null;
      segment_id: string | null;
      planned_hours: number;
    }>).find(
      (row) => row.kind === "ASSIGNMENT" && row.demand_number === urgentNumber,
    );
    expect(urgentAssignment?.segment_id).toBeTruthy();
    expect(urgentAssignment?.planned_hours).toBe(4);

    const explicitlyAssigned = await coordinator.page.request.post(
      `/api/v1/segments/${encodeURIComponent(String(urgentAssignment!.segment_id))}/assign`,
      { data: { resource_id: "R-ALICE" } },
    );
    expect(explicitlyAssigned.status(), await explicitlyAssigned.text()).toBe(200);

    const urgentShifts = await coordinator.page.request.get(
      `/api/v1/shifts?start=${today}&end=${today}`,
    );
    expect(urgentShifts.ok(), await urgentShifts.text()).toBeTruthy();
    const aliceUrgentShifts = (await urgentShifts.json() as Array<{
      demand_number: string | null;
      resource_id: string | null;
      hours: number;
      allocation_type: string | null;
    }>).filter(
      (row) =>
        row.demand_number === urgentNumber
        && row.resource_id === "R-ALICE"
        && row.allocation_type !== "Hors horaire requis",
    );
    expect(aliceUrgentShifts).toHaveLength(1);
    expect(Number(aliceUrgentShifts[0].hours)).toBe(4);

    await closeContext(coordinator.context);
  });

  await test.step("technician lands on Today and can inspect Tomorrow and My week without mutation navigation", async () => {
    const { context, page } = await openAs(browser, "TECHNICIAN");
    await expect(page.getByRole("heading", { name: "Aujourd’hui", level: 1 })).toBeVisible();
    await expect(page.locator(".my-schedule-summary")).toContainText("Alice");
    await expect(page.locator(".my-schedule-summary")).toContainText("4 h");
    await expect(page.locator(".my-shift-card").first()).toContainText("P-251");

    await page.getByRole("button", { name: "Demain", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Demain", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "Ma semaine", exact: true }).click();
    await expect(page.getByRole("heading", { name: /Semaine du/ })).toBeVisible();
    await expect(page.locator(".my-schedule-summary")).toContainText("Alice");

    await expect(page.locator(".main-nav").getByText("Communications", { exact: true })).toHaveCount(0);
    await expect(page.locator(".main-nav").getByText("Ressources", { exact: true })).toHaveCount(0);
    await expect(page.locator(".main-nav").getByText("Utilisateurs", { exact: true })).toHaveCount(0);
    await expect(page.locator(".main-nav").getByText("Configuration", { exact: true })).toHaveCount(0);

    for (const label of ["Demandes", "Projets", "Moyen terme", "Delivery"]) {
      await expect(page.locator(".main-nav").getByRole("button", { name: label, exact: true })).toHaveCount(0);
    }
    await page.goto("/?view=demands");
    await expect(page.getByText("Accès refusé", { exact: true })).toBeVisible();
    await expect(page.locator(".demands-workspace")).toHaveCount(0);

    await closeContext(context);
  });

  await test.step("coordinator uses the contextual DnD dialog for cancel, extend, move, split and duplicate", async () => {
    const { context, page } = await openAs(browser, "COORDINATOR");
    await navigateMain(page, "Planning opérationnel");
    await page.getByRole("button", { name: /Suivante/ }).click();

    await page.getByRole("button", { name: "+ Quick Shift", exact: true }).click();
    const quickShift = page.getByRole("dialog", { name: "Créer un Quick Shift" });
    await chooseCombobox(quickShift, "Projet", "251", "P-251");
    await chooseCombobox(quickShift, "Technicien", "lic", "Alice");
    await labelled(quickShift, "Date", "input").fill(d2);
    await labelled(quickShift, "Heures", "input").fill("1.25");
    await labelled(quickShift, "Confirmation", "select").selectOption("Confirmée");
    await labelled(quickShift, "Description", "textarea").fill("Validation drag-and-drop Playwright");
    await labelled(quickShift, "Note", "textarea").fill("DnD #275");
    await quickShift.getByRole("button", { name: "Créer le Quick Shift" }).click();
    await expect(quickShift).toBeHidden();

    const shiftsResponse = await page.request.get(
      `/api/v1/shifts?start=${d1}&end=${d5}`,
    );
    expect(shiftsResponse.ok()).toBeTruthy();
    const shifts = await shiftsResponse.json() as Array<{
      allocation_id: string;
      segment_id: string;
      resource_name: string;
      work_date: string;
      note: string | null;
    }>;
    const createdShift = shifts.find((row) => row.note === "DnD #275");
    expect(createdShift, "Quart Quick Shift DnD introuvable après création").toBeDefined();
    const allocationId = createdShift!.allocation_id;
    expect(createdShift!.resource_name).toBe("Alice");
    expect(createdShift!.work_date).toBe(d2);

    const segmentResponse = await page.request.get(
      `/api/v1/segments/${encodeURIComponent(createdShift!.segment_id)}`,
    );
    expect(segmentResponse.ok()).toBeTruthy();
    const createdSegment = await segmentResponse.json() as {
      segment_id: string;
      start_date: string;
      end_date: string;
    };
    expect(createdSegment.segment_id).toBe(createdShift!.segment_id);
    expect(createdSegment.start_date).toBe(d2);
    expect(createdSegment.end_date).toBe(d2);

    const aliceRow = page.locator(".resource-identity").filter({ hasText: "Alice" }).first().locator("..");
    const bobRow = page.locator(".resource-identity").filter({ hasText: "Bob" }).first().locator("..");
    const sourceCell = aliceRow.locator(`.planning-drop-day[data-day="${d2}"]`);
    const source = sourceCell.locator(`.shift-card[data-allocation-id="${allocationId}"]`);
    await expect(source).toBeVisible();

    const outsideTarget = bobRow.locator(`.planning-drop-day[data-day="${d3}"]`);
    const evaluatePromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(allocationId)}/evaluate-drop`)
    ));
    const extendPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(allocationId)}/extend-and-move`)
    ));
    await dragWithDataTransfer(page, source, outsideTarget);
    const evaluated = await evaluatePromise;
    expect(evaluated.status(), await evaluated.text()).toBe(200);
    expect(evaluated.request().postDataJSON()).toEqual({
      resource_id: "R-BOB",
      day: d3,
      outside_standard_hours: false,
      include_planning_window_override_options: true,
    });
    const evaluationBody = await evaluated.json() as {
      actions: Array<{ code: string; auto_execute?: boolean }>;
    };
    expect(evaluationBody.actions.map((row) => row.code)).toEqual([
      "EXTEND_AND_MOVE",
      "CANCEL",
    ]);
    expect(evaluationBody.actions[0].auto_execute).toBe(true);

    const extended = await extendPromise;
    expect(extended.status(), await extended.text()).toBe(200);
    expect(extended.request().headers()["idempotency-key"]).toBeTruthy();
    expect(typeof extended.request().postDataJSON().expected_planning_version).toBe("number");
    expect(extended.request().postDataJSON().confirm_window_extension).toBe(false);
    await expect(page.getByRole("dialog", { name: "Choisir l’action du déplacement" })).toHaveCount(0);
    await expect(page.locator(".planning-drag-feedback")).toContainText("Fenêtre du besoin étendue automatiquement");

    const extendedSegmentResponse = await page.request.get(
      `/api/v1/segments/${encodeURIComponent(createdShift!.segment_id)}`,
    );
    expect(extendedSegmentResponse.ok()).toBeTruthy();
    const extendedSegment = await extendedSegmentResponse.json() as {
      start_date: string;
      end_date: string;
      planned_hours: number;
    };
    expect(extendedSegment.start_date).toBe(d2);
    expect(extendedSegment.end_date).toBe(d3);
    expect(Number(extendedSegment.planned_hours)).toBe(1.25);
    await expect(
      bobRow.locator(`.planning-drop-day[data-day="${d3}"] .shift-card[data-allocation-id="${allocationId}"]`),
    ).toBeVisible();

    let dropDialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });
    const bobD3Source = bobRow
      .locator(`.planning-drop-day[data-day="${d3}"]`)
      .locator(`.shift-card[data-allocation-id="${allocationId}"]`);
    const aliceD2Target = aliceRow.locator(`.planning-drop-day[data-day="${d2}"]`);
    await dragWithDataTransfer(page, bobD3Source, aliceD2Target);
    dropDialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });
    await expect(dropDialog.getByRole("button", { name: "Déplacer", exact: true })).toBeVisible();
    await expect(dropDialog.getByRole("button", { name: "Partager", exact: true })).toBeVisible();
    await expect(dropDialog.getByRole("button", { name: "Dupliquer", exact: true })).toBeVisible();
    const movePromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(allocationId)}/move`)
    ));
    await dropDialog.getByRole("button", { name: "Déplacer", exact: true }).click();
    expect((await movePromise).status()).toBe(200);
    await expect(page.locator(".planning-drag-feedback")).toContainText("Quart déplacé vers Alice");

    const aliceD2Source = aliceRow
      .locator(`.planning-drop-day[data-day="${d2}"]`)
      .locator(`.shift-card[data-allocation-id="${allocationId}"]`);
    const bobD3Target = bobRow.locator(`.planning-drop-day[data-day="${d3}"]`);
    await dragWithDataTransfer(page, aliceD2Source, bobD3Target);
    dropDialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });
    const transfer = dropDialog.locator(".planning-drop-split-hours input");
    await transfer.fill("0.5");
    const splitPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(allocationId)}/split`)
    ));
    await dropDialog.getByRole("button", { name: "Partager", exact: true }).click();
    const split = await splitPromise;
    expect(split.status(), await split.text()).toBe(201);
    expect(split.request().headers()["idempotency-key"]).toBeTruthy();

    const afterSplitResponse = await page.request.get(
      `/api/v1/shifts?start=${d1}&end=${d5}`,
    );
    const afterSplitRows = (await afterSplitResponse.json() as Array<{
      allocation_id: string;
      segment_id: string;
      resource_id: string;
      work_date: string;
      hours: number;
    }>).filter((row) => row.segment_id === createdShift!.segment_id);
    const splitTarget = afterSplitRows.find((row) => (
      row.resource_id === "R-BOB"
      && row.work_date === d3
      && Math.abs(row.hours - 0.5) < 0.001
    ));
    expect(splitTarget, "Quart cible du partage DnD introuvable").toBeDefined();

    const bobSplitCard = bobRow
      .locator(`.planning-drop-day[data-day="${d3}"]`)
      .locator(`.shift-card[data-allocation-id="${splitTarget!.allocation_id}"]`);
    const aliceD3Target = aliceRow.locator(`.planning-drop-day[data-day="${d3}"]`);
    await dragWithDataTransfer(page, bobSplitCard, aliceD3Target);
    dropDialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });

    const duplicateFirstPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(splitTarget!.allocation_id)}/duplicate`)
    ));
    await dropDialog.getByRole("button", { name: "Dupliquer", exact: true }).click();
    const duplicateFirst = await duplicateFirstPromise;
    expect(duplicateFirst.status(), await duplicateFirst.text()).toBe(422);
    const duplicateKey = duplicateFirst.request().headers()["idempotency-key"];
    expect(duplicateKey).toBeTruthy();
    await expect(dropDialog).toContainText("Décision de surallocation requise");

    await dropDialog.getByRole("radio", { name: /Conserver la surallocation comme dérogation/ }).check();
    const duplicateRetryPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && response.url().includes(`/api/v1/allocations/${encodeURIComponent(splitTarget!.allocation_id)}/duplicate`)
    ));
    await dropDialog.getByRole("button", { name: "Dupliquer", exact: true }).click();
    const duplicateRetry = await duplicateRetryPromise;
    expect(duplicateRetry.status(), await duplicateRetry.text()).toBe(201);
    expect(duplicateRetry.request().headers()["idempotency-key"]).toBe(duplicateKey);
    await expect(page.locator(".planning-drag-feedback")).toContainText("Quart dupliqué vers Alice");

    await closeContext(context);
  });
});


test("COORDINATOR applies a REQUEST window override without contaminating the candidate", async ({ browser }) => {
  test.setTimeout(120_000);
  const { d1 } = acceptanceDates();
  const cleanWeek = new Date(`${d1}T12:00:00`);
  const sourceDay = localIso(addDays(cleanWeek, 7));
  const targetDay = localIso(addDays(cleanWeek, 8));
  const weekEnd = localIso(addDays(cleanWeek, 13));
  const { context, page } = await openAs(browser, "COORDINATOR");

  const created = await page.request.post("/api/v1/demands", {
    data: {
      project_number: "P-251",
      desired_start: sourceDay,
      desired_end: sourceDay,
      estimated_hours: 2,
      task_code: "210",
      proposed_technician: "Alice",
      description: "Dérogation fenêtre DnD #613D",
      submit: true,
    },
  });
  expect(created.status(), await created.text()).toBe(201);
  const demandNumber = (await created.json()).demand_number as string;

  const snapshotBeforeApproval = await page.request.get(
    `/api/v1/planning/snapshot?start=${sourceDay}&end=${weekEnd}&scope=global`,
  );
  expect(snapshotBeforeApproval.ok()).toBeTruthy();
  const planningVersion = (await snapshotBeforeApproval.json()).planning_version as number;

  const approved = await page.request.post(
    `/api/v1/demands/${encodeURIComponent(demandNumber)}/approve`,
    {
      data: {
        comment: "Approbation initiale DnD #613D",
        expected_planning_version: planningVersion,
      },
    },
  );
  expect(approved.status(), await approved.text()).toBe(200);

  const requestActions = await page.request.get(
    `/api/v1/planning/actions?start=${sourceDay}&end=${weekEnd}&scope=global`,
  );
  expect(requestActions.ok(), await requestActions.text()).toBeTruthy();
  const requestAssignment = (await requestActions.json() as Array<any>).find(
    (row) => row.kind === "ASSIGNMENT" && row.demand_number === demandNumber,
  );
  expect(requestAssignment).toBeTruthy();
  const requestAssigned = await page.request.post(
    `/api/v1/segments/${encodeURIComponent(String(requestAssignment.segment_id))}/assign`,
    { data: { resource_id: "R-ALICE" } },
  );
  expect(requestAssigned.status(), await requestAssigned.text()).toBe(200);

  const shiftsResponse = await page.request.get(
    `/api/v1/shifts?start=${sourceDay}&end=${weekEnd}`,
  );
  expect(shiftsResponse.ok()).toBeTruthy();
  const shift = (await shiftsResponse.json() as Array<{
    allocation_id: string;
    segment_id: string;
    demand_number: string | null;
    resource_name: string;
    work_date: string;
    allocation_type: string | null;
  }>).find((row) => (
    row.demand_number === demandNumber
    && row.allocation_type !== "Hors horaire requis"
  ));
  expect(shift, "Quart REQUEST #613D introuvable après approbation").toBeDefined();

  await navigateMain(page, "Planning opérationnel");
  await page.getByRole("button", { name: /Suivante/ }).click();
  await page.getByRole("button", { name: /Suivante/ }).click();

  const aliceRow = page.locator(".resource-identity").filter({ hasText: "Alice" }).first().locator("..");
  const bobRow = page.locator(".resource-identity").filter({ hasText: "Bob" }).first().locator("..");
  const source = aliceRow
    .locator(`.planning-drop-day[data-day="${sourceDay}"]`)
    .locator(`.shift-card[data-allocation-id="${shift!.allocation_id}"]`);
  const target = bobRow.locator(`.planning-drop-day[data-day="${targetDay}"]`);
  await expect(source).toBeVisible();

  const evaluatePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && response.url().includes(
      `/api/v1/allocations/${encodeURIComponent(shift!.allocation_id)}/evaluate-drop`,
    )
  ));
  await dragWithDataTransfer(page, source, target);
  const evaluated = await evaluatePromise;
  expect(evaluated.status(), await evaluated.text()).toBe(200);
  expect(evaluated.request().postDataJSON().include_planning_window_override_options).toBe(true);
  const evaluation = await evaluated.json() as {
    authorization_decision: string;
    requested_window: { start: string; end: string } | null;
    approved_window: { start: string; end: string } | null;
  };
  expect(evaluation.authorization_decision).toBe("PLANNING_WINDOW_OVERRIDE_AVAILABLE");
  expect(evaluation.requested_window).toEqual({ start: sourceDay, end: sourceDay });
  expect(evaluation.approved_window).toEqual({ start: sourceDay, end: sourceDay });

  let dialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });
  await expect(dialog).toContainText("Demandé (candidate)");
  await expect(dialog).toContainText("Approuvé (preuve immuable)");
  await expect(dialog).toContainText("Opérationnel actuel");
  await expect(dialog).toContainText("Opérationnel projeté");
  await expect(dialog.getByRole("button", { name: "Déroger à la fenêtre et déplacer", exact: true })).toBeDisabled();

  await dialog.getByRole("button", { name: "Annuler", exact: true }).click();
  await expect(dialog).toBeHidden();

  const unchangedSegment = await page.request.get(
    `/api/v1/segments/${encodeURIComponent(shift!.segment_id)}`,
  );
  expect(unchangedSegment.ok()).toBeTruthy();
  expect((await unchangedSegment.json()).end_date).toBe(sourceDay);
  const unchangedShifts = await page.request.get(
    `/api/v1/shifts?start=${sourceDay}&end=${weekEnd}`,
  );
  const unchanged = (await unchangedShifts.json() as Array<{
    allocation_id: string;
    resource_name: string;
    work_date: string;
  }>).find((row) => row.allocation_id === shift!.allocation_id);
  expect(unchanged?.resource_name).toBe("Alice");
  expect(unchanged?.work_date).toBe(sourceDay);

  await dragWithDataTransfer(
    page,
    aliceRow
      .locator(`.planning-drop-day[data-day="${sourceDay}"]`)
      .locator(`.shift-card[data-allocation-id="${shift!.allocation_id}"]`),
    target,
  );
  dialog = page.getByRole("dialog", { name: "Choisir l’action du déplacement" });
  await dialog.locator('[data-testid="planning-window-override-confirmation"] textarea').fill(
    "Intervention urgente confirmée par le coordonnateur",
  );
  await dialog.getByRole("checkbox", { name: /Je confirme explicitement la dérogation/ }).check();

  const overridePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && response.url().includes(
      `/api/v1/allocations/${encodeURIComponent(shift!.allocation_id)}/planning-window-override-move`,
    )
  ));
  await dialog.getByRole("button", { name: "Déroger à la fenêtre et déplacer", exact: true }).click();
  const overridden = await overridePromise;
  expect(overridden.status(), await overridden.text()).toBe(200);
  expect(overridden.request().headers()["idempotency-key"]).toBeTruthy();
  const overrideBody = overridden.request().postDataJSON() as Record<string, unknown>;
  expect(overrideBody.reason).toBe("Intervention urgente confirmée par le coordonnateur");
  expect(typeof overrideBody.expected_planning_version).toBe("number");
  expect(typeof overrideBody.expected_approval_revision_id).toBe("string");
  await expect(page.locator(".planning-drag-feedback")).toContainText("Dérogation opérationnelle enregistrée");

  const candidateResponse = await page.request.get(
    `/api/v1/demands/${encodeURIComponent(demandNumber)}`,
  );
  expect(candidateResponse.ok()).toBeTruthy();
  const candidate = await candidateResponse.json() as {
    desired_start: string | null;
    desired_end: string | null;
    estimated_hours: number | null;
  };
  expect(candidate.desired_start).toBe(sourceDay);
  expect(candidate.desired_end).toBe(sourceDay);
  expect(candidate.estimated_hours).toBeCloseTo(2, 2);

  const segmentAfterOverride = await page.request.get(
    `/api/v1/segments/${encodeURIComponent(shift!.segment_id)}`,
  );
  expect(segmentAfterOverride.ok()).toBeTruthy();
  expect((await segmentAfterOverride.json()).end_date).toBe(targetDay);

  const afterOverrideResponse = await page.request.get(
    `/api/v1/shifts?start=${sourceDay}&end=${weekEnd}`,
  );
  const moved = (await afterOverrideResponse.json() as Array<{
    allocation_id: string;
    resource_name: string;
    work_date: string;
  }>).find((row) => row.allocation_id === shift!.allocation_id);
  expect(moved?.resource_name).toBe("Bob");
  expect(moved?.work_date).toBe(targetDay);

  await closeContext(context);
});


test("coordinator splits and duplicates a shift atomically from React", async ({ browser }) => {
  test.setTimeout(120_000);
  const { d1, d2, d5 } = acceptanceDates();
  const { context, page } = await openAs(browser, "COORDINATOR");

  await navigateMain(page, "Planning opérationnel");
  await page.getByRole("button", { name: /Suivante/ }).click();

  await page.getByRole("button", { name: "+ Quick Shift", exact: true }).click();
  const quickShift = page.getByRole("dialog", { name: "Créer un Quick Shift" });
  await chooseCombobox(quickShift, "Projet", "251", "P-251");
  await chooseCombobox(quickShift, "Technicien", "ALI", "Alice");
  await labelled(quickShift, "Date", "input").fill(d2);
  await labelled(quickShift, "Heures", "input").fill("4");
  await labelled(quickShift, "Confirmation", "select").selectOption("Confirmée");
  await labelled(quickShift, "Description", "textarea").fill("Validation partage et duplication #332");
  await labelled(quickShift, "Note", "textarea").fill("Atomic #332");
  await quickShift.getByRole("button", { name: "Créer le Quick Shift" }).click();
  await expect(quickShift).toBeHidden();

  const createdResponse = await page.request.get(
    `/api/v1/shifts?start=${d1}&end=${d5}`,
  );
  expect(createdResponse.ok()).toBeTruthy();
  const createdRows = await createdResponse.json() as Array<{
    allocation_id: string;
    segment_id: string;
    resource_id: string;
    work_date: string;
    hours: number;
    note: string | null;
    locked: boolean;
    source: string;
  }>;
  const sourceShift = createdRows.find((row) => row.note === "Atomic #332");
  expect(sourceShift, "Quart source #332 introuvable").toBeDefined();
  const segmentId = sourceShift!.segment_id;

  const aliceRow = page.locator(".resource-identity").filter({ hasText: "Alice" }).first().locator("..");
  const sourceCard = aliceRow
    .locator(`.planning-drop-day[data-day="${d2}"]`)
    .locator(`.shift-card[data-allocation-id="${sourceShift!.allocation_id}"]`);
  await expect(sourceCard).toBeVisible();
  await sourceCard.click();

  const editor = page.getByRole("dialog", { name: "Modifier le quart" });
  await expect(editor).toBeVisible();
  await editor.getByRole("button", { name: "Partager", exact: true }).click();
  const splitPanel = editor.getByTestId("atomic-split-panel");
  await expect(splitPanel).toBeVisible();
  await labelled(splitPanel, "Ressource du nouveau quart", "select").selectOption("R-BOB");
  await labelled(splitPanel, "Date du nouveau quart", "input").fill(d2);
  await labelled(splitPanel, "Heures à transférer", "input").fill("1.5");

  const splitResponsePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && response.url().includes(`/api/v1/allocations/${encodeURIComponent(sourceShift!.allocation_id)}/split`)
  ));
  await splitPanel.getByRole("button", { name: "Partager le quart", exact: true }).click();
  const splitResponse = await splitResponsePromise;
  expect(splitResponse.status(), await splitResponse.text()).toBe(201);
  const splitRequest = splitResponse.request();
  expect(splitRequest.headers()["idempotency-key"]).toBeTruthy();
  const splitBody = splitRequest.postDataJSON() as Record<string, unknown>;
  expect(typeof splitBody.expected_planning_version).toBe("number");
  expect(splitBody.resource_id).toBe("R-BOB");
  expect(splitBody.transfer_hours).toBe(1.5);
  await expect(editor).toBeHidden();

  const afterSplitResponse = await page.request.get(
    `/api/v1/shifts?start=${d1}&end=${d5}`,
  );
  expect(afterSplitResponse.ok()).toBeTruthy();
  const afterSplitRows = (await afterSplitResponse.json() as Array<{
    allocation_id: string;
    segment_id: string;
    resource_id: string;
    work_date: string;
    hours: number;
    locked: boolean;
    source: string;
  }>).filter((row) => row.segment_id === segmentId);
  expect(afterSplitRows).toHaveLength(2);
  expect(afterSplitRows.reduce((sum, row) => sum + row.hours, 0)).toBeCloseTo(4, 2);
  expect(afterSplitRows.every((row) => row.locked && row.source === "MANUAL")).toBeTruthy();
  const bobShift = afterSplitRows.find((row) => row.resource_id === "R-BOB");
  expect(bobShift?.hours).toBeCloseTo(1.5, 2);

  const bobRow = page.locator(".resource-identity").filter({ hasText: "Bob" }).first().locator("..");
  const bobCard = bobRow
    .locator(`.planning-drop-day[data-day="${d2}"]`)
    .locator(`.shift-card[data-allocation-id="${bobShift!.allocation_id}"]`);
  await expect(bobCard).toBeVisible();
  await bobCard.click();

  const duplicateEditor = page.getByRole("dialog", { name: "Modifier le quart" });
  await duplicateEditor.getByRole("button", { name: "Dupliquer", exact: true }).click();
  const duplicatePanel = duplicateEditor.getByTestId("atomic-duplicate-panel");
  await expect(duplicatePanel).toBeVisible();

  const firstDuplicatePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && response.url().includes(`/api/v1/allocations/${encodeURIComponent(bobShift!.allocation_id)}/duplicate`)
  ));
  await duplicatePanel.getByRole("button", { name: "Dupliquer le quart", exact: true }).click();
  const firstDuplicate = await firstDuplicatePromise;
  expect(firstDuplicate.status(), await firstDuplicate.text()).toBe(422);
  const firstKey = firstDuplicate.request().headers()["idempotency-key"];
  expect(firstKey).toBeTruthy();
  await expect(duplicateEditor.locator(".overallocation-choice")).toContainText(
    "dépasse les heures prévues",
  );

  const keptDuplicatePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && response.url().includes(`/api/v1/allocations/${encodeURIComponent(bobShift!.allocation_id)}/duplicate`)
  ));
  await duplicateEditor.getByRole("button", { name: /Conserver la dérogation/ }).click();
  const keptDuplicate = await keptDuplicatePromise;
  expect(keptDuplicate.status(), await keptDuplicate.text()).toBe(201);
  expect(keptDuplicate.request().headers()["idempotency-key"]).toBe(firstKey);
  expect(
    (keptDuplicate.request().postDataJSON() as Record<string, unknown>).overallocation_policy,
  ).toBe("KEEP_EXCEPTION");
  await expect(duplicateEditor).toBeHidden();

  const finalResponse = await page.request.get(
    `/api/v1/shifts?start=${d1}&end=${d5}`,
  );
  expect(finalResponse.ok()).toBeTruthy();
  const finalRows = (await finalResponse.json() as Array<{
    segment_id: string;
    resource_id: string;
    hours: number;
    locked: boolean;
    source: string;
    segment_overallocated_hours?: number;
  }>).filter((row) => row.segment_id === segmentId);
  expect(finalRows).toHaveLength(3);
  expect(finalRows.reduce((sum, row) => sum + row.hours, 0)).toBeCloseTo(5.5, 2);
  expect(finalRows.every((row) => row.locked && row.source === "MANUAL")).toBeTruthy();
  expect(finalRows.filter((row) => row.resource_id === "R-BOB")).toHaveLength(2);
  expect(finalRows.some((row) => Number(row.segment_overallocated_hours ?? 0) > 0)).toBeTruthy();

  await closeContext(context);
});


test("multi-line demand editor generates independent RequestLines and materializes them", async ({ browser }) => {
  const { d1, d2 } = acceptanceDates();
  const projectManager = await openAs(browser, "PROJECT_MANAGER");
  await navigateMain(projectManager.page, "Demandes");
  await projectManager.page.getByRole("button", { name: /Nouvelle demande/ }).click();
  const editor = projectManager.page.locator(".demand-editor-form");
  await expect(editor.getByRole("heading", { name: "Nouvelle demande" })).toBeVisible();

  await chooseCombobox(editor, "Projet", "251", "P-251");
  await expect(editor.getByText("Recherche catalogue ERP", { exact: true })).toHaveCount(0);
  await chooseCombobox(editor, "Tâche ERP", "automatisation", "210 — AUTOMATISATION E2E");
  await labelled(editor, "Début souhaité", "input").fill(d1);
  await labelled(editor, "Fin souhaitée", "input").fill(d2);
  await labelled(editor, "Nombre de ressources simultanées", "input").fill("2");
  await labelled(editor, "Jours actifs souhaités", "input").fill("1");
  await labelled(editor, "Description / contexte de la demande", "textarea").fill(
    "Demande multi-lignes React #288",
  );

  await editor.getByRole("button", { name: "Passer aux lignes multiples" }).click();
  const cards = editor.locator(".request-line-card");
  await expect(cards).toHaveCount(2);
  const firstDateGroup = cards.nth(0).getByTestId("request-line-dates-0");
  await expect(firstDateGroup).toBeVisible();
  const startBox = await labelled(firstDateGroup, "Début", "input").boundingBox();
  const endBox = await labelled(firstDateGroup, "Fin", "input").boundingBox();
  expect(startBox).not.toBeNull();
  expect(endBox).not.toBeNull();
  expect(Math.abs(startBox!.y - endBox!.y)).toBeLessThan(4);
  await expect(labelled(cards.nth(0), "Confirmation", "select")).toBeVisible();
  await expect(combobox(cards.nth(0), "Classe de ressource")).toBeVisible();
  await expect(editor.locator(".request-lines-summary")).toContainText("16");
  await expect(editor.locator(".request-lines-summary")).toContainText("heure(s) humaines projetées");

  const generationCount = editor.getByLabel("Quantité de lignes à générer");
  await generationCount.fill("3");
  await editor.getByRole("button", { name: "Générer les lignes" }).click();
  await expect(cards).toHaveCount(3);
  await cards.nth(2).getByRole("button", { name: "Retirer" }).click();
  await expect(cards).toHaveCount(2);

  await cards.nth(0).getByRole("button", { name: "Dupliquer" }).click();
  await expect(cards).toHaveCount(3);
  await cards.nth(1).getByRole("button", { name: "Retirer" }).click();
  await expect(cards).toHaveCount(2);

  const line1 = cards.nth(0);
  const line2 = cards.nth(1);
  await chooseCombobox(line1, "Classe de ressource", "prog", "PROGRAMMEUR");
  await line1.locator('select[aria-label="Compétences requises — ligne 1"]').selectOption(["C-SCADA"]);
  await chooseCombobox(line1, "Ressource proposée", "lic", "Alice");
  await labelled(line1, "Description spécifique", "textarea").fill("SCADA en début de fenêtre");

  await chooseCombobox(line2, "Classe de ressource", "PROG", "PROGRAMMEUR");
  await line2.locator('select[aria-label="Compétences requises — ligne 2"]').selectOption(["C-PLC"]);
  await labelled(line2, "Début", "input").fill(d2);
  await labelled(line2, "Fin", "input").fill(d2);
  await chooseCombobox(line2, "Ressource proposée", "ob", "Bob");
  await labelled(line2, "Confirmation", "select").selectOption("Tentative");
  await labelled(line2, "Description spécifique", "textarea").fill("PLC en deuxième journée");

  await editor.getByRole("button", { name: "Créer le brouillon" }).click();
  const notice = projectManager.page.locator(".demand-notice");
  await expect(notice).toContainText("créée en brouillon");
  const number = demandNumberFrom(await notice.textContent());

  const detailResponse = await projectManager.page.request.get(
    `/api/v1/demands/${encodeURIComponent(number)}`,
  );
  expect(detailResponse.ok()).toBeTruthy();
  const detail = await detailResponse.json() as {
    line_mode: boolean;
    lines: Array<{
      line_id: string;
      active: boolean;
      required_resource_class: string | null;
      required_competency_ids: string[];
      estimated_hours: number | null;
      estimated_hours_source: string | null;
      proposed_resource_id: string | null;
      confirmation: string;
    }>;
  };
  const activeLines = detail.lines.filter((line) => line.active);
  expect(detail.line_mode).toBeTruthy();
  expect(activeLines).toHaveLength(2);
  expect(activeLines.map((line) => line.required_resource_class)).toEqual([
    "PROGRAMMEUR",
    "PROGRAMMEUR",
  ]);
  expect(activeLines.map((line) => line.required_competency_ids)).toEqual([
    ["C-SCADA"],
    ["C-PLC"],
  ]);
  expect(activeLines.map((line) => line.estimated_hours)).toEqual([8, 8]);
  expect(activeLines.map((line) => line.estimated_hours_source)).toEqual([
    "DEFAULT_8H",
    "DEFAULT_8H",
  ]);
  expect(activeLines.map((line) => line.proposed_resource_id)).toEqual([
    "R-ALICE",
    "R-BOB",
  ]);
  expect(activeLines.map((line) => line.confirmation)).toEqual([
    "Confirmée",
    "Tentative",
  ]);

  await expect(editor.locator(".request-line-card")).toHaveCount(2);
  await expect(labelled(editor.locator(".request-line-card").nth(0), "Heures", "input")).toHaveValue("");

  await periodsSelect(projectManager.page, number);
  const lineSelector = projectManager.page.getByLabel("Ligne de demande");
  await expect(lineSelector).toBeVisible();
  await expect(lineSelector.locator("option")).toHaveCount(2);

  await lineSelector.selectOption(activeLines[0].line_id);
  await expect(projectManager.page.locator(".period-demand-summary")).toContainText("Ligne 1");
  await projectManager.page.getByRole("button", { name: /Période cumulative/ }).click();
  let linePeriod = projectManager.page.locator(".period-card.cumulative").first();
  await labelled(linePeriod, "Début", "input").fill(d1);
  await labelled(linePeriod, "Fin", "input").fill(d1);
  await labelled(linePeriod, "Heures totales", "input").fill("8");
  await expect(linePeriod.getByText("Quantité effective", { exact: true })).toBeVisible();
  await expect(linePeriod).toContainText("1 ressource(s)");
  await expect(linePeriod.getByText("Ressources simultanées", { exact: true })).toHaveCount(0);
  await projectManager.page.getByRole("button", { name: "Enregistrer les périodes" }).click();
  await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "Périodes enregistrées." })).toHaveText("Périodes enregistrées.");

  await lineSelector.selectOption(activeLines[1].line_id);
  await expect(projectManager.page.locator(".period-demand-summary")).toContainText("Ligne 2");
  await expect(projectManager.page.locator(".period-empty")).toBeVisible();
  await projectManager.page.getByRole("button", { name: /Période cumulative/ }).click();
  linePeriod = projectManager.page.locator(".period-card.cumulative").first();
  await labelled(linePeriod, "Début", "input").fill(d2);
  await labelled(linePeriod, "Fin", "input").fill(d2);
  await labelled(linePeriod, "Heures totales", "input").fill("8");
  await expect(linePeriod.getByText("Quantité effective", { exact: true })).toBeVisible();
  await expect(linePeriod).toContainText("1 ressource(s)");
  await expect(linePeriod.getByText("Ressources simultanées", { exact: true })).toHaveCount(0);
  await projectManager.page.getByRole("button", { name: "Enregistrer les périodes" }).click();
  await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "Périodes enregistrées." })).toHaveText("Périodes enregistrées.");

  const firstLinePeriods = await projectManager.page.request.get(
    `/api/v1/demands/${encodeURIComponent(number)}/lines/${encodeURIComponent(activeLines[0].line_id)}/periods`,
  );
  expect(firstLinePeriods.ok()).toBeTruthy();
  expect((await firstLinePeriods.json()) as Array<unknown>).toHaveLength(1);
  const secondLinePeriods = await projectManager.page.request.get(
    `/api/v1/demands/${encodeURIComponent(number)}/lines/${encodeURIComponent(activeLines[1].line_id)}/periods`,
  );
  expect(secondLinePeriods.ok()).toBeTruthy();
  expect((await secondLinePeriods.json()) as Array<unknown>).toHaveLength(1);

  await workflowSelect(projectManager.page, number);
  await projectManager.page.getByRole("button", { name: "Soumettre", exact: true }).click();
  await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "soumise pour approbation" })).toContainText("soumise pour approbation");
  await closeContext(projectManager.context);

  const coordinator = await openAs(browser, "COORDINATOR");
  await navigateMain(coordinator.page, "Demandes");
  await workflowSelect(coordinator.page, number);
  await coordinator.page.getByLabel(/Commentaire d’approbation/).fill("Approbation multi-lignes #288");
  await coordinator.page.getByRole("button", { name: "Approuver", exact: true }).click();
  await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText("Demande approuvée");

  const segmentsResponse = await coordinator.page.request.get("/api/v1/segments?include_cancelled=false");
  expect(segmentsResponse.ok()).toBeTruthy();
  const segments = await segmentsResponse.json() as Array<{
    demand_number: string | null;
    resource_name: string | null;
    planned_hours: number;
  }>;
  const materialized = segments.filter((row) => row.demand_number === number);
  expect(materialized).toHaveLength(2);
  expect(materialized.map((row) => row.planned_hours).sort((a, b) => a - b)).toEqual([8, 8]);
  expect(new Set(materialized.map((row) => row.resource_name))).toEqual(new Set([null]));

  await closeContext(coordinator.context);
});



test("asset UX creates Nacelle #63 and links only real operator allocations on human shifts", async ({ browser }) => {
  test.setTimeout(240_000);
  const { d1, d2, d3, d4, d5 } = acceptanceDates();
  let demandNumber = "";
  let assetTypeId = "";
  let lift63Id = "";
  let lift64Id = "";
  let lift65Id = "";

  const catalogManager = await openAs(browser, "COORDINATOR");
  await navigateMain(catalogManager.page, "Ressources");
  const catalogPanel = catalogManager.page.locator(".asset-catalog-card");
  await expect(catalogPanel.getByRole("heading", { name: "Catalogue des actifs" })).toBeVisible();

  await catalogPanel.getByRole("button", { name: "+ Type d’actif" }).click();
  const typeEditor = catalogPanel.locator(".asset-type-editor");
  await labelled(typeEditor, "Code", "input").fill("LIFT496");
  await labelled(typeEditor, "Libellé", "input").fill("Nacelle");
  await labelled(typeEditor, "Catégorie", "select").selectOption("EQUIPMENT");
  await typeEditor.getByLabel("Compétences / permis requis", { exact: true }).selectOption(["C-SCADA"]);
  await typeEditor.getByRole("button", { name: "Enregistrer le type" }).click();

  const typeRow = catalogPanel.locator(".asset-type-row").filter({ hasText: "LIFT496" }).first();
  await expect(typeRow).toContainText("Nacelle");

  const createdTypeResponse = await catalogManager.page.request.get("/api/v1/assets/catalog");
  expect(createdTypeResponse.ok(), await createdTypeResponse.text()).toBeTruthy();
  const createdTypeCatalog = await createdTypeResponse.json() as {
    types: Array<{
      id: string;
      code: string;
      label: string;
      required_competencies: Array<{ id: string; name: string }>;
    }>;
  };
  const createdType = createdTypeCatalog.types.find((row) => row.code === "LIFT496");
  expect(createdType).toBeTruthy();
  expect(createdType?.label).toBe("Nacelle");
  expect(createdType?.required_competencies.map((item) => item.id)).toContain("C-SCADA");

  await typeRow.click();
  await catalogPanel.getByRole("button", { name: "+ Unité" }).click();
  const unitEditor = catalogPanel.locator(".asset-unit-editor");
  await labelled(unitEditor, "Code", "input").fill("NAC-63");
  await labelled(unitEditor, "Libellé", "input").fill("Nacelle #63");
  await unitEditor.getByRole("button", { name: "Enregistrer l’unité" }).click();
  await expect(catalogPanel.locator(".asset-catalog-notice")).toContainText("Unité physique créée");
  await expect(catalogPanel.locator(".asset-unit-row").filter({ hasText: "Nacelle #63" })).toBeVisible();

  let catalogResponse = await catalogManager.page.request.get("/api/v1/assets/catalog");
  expect(catalogResponse.ok()).toBeTruthy();
  let catalog = await catalogResponse.json() as {
    types: Array<{ id: string; code: string }>;
    assets: Array<{ id: string; code: string }>;
    planning_version: number;
  };
  assetTypeId = catalog.types.find((row) => row.code === "LIFT496")?.id ?? "";
  lift63Id = catalog.assets.find((row) => row.code === "NAC-63")?.id ?? "";
  expect(assetTypeId).not.toBe("");
  expect(lift63Id).not.toBe("");

  for (const unit of [
    { code: "NAC-64", label: "Nacelle #64" },
    { code: "NAC-65", label: "Nacelle #65" },
  ]) {
    const created = await catalogManager.page.request.post("/api/v1/assets", {
      data: {
        code: unit.code,
        label: unit.label,
        asset_type_id: assetTypeId,
      },
    });
    expect(created.status(), await created.text()).toBe(201);
  }
  catalogResponse = await catalogManager.page.request.get("/api/v1/assets/catalog");
  catalog = await catalogResponse.json() as typeof catalog;
  lift64Id = catalog.assets.find((row) => row.code === "NAC-64")?.id ?? "";
  lift65Id = catalog.assets.find((row) => row.code === "NAC-65")?.id ?? "";
  expect(lift64Id).not.toBe("");
  expect(lift65Id).not.toBe("");

  await catalogPanel.locator(".asset-unit-row").filter({ hasText: "Nacelle #63" }).first().click();
  const catalogUnavailability = catalogPanel.locator(".asset-catalog-unavailability-form");
  await labelled(catalogUnavailability, "Début", "input").fill(d5);
  await labelled(catalogUnavailability, "Fin", "input").fill(d5);
  await labelled(catalogUnavailability, "Raison", "input").fill("Entretien catalogue #496");
  await catalogUnavailability.getByRole("button", { name: "Ajouter l’indisponibilité" }).click();
  const catalogMaintenance = catalogPanel
    .locator(".asset-catalog-unavailability-list article")
    .filter({ hasText: "Entretien catalogue #496" })
    .first();
  await expect(catalogMaintenance).toContainText(d5);
  await catalogMaintenance.getByRole("button", { name: "Retirer" }).click();
  await expect(
    catalogPanel.locator(".asset-catalog-unavailability-list article").filter({ hasText: "Entretien catalogue #496" }),
  ).toHaveCount(0);
  await closeContext(catalogManager.context);

  const approvalAdmin = await openAs(browser, "ADMIN");
  const scopesResponse = await approvalAdmin.page.request.get("/api/v1/admin/approval-scopes");
  expect(scopesResponse.ok()).toBeTruthy();
  const scopes = await scopesResponse.json() as Array<{
    id: string;
    code: string;
    active: boolean;
    asset_type_ids: string[];
  }>;
  const assetApprovalScope = scopes.find(
    (scope) => scope.active && scope.code === "AUTOMATION",
  );
  expect(assetApprovalScope).toBeTruthy();
  await navigateMain(approvalAdmin.page, "Configuration");
  const scopeCard = approvalAdmin.page.getByTestId(
    `approval-scope-${assetApprovalScope?.code}`,
  );
  await expect(scopeCard.getByText("Types d’actifs couverts", { exact: true })).toBeVisible();
  const assetTypeMapping = scopeCard.locator("label").filter({ hasText: "LIFT496" }).getByRole("checkbox");
  await expect(assetTypeMapping).not.toBeChecked();
  await assetTypeMapping.click();
  await expect(assetTypeMapping).toBeChecked();
  await expect(approvalAdmin.page.locator(".configuration-notice")).toContainText(
    "Types d’actifs couverts",
  );
  await closeContext(approvalAdmin.context);

  const projectManager = await openAs(browser, "PROJECT_MANAGER");
  await navigateMain(projectManager.page, "Demandes");
  await projectManager.page.getByRole("button", { name: /Nouvelle demande/ }).click();
  let editor = projectManager.page.locator(".demand-editor-form");
  await chooseCombobox(editor, "Projet", "251", "P-251");
  await expect(editor.getByText("Recherche catalogue ERP", { exact: true })).toHaveCount(0);
  await chooseCombobox(editor, "Tâche ERP", "AUT", "210 — AUTOMATISATION E2E");
  await labelled(editor, "Description / contexte de la demande", "textarea").fill(
    "Demande mixte main-d’œuvre + nacelles #496",
  );
  await editor.getByRole("button", { name: "Passer aux lignes multiples" }).click();

  let cards = editor.locator(".request-line-card");
  await expect(cards).toHaveCount(1);
  let assetLine = cards.nth(0);
  await assetLine.getByLabel("Type de besoin — ligne 1").selectOption("ASSET");
  await labelled(assetLine, "Début", "input").fill(d1);
  await labelled(assetLine, "Fin", "input").fill(d2);
  await assetLine.getByLabel("Type d’actif — ligne 1").selectOption(assetTypeId);
  await assetLine.getByLabel("Unité proposée — ligne 1").selectOption(lift63Id);
  await labelled(assetLine, "Budget d’usage (h, optionnel)", "input").fill("4");
  await labelled(assetLine, "Description spécifique", "textarea").fill("Nacelle #63 proposée seulement");

  await editor.getByRole("button", { name: "+ Ajouter une ligne" }).click();
  cards = editor.locator(".request-line-card");
  await expect(cards).toHaveCount(2);
  const secondAssetLine = cards.nth(1);
  await secondAssetLine.getByLabel("Type de besoin — ligne 2").selectOption("ASSET");
  await labelled(secondAssetLine, "Début", "input").fill(d1);
  await labelled(secondAssetLine, "Fin", "input").fill(d2);
  await secondAssetLine.getByLabel("Type d’actif — ligne 2").selectOption(assetTypeId);
  await secondAssetLine.getByLabel("Unité proposée — ligne 2").selectOption(lift64Id);
  await labelled(secondAssetLine, "Budget d’usage (h, optionnel)", "input").fill("2");
  await labelled(secondAssetLine, "Description spécifique", "textarea").fill("Nacelle #64 proposée seulement");

  await editor.getByRole("button", { name: "+ Ajouter une ligne" }).click();
  cards = editor.locator(".request-line-card");
  await expect(cards).toHaveCount(3);
  const aliceLine = cards.nth(2);
  await labelled(aliceLine, "Début", "input").fill(d1);
  await labelled(aliceLine, "Fin", "input").fill(d2);
  await chooseCombobox(aliceLine, "Classe de ressource", "programmeur", "PROGRAMMEUR");
  await chooseCombobox(aliceLine, "Ressource proposée", "ali", "Alice");
  await labelled(aliceLine, "Heures", "input").fill("8");
  await labelled(aliceLine, "Description spécifique", "textarea").fill("Support Alice pour les nacelles");
  await expect(editor.locator(".request-lines-summary")).toContainText("8heure(s) humaines projetées");

  await editor.getByRole("button", { name: "+ Ajouter une ligne" }).click();
  cards = editor.locator(".request-line-card");
  await expect(cards).toHaveCount(4);
  const bobLine = cards.nth(3);
  await labelled(bobLine, "Début", "input").fill(d1);
  await labelled(bobLine, "Fin", "input").fill(d2);
  await chooseCombobox(bobLine, "Classe de ressource", "PROGRAM", "PROGRAMMEUR");
  await chooseCombobox(bobLine, "Ressource proposée", "bob", "Bob");
  await labelled(bobLine, "Heures", "input").fill("8");
  await labelled(bobLine, "Description spécifique", "textarea").fill("Support Bob sans actif associé");

  const summary = editor.locator(".request-lines-summary");
  await expect(summary).toContainText("2ligne(s) main-d’œuvre");
  await expect(summary).toContainText("2ligne(s) actif");
  await expect(summary).toContainText("16heure(s) humaines projetées");

  await editor.getByRole("button", { name: "Créer le brouillon" }).click();
  const createdNotice = projectManager.page.locator(".demand-notice");
  await expect(createdNotice).toContainText("créée en brouillon");
  demandNumber = demandNumberFrom(await createdNotice.textContent());

  const draftResponse = await projectManager.page.request.get(
    "/api/v1/demands/" + encodeURIComponent(demandNumber),
  );
  expect(draftResponse.ok()).toBeTruthy();
  const draft = await draftResponse.json() as {
    lines: Array<{
      line_id: string;
      position: number;
      kind: "WORKFORCE" | "ASSET";
      asset_type_id: string | null;
      proposed_asset_id: string | null;
      proposed_resource_id: string | null;
      estimated_hours: number | null;
    }>;
  };
  const activeAssets = draft.lines.filter((line) => line.kind === "ASSET");
  const activeWorkforce = draft.lines.filter((line) => line.kind === "WORKFORCE");
  expect(activeAssets).toHaveLength(2);
  expect(new Set(activeAssets.map((line) => line.proposed_asset_id))).toEqual(new Set([lift63Id, lift64Id]));
  expect(activeAssets.every((line) => line.asset_type_id === assetTypeId)).toBeTruthy();
  expect(activeWorkforce).toHaveLength(2);
  expect(new Set(activeWorkforce.map((line) => line.proposed_resource_id))).toEqual(new Set(["R-ALICE", "R-BOB"]));
  const extendedAssetLine = [...activeAssets].sort((left, right) => left.position - right.position)[0];
  expect(extendedAssetLine?.line_id).toBeTruthy();
  const extendedAssetLineId = extendedAssetLine.line_id;

  await workflowSelect(projectManager.page, demandNumber);
  await projectManager.page.getByRole("button", { name: "Soumettre", exact: true }).click();
  await expect(projectManager.page.locator(".demand-notice").filter({ hasText: "soumise pour approbation" })).toContainText(
    "soumise pour approbation",
  );
  await closeContext(projectManager.context);

  const coordinator = await openAs(browser, "COORDINATOR");
  await navigateMain(coordinator.page, "Demandes");
  await workflowSelect(coordinator.page, demandNumber);
  await coordinator.page.getByLabel(/Commentaire d’approbation/).fill("Approbation demande mixte #496");
  await coordinator.page.getByRole("button", { name: "Approuver", exact: true }).click();
  await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText(
    "Demande approuvée",
  );

  const approvedDemandResponse = await coordinator.page.request.get(
    `/api/v1/demands/${encodeURIComponent(demandNumber)}`,
  );
  expect(approvedDemandResponse.ok(), await approvedDemandResponse.text()).toBeTruthy();
  const approvedDemand = await approvedDemandResponse.json() as {
    lines: Array<{
      line_id: string;
      position: number;
      kind: "WORKFORCE" | "ASSET";
      proposed_resource_id: string | null;
    }>;
  };
  const approvedWorkforce = approvedDemand.lines.filter((line) => line.kind === "WORKFORCE");
  expect(approvedWorkforce).toHaveLength(2);
  expect(new Set(approvedWorkforce.map((line) => line.proposed_resource_id))).toEqual(
    new Set(["R-ALICE", "R-BOB"]),
  );

  const assetPlanningActions = await coordinator.page.request.get(
    `/api/v1/planning/actions?start=${d1}&end=${d2}&scope=global`,
  );
  expect(assetPlanningActions.ok(), await assetPlanningActions.text()).toBeTruthy();
  const assetAssignments = (await assetPlanningActions.json() as Array<{
    kind: string;
    demand_number: string | null;
    segment_id: string | null;
  }>).filter((row) => row.kind === "ASSIGNMENT" && row.demand_number === demandNumber);
  expect(assetAssignments).toHaveLength(2);
  expect(assetAssignments.every((row) => Boolean(row.segment_id))).toBeTruthy();

  const demandDetailResponse = await coordinator.page.request.get(
    `/api/v1/demands/${encodeURIComponent(demandNumber)}/detail`,
  );
  expect(demandDetailResponse.ok(), await demandDetailResponse.text()).toBeTruthy();
  const demandDetail = await demandDetailResponse.json() as {
    materialized_plan: {
      requirements: Array<{
        segment_id: string;
        source_request_line_id: string | null;
      }>;
    };
  };
  const requirementBySegment = new Map(
    demandDetail.materialized_plan.requirements.map((row) => [row.segment_id, row]),
  );

  for (const action of assetAssignments) {
    const requirement = requirementBySegment.get(String(action.segment_id));
    expect(requirement?.source_request_line_id).toBeTruthy();
    const approvedLine = approvedWorkforce.find(
      (line) => line.line_id === requirement!.source_request_line_id,
    );
    expect(approvedLine?.proposed_resource_id).toBeTruthy();
    const assigned = await coordinator.page.request.post(
      `/api/v1/segments/${encodeURIComponent(String(action.segment_id))}/assign`,
      { data: { resource_id: approvedLine!.proposed_resource_id } },
    );
    expect(assigned.status(), await assigned.text()).toBe(200);
  }

  const materializedAssets = coordinator.page.locator(".asset-detail-row").filter({ hasText: "LIFT496 — Nacelle" });
  await expect(materializedAssets).toHaveCount(2);
  await expect(materializedAssets.nth(0)).toContainText("À réserver");
  await expect(materializedAssets.nth(1)).toContainText("À réserver");
  await expect(materializedAssets.nth(0)).not.toContainText("Nacelle #63");
  await expect(materializedAssets.nth(1)).not.toContainText("Nacelle #64");

  await navigateMain(coordinator.page, "Planning opérationnel");
  await coordinator.page.getByRole("button", { name: /Suivante/ }).click();
  const assetPanel = coordinator.page.locator(".asset-planning-panel");
  await expect(assetPanel.getByRole("heading", { name: "Actifs et réservations" })).toBeVisible();
  const orderedPlanningPanels = await coordinator.page
    .locator(".planning-layout, .asset-planning-panel")
    .evaluateAll((nodes) => nodes.map((node) => (
      node.classList.contains("planning-layout") ? "human" : "assets"
    )));
  expect(orderedPlanningPanels.slice(0, 2)).toEqual(["human", "assets"]);
  const approvedMaster = assetPanel.getByTestId("approved-asset-master-list");
  const approvedDetail = assetPanel.getByTestId("approved-asset-detail");
  const demandRequirementRows = approvedMaster
    .locator(".asset-approved-master-item")
    .filter({ hasText: demandNumber });
  await expect(demandRequirementRows).toHaveCount(2);
  await expect(demandRequirementRows.nth(0)).toContainText("À réserver");
  await expect(demandRequirementRows.nth(1)).toContainText("À réserver");
  await expect(approvedDetail).toContainText("Aucun besoin d'actif sélectionné");

  const requirementSnapshotResponse = await coordinator.page.request.get(
    "/api/v1/planning/snapshot?start=" + d1 + "&end=" + d5 + "&scope=global",
  );
  expect(requirementSnapshotResponse.ok()).toBeTruthy();
  const requirementSnapshot = await requirementSnapshotResponse.json() as {
    asset_requirements: Array<{
      requirement_id: string;
      demand_number: string;
      source_request_line_id: string;
    }>;
  };
  const extendedRequirementId = requirementSnapshot.asset_requirements.find(
    (row) => row.demand_number === demandNumber && row.source_request_line_id === extendedAssetLineId,
  )?.requirement_id ?? "";
  expect(extendedRequirementId).not.toBe("");
  const secondRequirementId = requirementSnapshot.asset_requirements.find(
    (row) => row.demand_number === demandNumber && row.requirement_id !== extendedRequirementId,
  )?.requirement_id ?? "";
  expect(secondRequirementId).not.toBe("");

  const aliceRow = coordinator.page.locator(".resource-row").filter({ hasText: "Alice" }).first();
  const bobRow = coordinator.page.locator(".resource-row").filter({ hasText: "Bob" }).first();
  let aliceShift = aliceRow.locator(".shift-card").filter({ hasText: demandNumber }).first();
  let bobShift = bobRow.locator(".shift-card").filter({ hasText: demandNumber }).first();
  await expect(aliceShift).toBeVisible();
  await expect(bobShift).toBeVisible();
  await expect(aliceShift).not.toContainText("Nacelle #63");
  await expect(bobShift).not.toContainText("Nacelle #63");

  await approvedMaster.locator(
    `.asset-approved-master-item[data-requirement-id="${extendedRequirementId}"]`,
  ).click();
  let extendedRequirement = approvedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${extendedRequirementId}"]`,
  );
  await expect(extendedRequirement).toBeVisible();
  await extendedRequirement.getByRole("combobox").first().selectOption(lift63Id);
  await expect(extendedRequirement).toContainText("Fenêtre autorisée");
  await extendedRequirement.getByLabel(/Date début réelle/).fill(d1);
  await extendedRequirement.getByLabel(/Date fin réelle/).fill(d1);
  await extendedRequirement.getByRole("button", { name: "Enregistrer la réservation" }).click();
  await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Réservation enregistrée");

  extendedRequirement = approvedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${extendedRequirementId}"]`,
  );
  await expect(extendedRequirement.getByText("Dates réservées")).toBeVisible();
  await expect(extendedRequirement).toContainText(`${d1} → ${d1}`);
  const extendedOperator = extendedRequirement.getByLabel("Opérateur");
  await expect(extendedOperator.locator('option[value="R-ALICE"]')).toBeAttached();
  const chooseRequirement = (id: string) => approvedMaster
    .locator(`.asset-approved-master-item[data-requirement-id="${id}"]`).click();
  const draftCard = approvedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${secondRequirementId}"]`,
  );
  const draftUnit = draftCard.getByRole("combobox").first();
  const draftStart = draftCard.getByLabel(/Date début réelle/);
  const draftEnd = draftCard.getByLabel(/Date fin réelle/);
  const snapshotPath = `/api/v1/planning/snapshot?start=${d1}&end=${d5}&scope=global`;
  const operatorPath = `/api/v1/assets/requirements/${extendedRequirementId}/operator`;
  const candidatesPath = `/api/v1/assets/requirements/${secondRequirementId}/reservation-candidates`;
  const saveDraft = draftCard.getByRole("button", { name: "Enregistrer la réservation" });
  const draftReservationPath = `/api/v1/assets/requirements/${secondRequirementId}/reservation`;
  async function selectReservationDraft() {
    await chooseRequirement(secondRequirementId);
    await expect(draftUnit).toHaveValue("");
    await draftUnit.selectOption(lift64Id);
    await draftEnd.fill(d2);
    await draftStart.fill(d2);
    await expect(saveDraft).toBeEnabled();
  }

  await test.step("A genuine operator refresh preserves the other requirement's draft in both response orders", async () => {
    for (const editBeforeRefresh of [false, true]) {
      const before = await coordinator.page.request.get(snapshotPath);
      expect(before.status()).toBe(200);
      type Snapshot = {
        planning_version: number;
        asset_requirements: Array<{ requirement_id: string; eligible_asset_ids: string[] }>;
      };
      const previous = await before.json() as Snapshot;
      const secondBefore = previous.asset_requirements.find((row) => row.requirement_id === secondRequirementId)!;
      expect(secondBefore.eligible_asset_ids).toContain(lift64Id);
      let respond!: (version: number) => void;
      let release!: () => void;
      const arrived = new Promise<number>((resolve) => { respond = resolve; });
      const held = new Promise<void>((resolve) => { release = resolve; });
      let secondMutations = 0;
      const countMutation = (request: { method(): string; url(): string }) => {
        if (request.method() === "PUT" && new URL(request.url()).pathname === draftReservationPath) {
          secondMutations++;
        }
      };
      coordinator.page.on("request", countMutation);
      await coordinator.page.route(`**${operatorPath}`, async (route) => {
        const actual = await route.fetch();
        expect(actual.status()).toBe(200);
        const payload = await actual.json();
        expect(payload.qualification_state).toBe("SATISFIED");
        respond(payload.planning_version);
        await held;
        await route.fulfill({ response: actual });
      }, { times: 1 });
      try {
        await extendedOperator.selectOption("R-ALICE");
        await extendedRequirement.getByRole("button", { name: "Enregistrer l’opérateur" }).click();
        const version = await arrived;
        expect(version).toBeGreaterThan(previous.planning_version);
        if (editBeforeRefresh) {
          await selectReservationDraft();
          await coordinator.page.route((url) => url.pathname === "/api/v1/planning/snapshot", async (route) => {
            const actual = await route.fetch();
            expect(actual.status()).toBe(200);
            const snapshot = await actual.json() as Snapshot;
            const row = snapshot.asset_requirements.find((item) => item.requirement_id === secondRequirementId)!;
            expect(row).toEqual(secondBefore);
            expect(row.eligible_asset_ids.length).toBeGreaterThan(1);
            // Deliver the same eligible IDs in a different order.
            row.eligible_asset_ids.reverse();
            await route.fulfill({ response: actual, json: snapshot });
          }, { times: 1 });
        }
        const refreshed = coordinator.page.waitForResponse((response) => (
          new URL(response.url()).pathname === "/api/v1/planning/snapshot"
          && response.request().method() === "GET"
        ), { timeout: 10_000 });
        const rechecked = editBeforeRefresh ? coordinator.page.waitForResponse((response) => (
          new URL(response.url()).pathname === candidatesPath
          && new URL(response.url()).searchParams.get("start_date") === d2
          && new URL(response.url()).searchParams.get("end_date") === d2
        ), { timeout: 10_000 }) : null;
        release();
        const snapshot = await (await refreshed).json() as Snapshot;
        expect(snapshot.planning_version).toBe(version);
        const refreshedRow = snapshot.asset_requirements.find((row) => row.requirement_id === secondRequirementId)!;
        expect({ ...refreshedRow, eligible_asset_ids: [...refreshedRow.eligible_asset_ids].sort() }).toEqual({
          ...secondBefore, eligible_asset_ids: [...secondBefore.eligible_asset_ids].sort(),
        });
        await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Opérateur qualifiant enregistré");
        if (rechecked) {
          expect((await (await rechecked).json()).eligible_asset_ids).toContain(lift64Id);
        } else {
          await expect(extendedRequirement).toContainText("Qualification satisfaite");
          await selectReservationDraft();
        }
        await expect(draftUnit).toHaveValue(lift64Id);
        await expect(draftStart).toHaveValue(d2);
        await expect(draftEnd).toHaveValue(d2);
        await expect(saveDraft).toBeEnabled();
        expect(secondMutations).toBe(0);
        if (!editBeforeRefresh) {
          await chooseRequirement(extendedRequirementId);
          await expect(extendedRequirement.getByLabel(/Date fin réelle/)).toHaveValue(d1);
          await extendedOperator.selectOption("");
          await extendedRequirement.getByRole("button", { name: "Enregistrer l’opérateur" }).click();
          await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Opérateur qualifiant retiré");
          await expect(extendedRequirement).toContainText("Qualification manquante");
        }
      } finally {
        release();
        coordinator.page.off("request", countMutation);
      }
    }
  });

  await test.step("A genuine exclusion for the edited window clears its now-ineligible unit", async () => {
    const form = assetPanel.locator(".asset-unavailability-form");
    await labelled(form, "Actif", "select").selectOption(lift64Id);
    await labelled(form, "Début", "input").fill(d2);
    await labelled(form, "Fin", "input").fill(d2);
    await labelled(form, "Raison", "input").fill("Contrôle disponibilité brouillon #496");
    const candidates = coordinator.page.waitForResponse((response) => (
      new URL(response.url()).pathname === candidatesPath
      && new URL(response.url()).searchParams.get("end_date") === d2
    ), { timeout: 10_000 });
    await form.getByRole("button", { name: "Ajouter l’indisponibilité" }).click();
    const response = await candidates;
    expect(response.status()).toBe(200);
    expect((await response.json()).eligible_asset_ids).not.toContain(lift64Id);
    await expect(draftUnit).toHaveValue("");
    await expect(draftEnd).toHaveCount(0);
    await expect(draftCard.getByRole("button", { name: "Libérer" })).toBeDisabled();
    const exclusion = assetPanel.locator(".asset-unavailability-list article")
      .filter({ hasText: "Contrôle disponibilité brouillon #496" });
    await exclusion.getByRole("button", { name: "Retirer" }).click();
    await expect(exclusion).toHaveCount(0);
    await chooseRequirement(extendedRequirementId);
  });

  await approvedMaster.locator(
    `.asset-approved-master-item[data-requirement-id="${secondRequirementId}"]`,
  ).click();
  const secondRequirement = approvedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${secondRequirementId}"]`,
  );
  await expect(secondRequirement).toContainText("À réserver");
  await secondRequirement.getByRole("combobox").first().selectOption(lift64Id);
  await secondRequirement.getByLabel(/Date début réelle/).fill(d1);
  await secondRequirement.getByLabel(/Date fin réelle/).fill(d1);
  await secondRequirement.getByRole("button", { name: "Enregistrer la réservation" }).click();
  await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Réservation enregistrée");

  const secondAllocated = approvedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${secondRequirementId}"]`,
  );
  const secondCurrentAllocation = secondAllocated
    .locator(".asset-current-allocation")
    .filter({ hasText: "NAC-64" })
    .first();
  await expect(secondCurrentAllocation).toContainText("Nacelle #64");
  const operatorSelect = secondAllocated.getByLabel("Opérateur");
  await expect(operatorSelect.locator('option[value="R-ALICE"]')).toBeAttached();
  await operatorSelect.selectOption("R-ALICE");
  await secondAllocated.getByRole("button", { name: "Enregistrer l’opérateur" }).click();
  await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Opérateur qualifiant enregistré");

  aliceShift = aliceRow.locator(".shift-card").filter({ hasText: demandNumber }).first();
  bobShift = bobRow.locator(".shift-card").filter({ hasText: demandNumber }).first();
  // Resource-level vehicle assignments from other acceptance scenarios may
  // legitimately be inherited onto Alice's shift. This scenario only proves
  // that its Nacelle reservations are not linked as human-shift assets.
  await expect(aliceShift).not.toContainText("Nacelle #63");
  await expect(aliceShift).not.toContainText("Nacelle #64");
  await expect(bobShift).not.toContainText("Nacelle #63");
  await expect(bobShift).not.toContainText("Nacelle #64");

  await aliceShift.locator(".shift-card-main").click();
  const shiftAssetPopup = coordinator.page.getByRole("dialog", { name: "Modifier le quart" });
  const shiftAssetRegion = shiftAssetPopup.getByRole("region", { name: "Actif" });
  await expect(shiftAssetRegion).toContainText("Aucun actif associé");
  const relatedAssets = shiftAssetRegion.locator(".shift-related-assets");
  const relatedHeading = relatedAssets.locator("strong").first();
  const nacelle63Reservation = relatedAssets.locator("div").filter({ hasText: "Nacelle #63" }).first();
  const nacelle64Reservation = relatedAssets.locator("div").filter({ hasText: "Nacelle #64" }).first();
  await expect(nacelle63Reservation).toContainText("Héritée de la demande");
  await expect(nacelle64Reservation).toContainText("Réservation de la demande");
  await expect(relatedHeading).toHaveText("Réservations liées ou héritées");

  await expect(shiftAssetRegion.getByRole("button", { name: "Assigner un actif" })).toBeVisible();
  await shiftAssetPopup.getByRole("button", { name: "Fermer" }).click();

  await draftUnit.selectOption(lift65Id);
  await expect(saveDraft).toBeEnabled();
  const latest = await coordinator.page.request.get(snapshotPath);
  expect(latest.status()).toBe(200);
  const externalReservation = await coordinator.page.request.put(draftReservationPath, {
    headers: { "Idempotency-Key": "e2e-496-external-reservation-window" },
    data: {
      asset_id: lift64Id,
      start_date: d1,
      end_date: d2,
      expected_planning_version: (await latest.json()).planning_version,
    },
  });
  expect(externalReservation.status(), await externalReservation.text()).toBe(200);

  const unavailabilityForm = assetPanel.locator(".asset-unavailability-form");
  await labelled(unavailabilityForm, "Actif", "select").selectOption("A-LIFT-2");
  await labelled(unavailabilityForm, "Début", "input").fill(d4);
  await labelled(unavailabilityForm, "Fin", "input").fill(d4);
  await labelled(unavailabilityForm, "Raison", "input").fill("Entretien E2E");
  const maintenance = assetPanel.locator(".asset-unavailability-list article").filter({ hasText: "Entretien E2E" }).first();
  await test.step("A changed persisted reservation replaces the unsaved draft", async () => {
    // A stale mutation refreshes the old view without overwriting the other reservation.
    await unavailabilityForm.getByRole("button", { name: "Ajouter l’indisponibilité" }).click();
    await expect(assetPanel.locator(".asset-planning-feedback")).toContainText("Le planning a changé");
    await expect(maintenance).toHaveCount(0);
    await expect(draftUnit).toHaveValue(lift64Id);
    await expect(draftStart).toHaveValue(d1);
    await expect(draftEnd).toHaveValue(d2);
    await expect(saveDraft).toBeDisabled();
    await draftEnd.fill(d1);
    await saveDraft.click();
    await expect(secondCurrentAllocation).toContainText(`${d1} → ${d1}`);
  });
  await unavailabilityForm.getByRole("button", { name: "Ajouter l’indisponibilité" }).click();
  await expect(maintenance).toContainText("NAC-02 — Nacelle 02");
  await maintenance.getByRole("button", { name: "Retirer" }).click();
  await expect(assetPanel.locator(".asset-unavailability-list article").filter({ hasText: "Entretien E2E" })).toHaveCount(0);

  const conflictCreated = await coordinator.page.request.post("/api/v1/demands", {
    data: {
      project_number: "P-251",
      priority: "Normale",
      description: "Deuxième besoin d’actif en conflit #496",
      lines: [{
        position: 0,
        kind: "ASSET",
        required_resource_class: null,
        required_competency_ids: [],
        desired_start: d1,
        desired_end: d2,
        desired_active_days: null,
        estimated_hours: null,
        work_package_ref: null,
        task_code: "210",
        proposed_resource_id: null,
        asset_type_id: assetTypeId,
        proposed_asset_id: null,
        confirmation: "Confirmée",
        description: "Conflit exclusif attendu",
      }],
      submit: true,
    },
  });
  expect(conflictCreated.status(), await conflictCreated.text()).toBe(201);
  const conflictNumber = (await conflictCreated.json()).demand_number as string;
  const approvalSnapshot = await coordinator.page.request.get(
    "/api/v1/planning/snapshot?start=" + d1 + "&end=" + d5 + "&scope=global",
  );
  expect(approvalSnapshot.ok()).toBeTruthy();
  const approvalVersion = (await approvalSnapshot.json()).planning_version as number;
  const conflictApproved = await coordinator.page.request.post(
    "/api/v1/demands/" + encodeURIComponent(conflictNumber) + "/approve",
    { data: { comment: "Approbation conflit actif #496", expected_planning_version: approvalVersion } },
  );
  expect(conflictApproved.status(), await conflictApproved.text()).toBe(200);

  await coordinator.page.reload();
  await navigateMain(coordinator.page, "Planning opérationnel");
  await coordinator.page.getByRole("button", { name: "Aujourd’hui", exact: true }).click();
  await coordinator.page.getByRole("button", { name: /Suivante/ }).click();
  const refreshedAssetPanel = coordinator.page.locator(".asset-planning-panel");
  const refreshedMaster = refreshedAssetPanel.getByTestId("approved-asset-master-list");
  const refreshedDetail = refreshedAssetPanel.getByTestId("approved-asset-detail");
  const conflictRow = refreshedMaster.locator(".asset-approved-master-item").filter({ hasText: conflictNumber }).first();
  await expect(conflictRow).toBeVisible();
  await expect(conflictRow).toContainText("À réserver");
  await conflictRow.click();
  let conflictCard = refreshedDetail.locator(".asset-requirement-card").filter({ hasText: conflictNumber }).first();
  await expect(conflictCard).toBeVisible();
  const conflictUnitSelect = conflictCard.getByRole("combobox").first();
  await expect(conflictUnitSelect.locator(`option[value="${lift63Id}"]`)).toHaveCount(0);
  await expect(conflictUnitSelect.locator(`option[value="${lift65Id}"]`)).toHaveCount(1);

  conflictCard = refreshedDetail.locator(".asset-requirement-card").filter({ hasText: conflictNumber }).first();
  await conflictCard.getByRole("combobox").first().selectOption(lift65Id);
  await conflictCard.getByRole("button", { name: "Enregistrer la réservation" }).click();
  await expect(refreshedAssetPanel.locator(".asset-planning-feedback")).toContainText("Réservation enregistrée");
  await expect(
    refreshedDetail.locator(".asset-requirement-card").filter({ hasText: conflictNumber }).first(),
  ).toContainText("Nacelle #65");

  await refreshedMaster.locator(`.asset-approved-master-item[data-requirement-id="${extendedRequirementId}"]`).click();
  const changingRequirement = refreshedDetail.locator(
    `.asset-requirement-card[data-requirement-id="${extendedRequirementId}"]`,
  );
  const changingEnd = changingRequirement.getByLabel(/Date fin réelle/);
  const saveChanging = changingRequirement.getByRole("button", { name: "Enregistrer la réservation" });
  await expect(changingEnd).toHaveValue(d1);
  await changingEnd.fill(d2);
  await expect(saveChanging).toBeEnabled();

  const editorContext = await openAs(browser, "PROJECT_MANAGER");
  await navigateMain(editorContext.page, "Demandes");
  const demandCard = editorContext.page.locator(".demand-card").filter({ hasText: demandNumber }).first();
  await demandCard.click();
  editor = editorContext.page.locator(".demand-editor-form");
  await expect(editor.getByRole("heading", { name: demandNumber })).toBeVisible();
  assetLine = editor.locator(".request-line-card").nth(0);
  await expect(assetLine.getByLabel("Type de besoin — ligne 1")).toHaveValue("ASSET");
  await labelled(assetLine, "Fin", "input").fill(d3);
  await editor.getByRole("button", { name: "Enregistrer les modifications" }).click();
  await expect(editorContext.page.locator(".demand-notice")).toContainText("doit être approuvée de nouveau");
  await closeContext(editorContext.context);

  const reapprover = await openAs(browser, "COORDINATOR");
  await navigateMain(reapprover.page, "Demandes");
  await workflowSelect(reapprover.page, demandNumber);
  await reapprover.page.getByLabel(/Commentaire d’approbation/).fill("Réapprobation actif étendu #496");
  await reapprover.page.getByRole("button", { name: "Approuver", exact: true }).click();
  await expect(reapprover.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" })).toContainText(
    "Demande approuvée",
  );
  const preserved63 = reapprover.page.locator(".asset-detail-row").filter({ hasText: "Nacelle #63" }).first();
  const preserved64 = reapprover.page.locator(".asset-detail-row").filter({ hasText: "Nacelle #64" }).first();
  await expect(preserved63).toContainText(d1 + " → " + d3);
  await expect(preserved63).toContainText("NAC-63 · verrouillée");
  await expect(preserved64).toContainText("NAC-64 · verrouillée");
  await test.step("Reapproval changes the same requirement's reservation boundaries", async () => {
    const refreshForm = refreshedAssetPanel.locator(".asset-unavailability-form");
    await labelled(refreshForm, "Actif", "select").selectOption("A-LIFT-2");
    await labelled(refreshForm, "Début", "input").fill(d4);
    await labelled(refreshForm, "Fin", "input").fill(d4);
    await labelled(refreshForm, "Raison", "input").fill("Contrôle fenêtre réapprouvée #496");
    await refreshForm.getByRole("button", { name: "Ajouter l’indisponibilité" }).click();
    const boundaryRefresh = refreshedAssetPanel.locator(".asset-unavailability-list article")
      .filter({ hasText: "Contrôle fenêtre réapprouvée #496" });
    await expect(refreshedAssetPanel.locator(".asset-planning-feedback")).toContainText("Le planning a changé");
    await expect(boundaryRefresh).toHaveCount(0);
    await expect(changingRequirement).toContainText(`Fenêtre autorisée ${d1} → ${d3}`);
    await expect(changingEnd).toHaveValue(d1);
    await expect(saveChanging).toBeDisabled();
  });
  await closeContext(coordinator.context);
  await closeContext(reapprover.context);
});

test("draft demand exposes primary submit and cancel actions and direct cancel succeeds", async ({ browser }) => {
  const { d1 } = acceptanceDates();
  const requester = await openAs(browser, "PROJECT_MANAGER");
  const editor = await createDemand(requester.page, {
    start: d1,
    end: d1,
    hours: "8",
    activeDays: "1",
    description: "Demande brouillon annulation directe #506",
  });
  await editor.getByRole("button", { name: "Créer le brouillon" }).click();
  const createdNotice = requester.page.locator(".demand-notice");
  await expect(createdNotice).toContainText("créée en brouillon");
  const number = demandNumberFrom(await createdNotice.textContent());

  const detail = requester.page.locator(`.demand-detail-context[data-demand-number="${number}"]`);
  const primaryActions = requester.page.getByTestId("demand-header-actions").getByTestId("primary-demand-actions");
  await expect(primaryActions).toBeVisible();
  const submit = primaryActions.getByRole("button", { name: "Soumettre", exact: true });
  const cancel = primaryActions.getByRole("button", { name: "Annuler la demande", exact: true });
  await expect(submit).toBeVisible();
  await expect(submit).toBeEnabled();
  await expect(cancel).toBeVisible();
  await expect(cancel).toBeEnabled();

  requester.page.once("dialog", (dialog) => dialog.accept());
  await cancel.click();
  await expect(detail.locator(".demand-detail-statuses")).toContainText("Annulée");
  await expect(detail.locator(".error-panel")).toHaveCount(0);
  await expect(requester.page.getByTestId("demand-header-actions").getByTestId("primary-demand-actions")).toHaveCount(0);
  await closeContext(requester.context);
});

test("materialized demand cancellation is requested, reviewed, rejected or accepted through React", async ({ browser }) => {
  test.setTimeout(180_000);
  const { d5 } = acceptanceDates();

  const requester = await openAs(browser, "PROJECT_MANAGER");
  const editor = await createDemand(requester.page, {
    start: d5,
    end: d5,
    hours: "8",
    activeDays: "1",
    description: "Demande dédiée annulation matérialisée #399D",
    proposedResource: "Alice",
  });
  await editor.getByRole("button", { name: "Créer le brouillon" }).click();
  const createdNotice = requester.page.locator(".demand-notice");
  await expect(createdNotice).toContainText("créée en brouillon");
  const cancellationDemand = demandNumberFrom(await createdNotice.textContent());

  await periodsSelect(requester.page, cancellationDemand);
  await requester.page.getByRole("button", { name: /Période cumulative/ }).click();
  const materializedPeriod = requester.page.locator(".period-card.cumulative").first();
  await labelled(materializedPeriod, "Début", "input").fill(d5);
  await labelled(materializedPeriod, "Fin", "input").fill(d5);
  await labelled(materializedPeriod, "Heures totales", "input").fill("8");
  await expect(materializedPeriod.getByText("Quantité effective", { exact: true })).toBeVisible();
  await expect(materializedPeriod.getByText("Ressources simultanées", { exact: true })).toHaveCount(0);
  await labelled(materializedPeriod, "Jours actifs souhaités", "input").fill("1");
  await labelled(materializedPeriod, "Mode de confirmation", "select").selectOption("EXPLICIT");
  await labelled(materializedPeriod, "Confirmation propre", "select").selectOption("Confirmée");
  await labelled(materializedPeriod, "Mode de ressource", "select").selectOption("EXPLICIT");
  const materializedResource = periodSelect(materializedPeriod, "Ressource spécifique");
  await materializedResource.selectOption("R-ALICE");
  await expect(materializedResource).toHaveValue("R-ALICE");
  await requester.page.getByRole("button", { name: "Enregistrer les périodes" }).click();
  await expect(
    requester.page.locator(".demand-notice").filter({ hasText: "Périodes enregistrées." }).first(),
  ).toHaveText("Périodes enregistrées.");

  await workflowSelect(requester.page, cancellationDemand);
  await requester.page.getByRole("button", { name: "Soumettre", exact: true }).click();
  await expect(requester.page.locator(".demand-notice").filter({ hasText: "soumise pour approbation" }).first()).toContainText("soumise pour approbation");

  const approver = await openAs(browser, "COORDINATOR");
  await workflowSelect(approver.page, cancellationDemand);
  await approver.page.getByLabel(/Commentaire d’approbation/).fill("Matérialiser le plan #399D");
  await approver.page.getByRole("button", { name: "Approuver", exact: true }).click();
  await expect(approver.page.locator(".demand-notice").filter({ hasText: "Demande approuvée" }).first()).toContainText("Demande approuvée");
  const cancellationActions = await approver.page.request.get(
    `/api/v1/planning/actions?start=${d5}&end=${d5}&scope=global`,
  );
  expect(cancellationActions.ok(), await cancellationActions.text()).toBeTruthy();
  const cancellationAssignment = (await cancellationActions.json() as Array<any>).find(
    (row) => row.kind === "ASSIGNMENT" && row.demand_number === cancellationDemand,
  );
  expect(cancellationAssignment).toBeTruthy();
  const cancellationAssigned = await approver.page.request.post(
    `/api/v1/segments/${encodeURIComponent(String(cancellationAssignment.segment_id))}/assign`,
    { data: { resource_id: "R-ALICE" } },
  );
  expect(cancellationAssigned.status(), await cancellationAssigned.text()).toBe(200);
  await navigateMain(approver.page, "Planning opérationnel");
  await approver.page.getByRole("button", { name: /Suivante/ }).click();
  await approver.page.getByRole("button", { name: /^Filtres/ }).click();
  await approver.page.getByLabel("Recherche").fill(cancellationDemand);
  await expect(approver.page.locator(".shift-card")).not.toHaveCount(0);
  await closeContext(approver.context);

  await requester.page.reload();
  await workflowSelect(requester.page, cancellationDemand);
  await expect(requester.page.getByRole("button", { name: "Annuler la demande", exact: true })).toHaveCount(0);
  const requestCancellation = requester.page.getByRole("button", { name: "Demander l’annulation", exact: true });
  await expect(requestCancellation).toBeDisabled();

  const cancellationReason = requester.page.getByLabel("Raison de la demande d’annulation (requise)");
  await cancellationReason.fill("Mandat retiré par le client");
  const requestEditor = requester.page.locator(".demand-editor-form");
  const description = labelled(requestEditor, "Description / contexte de la demande", "textarea");
  await description.fill("Modification locale non enregistrée avant annulation");
  await expect(requestCancellation).toBeDisabled();
  await expect(
    requester.page.getByText("Enregistre les modifications avant de poursuivre.", { exact: true }),
  ).toBeVisible();

  await requester.page.reload();
  await workflowSelect(requester.page, cancellationDemand);
  await requester.page.getByLabel("Raison de la demande d’annulation (requise)").fill("Mandat retiré par le client");

  const concurrentEditor = await openAs(browser, "PROJECT_MANAGER");
  await openDemandDetail(concurrentEditor.page, cancellationDemand);
  const concurrentForm = concurrentEditor.page.locator(".demand-editor-form");
  await labelled(concurrentForm, "Description / contexte de la demande", "textarea").fill(
    "Modification concurrente #399D",
  );
  await concurrentForm.getByRole("button", { name: "Enregistrer les modifications" }).click();
  await expect(concurrentEditor.page.locator(".demand-notice").filter({ hasText: "Modification enregistrée" }).first()).toContainText("Modification enregistrée");
  await closeContext(concurrentEditor.context);

  await requester.page.getByRole("button", { name: "Demander l’annulation", exact: true }).click();
  await expect(requester.page.locator(".error-panel")).toContainText("demand_version_conflict");

  await requester.page.reload();
  await workflowSelect(requester.page, cancellationDemand);
  await requester.page.getByLabel("Raison de la demande d’annulation (requise)").fill("Mandat retiré par le client");
  await requester.page.getByRole("button", { name: "Demander l’annulation", exact: true }).click();
  await expect(requester.page.getByTestId("cancellation-pending-state")).toContainText("Annulation demandée");
  await expect(requester.page.getByTestId("detail-cancellation-pending")).toContainText("Annulation demandée");
  await expect(
    requester.page.locator(".demand-card").filter({ hasText: cancellationDemand }).getByTestId("demand-cancellation-pending"),
  ).toContainText("Annulation demandée");
  await expect(requester.page.getByRole("button", { name: "Demander l’annulation", exact: true })).toHaveCount(0);
  await expect(requester.page.getByRole("button", { name: "Annuler la demande", exact: true })).toHaveCount(0);

  const coordinator = await openAs(browser, "COORDINATOR");
  await workflowSelect(coordinator.page, cancellationDemand);
  await expect(coordinator.page.getByTestId("cancellation-pending-state")).toBeVisible();
  await coordinator.page.getByRole("button", { name: "Traiter l’annulation", exact: true }).click();
  const review = coordinator.page.getByTestId("cancellation-review");
  await expect(review).toContainText("Planning qui sera libéré");
  await expect(review).toContainText("Plan humain");
  await coordinator.page.getByLabel("Commentaire de résolution (requis)").fill("Plan encore requis cette semaine");
  await coordinator.page.getByRole("button", { name: "Refuser", exact: true }).click();
  await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "planning actif est conservé" }).first()).toContainText("planning actif est conservé");

  await navigateMain(coordinator.page, "Planning opérationnel");
  await coordinator.page.getByRole("button", { name: /Suivante/ }).click();
  await coordinator.page.getByRole("button", { name: /^Filtres/ }).click();
  await coordinator.page.getByLabel("Recherche").fill(cancellationDemand);
  await expect(coordinator.page.locator(".shift-card")).not.toHaveCount(0);

  await requester.page.reload();
  await workflowSelect(requester.page, cancellationDemand);
  await requester.page.getByLabel("Raison de la demande d’annulation (requise)").fill("Annulation confirmée par le client");
  await requester.page.getByRole("button", { name: "Demander l’annulation", exact: true }).click();
  await expect(requester.page.getByTestId("cancellation-pending-state")).toBeVisible();

  await navigateMain(coordinator.page, "Demandes");
  await workflowSelect(coordinator.page, cancellationDemand);
  await coordinator.page.getByRole("button", { name: "Traiter l’annulation", exact: true }).click();
  await expect(coordinator.page.getByTestId("cancellation-review")).toContainText("Planning qui sera libéré");
  await coordinator.page.getByLabel("Commentaire de résolution (requis)").fill("Annulation approuvée #399D");
  await coordinator.page.getByRole("button", { name: "Annuler la demande et libérer le planning", exact: true }).click();
  await expect(coordinator.page.locator(".demand-notice").filter({ hasText: "Planning libéré" }).first()).toContainText("Planning libéré");
  await expect(coordinator.page.locator(".demand-detail-statuses")).toContainText("Annulée");
  await expect(coordinator.page.getByTestId("detail-cancellation-pending")).toHaveCount(0);

  await navigateMain(coordinator.page, "Planning opérationnel");
  await coordinator.page.getByRole("button", { name: /Suivante/ }).click();
  await coordinator.page.getByRole("button", { name: /^Filtres/ }).click();
  await coordinator.page.getByLabel("Recherche").fill(cancellationDemand);
  await expect(coordinator.page.locator(".shift-card")).toHaveCount(0);

  await closeContext(coordinator.context);
  await closeContext(requester.context);
});

test("#794/708B schedule communication preview hides Quick Shift provenance and shows assigned asset", async ({ browser }) => {
  const { d1 } = acceptanceDates();
  const { context, page } = await openAs(browser, "COORDINATOR");
  let allocationId: string | null = null;
  let approvalScopeId: string | null = null;
  let mappedAssetTypeId: string | null = null;
  let approvalScopeMappingAdded = false;

  try {
    const created = await page.request.post("/api/v1/quick-shifts", {
      headers: { "Idempotency-Key": "issue-794-communication-preview" },
      data: {
        project_number: "P-251",
        technician: "Alice",
        day: d1,
        hours: 1,
        confirmation: "Confirmée",
      },
    });
    expect(created.status(), await created.text()).toBe(201);
    const payload = await created.json() as {
      segment_id: string;
      allocation_id: string;
    };
    allocationId = payload.allocation_id;

    const segment = await page.request.get(
      "/api/v1/segments/" + encodeURIComponent(payload.segment_id),
    );
    expect(segment.ok(), await segment.text()).toBeTruthy();
    const segmentPayload = await segment.json() as {
      origin: string;
      description: string;
    };
    expect(segmentPayload.origin).toBe("QUICK_SHIFT");
    expect(segmentPayload.description).toBe("Quart rapide");

    const candidatesResponse = await page.request.get(
      "/api/v1/assets/shifts/"
        + encodeURIComponent(allocationId)
        + "/assignment/candidates",
    );
    expect(candidatesResponse.ok(), await candidatesResponse.text()).toBeTruthy();
    const candidatesPayload = await candidatesResponse.json() as {
      planning_version: number;
      candidates: Array<{
        id: string;
        code: string;
        label: string;
        asset_type_id: string;
        asset_type_label: string;
        allowed: boolean;
        available: boolean;
        selection_mode: string;
      }>;
    };
    const communicationAsset = candidatesPayload.candidates.find(
      (candidate) => (
        candidate.allowed
        && candidate.available
        && candidate.selection_mode === "ASSIGN"
      ),
    );
    expect(communicationAsset).toBeTruthy();
    mappedAssetTypeId = communicationAsset!.asset_type_id;

    const approvalAdmin = await openAs(browser, "ADMIN");
    try {
      const scopesResponse = await approvalAdmin.page.request.get(
        "/api/v1/admin/approval-scopes",
      );
      expect(scopesResponse.ok(), await scopesResponse.text()).toBeTruthy();
      const scopes = await scopesResponse.json() as Array<{
        id: string;
        code: string;
        active: boolean;
        version: number;
        asset_type_ids: string[];
      }>;
      const assetApprovalScope = scopes.find(
        (scope) => scope.active && scope.code === "AUTOMATION",
      );
      expect(assetApprovalScope).toBeTruthy();
      approvalScopeId = assetApprovalScope!.id;

      if (!assetApprovalScope!.asset_type_ids.includes(mappedAssetTypeId)) {
        const mapped = await approvalAdmin.page.request.put(
          "/api/v1/admin/approval-scopes/"
            + encodeURIComponent(assetApprovalScope!.id)
            + "/asset-types/"
            + encodeURIComponent(mappedAssetTypeId),
          {
            data: { expected_version: assetApprovalScope!.version },
          },
        );
        expect(mapped.status(), await mapped.text()).toBe(200);
        approvalScopeMappingAdded = true;
      }
    } finally {
      await closeContext(approvalAdmin.context);
    }

    const refreshedCandidatesResponse = await page.request.get(
      "/api/v1/assets/shifts/"
        + encodeURIComponent(allocationId)
        + "/assignment/candidates",
    );
    expect(
      refreshedCandidatesResponse.ok(),
      await refreshedCandidatesResponse.text(),
    ).toBeTruthy();
    const refreshedCandidatesPayload = await refreshedCandidatesResponse.json() as typeof candidatesPayload;
    const refreshedCommunicationAsset = refreshedCandidatesPayload.candidates.find(
      (candidate) => candidate.id === communicationAsset!.id,
    );
    expect(refreshedCommunicationAsset).toBeTruthy();
    expect(refreshedCommunicationAsset!.asset_type_id).toBe(mappedAssetTypeId);
    expect(refreshedCommunicationAsset!.allowed).toBeTruthy();
    expect(refreshedCommunicationAsset!.available).toBeTruthy();
    expect(refreshedCommunicationAsset!.selection_mode).toBe("ASSIGN");

    const assignedAsset = await page.request.put(
      "/api/v1/assets/shifts/"
        + encodeURIComponent(allocationId)
        + "/assignment",
      {
        headers: { "Idempotency-Key": "708b-communication-asset-assignment" },
        data: {
          asset_id: refreshedCommunicationAsset!.id,
          asset_requirement_id: null,
          expected_planning_version: refreshedCandidatesPayload.planning_version,
        },
      },
    );
    expect(assignedAsset.status(), await assignedAsset.text()).toBe(200);

    await navigateMain(page, "Communications");
    await page.getByLabel("Semaine du").fill(d1);
    await page.getByRole("button", { name: "Générer la prévisualisation" }).click();

    const draft = page.locator(".draft-card").filter({ hasText: "Projet P-251" }).first();
    await expect(draft).toBeVisible();
    const body = draft.locator("textarea");
    await expect(body).not.toHaveValue(/Quart rapide/i);
    await expect(body).not.toHaveValue(/Quick Shift/i);
    await expect(body).toHaveValue(/Travaux planifiés/);
    await expect(body).toHaveValue(/Alice/);
    await expect(body).toHaveValue(/1 h/);

    const htmlPreview = draft.getByTestId("project-html-preview");
    await expect(htmlPreview).toBeVisible();
    const responsibleLabel = htmlPreview
      .locator("strong > u")
      .filter({ hasText: "Responsable projet" });
    await expect(responsibleLabel).toBeVisible();
    const emphasis = await responsibleLabel.evaluate((element) => {
      const style = window.getComputedStyle(element);
      return {
        fontWeight: style.fontWeight,
        textDecorationLine: style.textDecorationLine,
      };
    });
    expect(Number.parseInt(emphasis.fontWeight, 10)).toBeGreaterThanOrEqual(600);
    expect(emphasis.textDecorationLine).toContain("underline");

    const previewText = await body.inputValue();
    expect(previewText).not.toContain("Actif :");
    const aliceLine = previewText
      .split("\n")
      .find(
        (line) =>
          line.trimStart().startsWith("•") &&
          line.includes("Alice"),
      );
    expect(aliceLine).toBeTruthy();
    const expectedAssetCode = refreshedCommunicationAsset!.code.replace(
      /[.*+?^${}()|[\]\\]/g,
      (match) => "\\" + match,
    );
    expect(aliceLine!).toMatch(
      new RegExp("\\([^)]*" + expectedAssetCode + "[^)]*\\)"),
    );
    expect(aliceLine!).not.toContain("()");

    const editedBody = previewText.replace(
      "Travaux planifiés",
      "Travaux planifiés révisés",
    );
    await body.fill(editedBody);
    await expect(draft.getByTestId("project-html-preview")).toHaveCount(0);
    const refreshHtml = draft.getByRole("button", {
      name: "Actualiser l’aperçu HTML",
    });
    await expect(refreshHtml).toBeEnabled();
    await refreshHtml.click();
    const refreshedHtml = draft.getByTestId("project-html-preview");
    await expect(refreshedHtml).toBeVisible();
    await expect(refreshedHtml).toContainText("Travaux planifiés révisés");
  } finally {
    if (allocationId) {
      const cleanup = await page.request.delete(
        "/api/v1/allocations/" + encodeURIComponent(allocationId),
      );
      expect(cleanup.ok(), await cleanup.text()).toBeTruthy();
    }
    if (approvalScopeMappingAdded && approvalScopeId && mappedAssetTypeId) {
      const cleanupAdmin = await openAs(browser, "ADMIN");
      try {
        const scopesResponse = await cleanupAdmin.page.request.get(
          "/api/v1/admin/approval-scopes",
        );
        expect(scopesResponse.ok(), await scopesResponse.text()).toBeTruthy();
        const scopes = await scopesResponse.json() as Array<{
          id: string;
          version: number;
          asset_type_ids: string[];
        }>;
        const approvalScope = scopes.find((scope) => scope.id === approvalScopeId);
        expect(approvalScope).toBeTruthy();
        if (approvalScope!.asset_type_ids.includes(mappedAssetTypeId)) {
          const unmapped = await cleanupAdmin.page.request.delete(
            "/api/v1/admin/approval-scopes/"
              + encodeURIComponent(approvalScopeId)
              + "/asset-types/"
              + encodeURIComponent(mappedAssetTypeId),
            {
              data: { expected_version: approvalScope!.version },
            },
          );
          expect(unmapped.status(), await unmapped.text()).toBe(200);
        }
      } finally {
        await closeContext(cleanupAdmin.context);
      }
    }
    await closeContext(context);
  }
});

test("ERP first-baseline bootstrap uses retained failed manifests then explicit RETRY", async ({ browser }) => {
  test.setTimeout(120_000);
  const { context, page } = await openAs(browser, "ADMIN");

  const baselineOff = await page.request.post(
    "/__e2e__/erp-sync/baselines?enabled=false",
  );
  expect(baselineOff.ok(), await baselineOff.text()).toBeTruthy();

  try {
    await navigateMain(page, "Opérations ERP");
    await expect(
      page.getByText("Aucune baseline approuvée", { exact: true }).first(),
    ).toBeVisible();

    const beforeEvents = await page.request.get("/__e2e__/erp-sync/events");
    expect(beforeEvents.ok(), await beforeEvents.text()).toBeTruthy();
    const beforeCount = ((await beforeEvents.json()) as { events: string[] }).events.length;

    const launchPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname
        === "/api/v1/integrations/acumatica/erp-sync/run-now"
    ));
    await page.getByRole("button", { name: "Lancer RUN_NOW" }).click();
    const launchResponse = await launchPromise;
    expect(launchResponse.status()).toBe(202);
    const launched = await launchResponse.json() as {
      run_id: string;
      occurrence_id: string;
    };
    const failed = await waitForErpRun(
      page,
      launched.run_id,
      (run) => run.status === "FAILED",
    );
    expect(failed.run_id).toBe(launched.run_id);
    const failedResponse = await page.request.get(
      "/api/v1/integrations/acumatica/erp-sync/runs/"
        + encodeURIComponent(launched.run_id),
    );
    expect(failedResponse.ok(), await failedResponse.text()).toBeTruthy();
    expect(
      (await failedResponse.json() as { error_code: string | null }).error_code,
    ).toBe("erp_sync_source_plausibility_failed");

    await page.getByRole("button", { name: "Actualiser" }).click();
    await expect(
      page.getByText(
        "Source échouée retenue disponible pour baseline",
        { exact: true },
      ),
    ).toBeVisible();

    const candidatesResponse = await page.request.get(
      "/api/v1/integrations/acumatica/erp-sync/bootstrap-baseline-candidates",
    );
    expect(candidatesResponse.ok(), await candidatesResponse.text()).toBeTruthy();
    const candidates = await candidatesResponse.json() as {
      attempt_id: string;
      sources: Array<{
        manifest_id: string;
        attempt_id: string;
        source_type: "PROJECTS" | "TASKS";
        row_count: number;
      }>;
    };
    expect(candidates.attempt_id).toBe(launched.run_id);
    expect(candidates.sources.map((row) => row.source_type).sort()).toEqual([
      "PROJECTS",
      "TASKS",
    ]);
    expect(candidates.sources.every((row) => row.attempt_id === launched.run_id)).toBe(true);

    const unauthorized = await openAs(browser, "COORDINATOR");
    const deniedApproval = await unauthorized.page.request.post(
      "/api/v1/integrations/acumatica/erp-sync/evidence/"
        + encodeURIComponent(candidates.sources[0].manifest_id)
        + "/approve-baseline",
      { data: { reason: "unauthorized bootstrap approval" } },
    );
    expect(deniedApproval.status()).toBe(403);
    await closeContext(unauthorized.context);

    for (const sourceType of ["PROJECTS", "TASKS"] as const) {
      const source = candidates.sources.find((row) => row.source_type === sourceType);
      expect(source).toBeTruthy();
      const sourceCard = page
        .locator(".erp-sync-bootstrap-candidates .erp-sync-review-source")
        .filter({ hasText: sourceType });
      await expect(sourceCard).toContainText(source!.manifest_id);
      page.once("dialog", (dialog) => dialog.accept());
      await sourceCard
        .getByRole("button", { name: "Approuver cette source comme baseline" })
        .click();
      await expect(
        page.getByText("Baseline " + sourceType + " approuvée.", { exact: true }),
      ).toBeVisible();
    }

    await expect(
      page.getByText("Baseline approuvée · 1 lignes", { exact: true }),
    ).toHaveCount(2);

    const oldAttempt = await erpRunState(page, launched.run_id);
    expect(oldAttempt.status).toBe("FAILED");

    const retryPromise = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname.endsWith("/retry")
    ));
    page.once("dialog", (dialog) => dialog.accept());
    await page.getByRole("button", { name: "RETRY explicite" }).click();
    const retryResponse = await retryPromise;
    expect(retryResponse.status()).toBe(202);
    const retried = await retryResponse.json() as { run_id: string };
    expect(retried.run_id).not.toBe(launched.run_id);
    await waitForErpRun(
      page,
      retried.run_id,
      (run) => run.status === "COMPLETED",
    );

    const afterEvents = await page.request.get("/__e2e__/erp-sync/events");
    expect(afterEvents.ok(), await afterEvents.text()).toBeTruthy();
    const eventRows = ((await afterEvents.json()) as { events: string[] }).events;
    expect(eventRows.slice(beforeCount)).toEqual([
      "projects",
      "tasks",
      "projects",
      "tasks",
    ]);

    await page.reload();
    await navigateMain(page, "Opérations ERP");
    await expect(
      page.getByText("Baseline approuvée · 1 lignes", { exact: true }),
    ).toHaveCount(2);
  } finally {
    await page.request.post("/__e2e__/erp-sync/baselines?enabled=true").catch(() => undefined);
    await closeContext(context);
  }
});

test("ERP operations use authoritative RUN_NOW, review, RETRY and compensation controls", async ({ browser }) => {
  test.setTimeout(120_000);

  const unauthorized = await openAs(browser, "COORDINATOR");
  await expect(
    unauthorized.page.locator(".main-nav").getByRole("button", { name: "Opérations ERP" }),
  ).toHaveCount(0);
  const deniedRead = await unauthorized.page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  expect(deniedRead.status()).toBe(403);
  const deniedMutation = await unauthorized.page.request.post(
    "/api/v1/integrations/acumatica/erp-sync/run-now",
    { headers: { "Idempotency-Key": "unauthorized-phase2-run" } },
  );
  expect(deniedMutation.status()).toBe(403);
  await closeContext(unauthorized.context);

  const { context, page } = await openAs(browser, "ADMIN");
  await navigateMain(page, "Opérations ERP");
  await expect(page.getByRole("heading", { name: "Opérations ERP", level: 2 })).toBeVisible();
  await expect(page.getByText("Baseline approuvée · 1 lignes").first()).toBeVisible();
  await expect(page.getByText("Configurée désactivée")).toBeVisible();

  const setSourceMode = async (query: string) => {
    const response = await page.request.post("/__e2e__/erp-sync/source-mode?" + query);
    expect(response.ok(), await response.text()).toBeTruthy();
  };

  try {
  // A real backend owner can appear after the page load. The stale UI command
  // must surface the backend conflict and polling/refresh must not erase it.
  await setSourceMode("project_block=true");
  const activeLaunch = await page.request.post(
    "/api/v1/integrations/acumatica/erp-sync/run-now",
    { headers: { "Idempotency-Key": "phase3-active-owner" } },
  );
  expect(activeLaunch.status()).toBe(202);
  const activeAttempt = await activeLaunch.json() as { run_id: string };

  await expect.poll(async () => {
    const response = await page.request.get(
      "/api/v1/integrations/acumatica/erp-sync/operations",
    );
    const payload = await response.json() as {
      current_attempt_id: string | null;
    };
    return payload.current_attempt_id;
  }).toBe(activeAttempt.run_id);

  const conflictPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname
      === "/api/v1/integrations/acumatica/erp-sync/run-now"
  ));
  await page.getByRole("button", { name: "Lancer RUN_NOW" }).click();
  const conflictResponse = await conflictPromise;
  expect(conflictResponse.status()).toBe(409);
  await expect(
    page.locator(".erp-sync-command-error"),
  ).toContainText(/autre tentative ERP|contrôle d’exécution/);

  await page.getByRole("button", { name: "Actualiser" }).click();
  await expect(
    page.locator(".erp-sync-command-error"),
  ).toContainText(/autre tentative ERP|contrôle d’exécution/);

  const conflictState = await page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  const conflictPayload = await conflictState.json() as {
    current_attempt_id: string | null;
    last_attempt: { id: string } | null;
  };
  expect(conflictPayload.current_attempt_id).toBe(activeAttempt.run_id);
  expect(conflictPayload.last_attempt?.id).toBe(activeAttempt.run_id);

  await setSourceMode("project_block=false");
  await waitForErpRun(
    page,
    activeAttempt.run_id,
    (run) => run.status === "COMPLETED",
  );
  await page.getByRole("button", { name: "Actualiser" }).click();
  await expect(page.locator(".erp-sync-command-error")).toBeVisible();

  // Decline makes the reviewed attempt terminal; RETRY then creates a fresh attempt.
  await setSourceMode("project_empty=true");
  const declineLaunchPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname === "/api/v1/integrations/acumatica/erp-sync/run-now"
  ));
  await page.getByRole("button", { name: "Lancer RUN_NOW" }).click();
  const declineLaunch = await declineLaunchPromise;
  expect(declineLaunch.status()).toBe(202);
  const declineAccepted = await declineLaunch.json() as {
    run_id: string;
    occurrence_id: string;
  };
  await waitForErpRun(
    page,
    declineAccepted.run_id,
    (run) => run.phase === "PLAUSIBILITY_REVIEW_REQUIRED",
  );
  await page.getByRole("button", { name: "Actualiser" }).click();
  const manualCommands = page.locator(".erp-sync-card").filter({
    has: page.getByRole("heading", { name: "RUN_NOW et RETRY" }),
  });
  await expect(
    manualCommands.locator(".erp-sync-status").filter({
      hasText: "PLAUSIBILITY_REVIEW_REQUIRED",
    }),
  ).toBeVisible();
  await expect(page.getByText("erp_sync_source_below_floor", { exact: false })).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Refuser / abandonner la tentative" }).click();
  const declined = await waitForErpRun(
    page,
    declineAccepted.run_id,
    (run) => run.status === "FAILED",
  );
  expect(declined.run_id).toBe(declineAccepted.run_id);

  await setSourceMode("project_empty=false");
  await page.getByRole("button", { name: "Actualiser" }).click();
  const retryPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/retry")
  ));
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "RETRY explicite" }).click();
  const retryResponse = await retryPromise;
  expect(retryResponse.status()).toBe(202);
  const retryAccepted = await retryResponse.json() as { run_id: string };
  expect(retryAccepted.run_id).not.toBe(declineAccepted.run_id);
  await waitForErpRun(
    page,
    retryAccepted.run_id,
    (run) => run.status === "COMPLETED",
  );

  // Authorized exception approval resumes the same sealed attempt.
  await setSourceMode("project_empty=true");
  await page.getByRole("button", { name: "Actualiser" }).click();
  const reviewLaunchPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname === "/api/v1/integrations/acumatica/erp-sync/run-now"
  ));
  await page.getByRole("button", { name: "Lancer RUN_NOW" }).click();
  const reviewLaunch = await reviewLaunchPromise;
  const reviewAccepted = await reviewLaunch.json() as { run_id: string };
  await waitForErpRun(
    page,
    reviewAccepted.run_id,
    (run) => run.phase === "PLAUSIBILITY_REVIEW_REQUIRED",
  );
  await page.getByRole("button", { name: "Actualiser" }).click();
  const exception = page.getByRole("button", { name: "Autoriser l’exception GLOBAL" }).first();
  await expect(exception).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await exception.click();
  await expect(page.getByText("Exception GLOBAL approuvée", { exact: false })).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Continuer la même tentative" }).click();
  const resumed = await waitForErpRun(
    page,
    reviewAccepted.run_id,
    (run) => run.status === "COMPLETED",
  );
  expect(resumed.run_id).toBe(reviewAccepted.run_id);

  // A project commit followed by a controlled post-project execution failure
  // yields retained mutation evidence; preview and explicit confirmation compensate it once.
  await setSourceMode("project_mutation=true&post_project_failure=true");
  await page.getByRole("button", { name: "Actualiser" }).click();
  const compensationLaunchPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname === "/api/v1/integrations/acumatica/erp-sync/run-now"
  ));
  await page.getByRole("button", { name: "Lancer RUN_NOW" }).click();
  const compensationLaunch = await compensationLaunchPromise;
  const compensationAccepted = await compensationLaunch.json() as { run_id: string };
  await waitForErpRun(
    page,
    compensationAccepted.run_id,
    (run) => run.status === "FAILED",
  );

  // A terminal FAILED attempt is not yet compensation authority. Wait for the
  // backend recovery projection to publish the compensatable attempt explicitly;
  // do not fall back to last_partial_or_failed_attempt during this gap.
  await expect.poll(async () => {
    const response = await page.request.get(
      "/api/v1/integrations/acumatica/erp-sync/operations",
    );
    expect(response.ok(), await response.text()).toBeTruthy();
    const payload = await response.json() as {
      recovery_state: { state: string; attempt_id: string | null };
      last_partial_or_failed_attempt: { id: string } | null;
    };
    expect(payload.last_partial_or_failed_attempt?.id).toBe(
      compensationAccepted.run_id,
    );
    return payload.recovery_state;
  }).toEqual({
    state: "AVAILABLE",
    attempt_id: compensationAccepted.run_id,
    reason_code: null,
    pinned: false,
  });
  await page.getByRole("button", { name: "Actualiser" }).click();
  await expect(
    page.getByRole("button", { name: "Prévisualiser la compensation" }),
  ).toBeEnabled();

  const previewResponsePromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/compensation/preview")
  ));
  await page.getByRole("button", { name: "Prévisualiser la compensation" }).click();
  const previewResponse = await previewResponsePromise;
  expect(previewResponse.status()).toBe(200);
  const previewPayload = await previewResponse.json() as {
    attempt_id: string;
    eligible_records: number;
    can_confirm: boolean;
    conflict_count: number;
  };
  expect(previewPayload.attempt_id).toBe(compensationAccepted.run_id);
  expect(previewPayload.eligible_records).toBe(1);
  expect(previewPayload.conflict_count).toBe(0);
  expect(previewPayload.can_confirm).toBe(true);
  await expect(page.getByText("Prévisualisation confirmable")).toBeVisible();
  await expect(page.getByText(/1 enregistrement\(s\) admissible\(s\)/)).toBeVisible();

  const preOwnerStateResponse = await page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  expect(
    preOwnerStateResponse.ok(),
    await preOwnerStateResponse.text(),
  ).toBeTruthy();
  const preOwnerRecovery = (
    await preOwnerStateResponse.json() as {
      recovery_state: { state: string; attempt_id: string | null };
    }
  ).recovery_state;

  // Hold a second durable manual owner through the canonical SQL control
  // repository. The E2E hook does not fake the compensation response; it only
  // establishes the owner barrier that the real confirm endpoint must observe.
  const activeOwnerResponse = await page.request.post(
    "/__e2e__/erp-sync/hold-manual-owner",
  );
  expect(activeOwnerResponse.ok(), await activeOwnerResponse.text()).toBeTruthy();
  const activeOwner = await activeOwnerResponse.json() as {
    attempt_id: string;
    generation: number;
  };
  await expect.poll(async () => {
    const response = await page.request.get(
      "/api/v1/integrations/acumatica/erp-sync/operations",
    );
    const payload = await response.json() as {
      current_attempt_id: string | null;
    };
    return payload.current_attempt_id;
  }).toBe(activeOwner.attempt_id);

  const ownerConfirmPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/compensation/confirm")
  ));
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Confirmer la compensation" }).click();
  const ownerConfirm = await ownerConfirmPromise;
  expect(ownerConfirm.status()).toBe(409);
  expect((await ownerConfirm.json() as { error: { code: string } }).error.code)
    .toBe("erp_sync_recovery_owner_active");

  await expect(page.locator(".erp-sync-command-error")).toContainText(
    "synchronisation ERP active interdit la compensation",
  );
  await expect(page.getByText("Prévisualisation confirmable")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Confirmer la compensation" }),
  ).toBeDisabled();

  await page.getByRole("button", { name: "Actualiser" }).click();
  await expect(page.locator(".erp-sync-command-error")).toContainText(
    "synchronisation ERP active interdit la compensation",
  );
  const receiptResponse = await page.request.get(
    "/__e2e__/erp-sync/compensation-receipts?attempt_id="
      + encodeURIComponent(compensationAccepted.run_id),
  );
  expect(receiptResponse.ok(), await receiptResponse.text()).toBeTruthy();
  expect((await receiptResponse.json() as { count: number }).count).toBe(0);
  const ownerRefusalState = await page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  const ownerRefusalRecovery = (
    await ownerRefusalState.json() as {
      recovery_state: { state: string; attempt_id: string | null };
    }
  ).recovery_state;
  expect(ownerRefusalRecovery).toEqual(preOwnerRecovery);

  const releaseOwner = await page.request.post(
    "/__e2e__/erp-sync/release-manual-owner"
      + "?attempt_id=" + encodeURIComponent(activeOwner.attempt_id)
      + "&generation=" + encodeURIComponent(String(activeOwner.generation)),
  );
  expect(releaseOwner.ok(), await releaseOwner.text()).toBeTruthy();
  expect((await releaseOwner.json() as { released: boolean }).released).toBe(true);

  const requiredResponse = await page.request.post(
    "/__e2e__/erp-sync/recovery-required?attempt_id="
    + encodeURIComponent(compensationAccepted.run_id),
  );
  expect(requiredResponse.ok(), await requiredResponse.text()).toBeTruthy();
  await page.getByRole("button", { name: "Actualiser" }).click();
  const recoveryStatusCard = page
    .locator(".erp-sync-status-grid .erp-sync-card")
    .filter({
      has: page.getByText("Recovery", { exact: true }),
    });
  await expect(
    recoveryStatusCard.locator("strong").getByText("REQUIRED", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Lancer RUN_NOW" })).toBeDisabled();

  const freshRequiredPreviewPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/compensation/preview")
  ));
  await page.getByRole("button", { name: "Prévisualiser la compensation" }).click();
  expect((await freshRequiredPreviewPromise).status()).toBe(200);
  await expect(page.getByText("Prévisualisation confirmable")).toBeVisible();

  const invalidatePreview = await page.request.post(
    "/__e2e__/erp-sync/invalidate-compensation-preview",
  );
  expect(invalidatePreview.ok(), await invalidatePreview.text()).toBeTruthy();

  const staleConfirmPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/compensation/confirm")
  ));
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Confirmer la compensation" }).click();
  const staleConfirm = await staleConfirmPromise;
  expect(staleConfirm.status()).toBe(409);
  expect((await staleConfirm.json() as { error: { code: string } }).error.code)
    .toBe("erp_sync_compensation_preview_stale");

  await expect(page.locator(".erp-sync-command-error")).toContainText(
    "prévisualisation de compensation est périmée",
  );
  await expect(page.getByText("Prévisualisation confirmable")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Confirmer la compensation" }),
  ).toBeDisabled();

  await page.getByRole("button", { name: "Actualiser" }).click();
  await expect(page.locator(".erp-sync-command-error")).toContainText(
    "prévisualisation de compensation est périmée",
  );
  const staleState = await page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  expect((await staleState.json() as { recovery_state: { state: string } })
    .recovery_state.state).toBe("REQUIRED");

  const refreshedPreviewPromise = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname.endsWith("/compensation/preview")
  ));
  await page.getByRole("button", { name: "Prévisualiser la compensation" }).click();
  expect((await refreshedPreviewPromise).status()).toBe(200);
  await expect(page.getByText("Prévisualisation confirmable")).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Confirmer la compensation" }).click();
  await expect(page.getByText("Compensation ERP confirmée.")).toBeVisible();

  const afterCompensation = await page.request.get(
    "/api/v1/integrations/acumatica/erp-sync/operations",
  );
  expect(afterCompensation.ok(), await afterCompensation.text()).toBeTruthy();
  const compensatedState = await afterCompensation.json() as {
    recovery_state: { state: string };
  };
  expect(compensatedState.recovery_state.state).toBe("RESOLVED");

    await setSourceMode("project_mutation=false&project_empty=false&task_failure=false&post_project_failure=false");
    await page.reload();
    await navigateMain(page, "Opérations ERP");
    await expect(page.getByText("RESOLVED", { exact: true }).first()).toBeVisible();
  } finally {
    await setSourceMode("project_mutation=false&project_empty=false&task_failure=false&post_project_failure=false").catch(() => undefined);
    await closeContext(context);
  }
});

test("development identity selector switches real local users and technician schedules", async ({ browser }) => {
  const context = await browser.newContext({
    baseURL: BASE_URL,
    locale: "fr-CA",
  });
  const page = await context.newPage();
  await page.goto("/");

  const selector = page.getByLabel("Identité de test");
  await expect(selector).toBeVisible();
  await expect(page.locator(".sidebar-footer")).toContainText("Administrateur bootstrap E2E");

  await selectOptionContaining(selector, "Technicien Démo A");
  await expect(page.locator(".sidebar-footer")).toContainText("Technicien Démo A");
  await expect(page.getByRole("heading", { name: "Aujourd’hui", level: 1 })).toBeVisible();
  await expect(page.locator(".main-nav").getByText("Utilisateurs", { exact: true })).toHaveCount(0);

  await page.getByRole("button", { name: "Ma semaine", exact: true }).click();
  await page.getByRole("button", { name: /Suivante/ }).click();
  await expect(page.locator(".my-schedule-days")).toBeVisible();
  const technicianAText = await page.locator(".my-schedule-days").innerText();
  expect(technicianAText).toContain("P-251");

  await selectOptionContaining(page.getByLabel("Identité de test"), "Technicien Démo B");
  await expect(page.locator(".sidebar-footer")).toContainText("Technicien Démo B");
  await page.getByRole("button", { name: "Ma semaine", exact: true }).click();
  await page.getByRole("button", { name: /Suivante/ }).click();
  await expect(page.locator(".my-schedule-days")).toBeVisible();
  const technicianBText = await page.locator(".my-schedule-days").innerText();
  expect(technicianBText).toContain("P-251");
  expect(technicianBText).not.toBe(technicianAText);

  await selectOptionContaining(page.getByLabel("Identité de test"), "Administrateur Démo");
  await expect(page.locator(".sidebar-footer")).toContainText("Administrateur Démo");
  await expect(page.locator(".main-nav").getByText("Utilisateurs", { exact: true })).toBeVisible();

  await context.close();
});

test("desktop sidebar collapse persists and Demands workspace remains responsive", async ({ browser }) => {
  const context = await browser.newContext({
    baseURL: BASE_URL,
    locale: "fr-CA",
    viewport: { width: 1440, height: 900 },
    extraHTTPHeaders: { "X-E2E-Role": "COORDINATOR" },
  });
  const page = await context.newPage();
  await page.goto("/");

  const shell = page.locator(".app-shell");
  const sidebar = page.locator(".app-sidebar");
  const collapseButton = sidebar.getByRole("button", { name: "Réduire la navigation" });

  await expect(collapseButton).toBeVisible();
  expect(await sidebar.evaluate((node) => node.getBoundingClientRect().width)).toBeGreaterThan(230);

  await collapseButton.click();
  await expect(shell).toHaveClass(/is-sidebar-compact/);
  await expect(sidebar.getByRole("button", { name: "Déployer la navigation" })).toBeVisible();
  expect(await sidebar.evaluate((node) => node.getBoundingClientRect().width)).toBeLessThan(80);
  expect(await page.evaluate(() => window.localStorage.getItem("resourceplanner.sidebar.compact"))).toBe("true");

  await navigateMain(page, "Demandes");
  await expect(page.getByRole("heading", { name: "Demandes", level: 1 })).toBeVisible();

  const workspace = page.locator(".demands-workspace");
  const listPanel = page.locator(".demand-list-panel");
  const editorPanel = page.locator(".demand-editor-panel");
  const listWidth = await listPanel.evaluate((node) => node.getBoundingClientRect().width);
  const detailWidth = await editorPanel.evaluate((node) => node.getBoundingClientRect().width);
  expect(listWidth).toBeGreaterThanOrEqual(390);
  expect(listWidth).toBeLessThanOrEqual(430);
  expect(detailWidth).toBeGreaterThan(500);
  await expect(workspace).toBeVisible();

  const projectName = page.locator(".demand-project span").first();
  await expect(projectName).toBeAttached();
  expect(await projectName.evaluate((node) => getComputedStyle(node).webkitLineClamp)).toBe("2");

  await page.reload();
  await expect(page.locator(".app-shell")).toHaveClass(/is-sidebar-compact/);
  await expect(page.locator(".app-sidebar").getByRole("button", { name: "Déployer la navigation" })).toBeVisible();

  await page.setViewportSize({ width: 800, height: 900 });
  const mobileMenu = page.getByRole("button", { name: "Ouvrir la navigation" });
  await expect(mobileMenu).toBeVisible();
  await mobileMenu.click();
  await expect(page.locator(".sidebar-backdrop")).toBeVisible();
  expect(await page.locator(".app-sidebar").evaluate((node) => node.getBoundingClientRect().width)).toBeGreaterThan(230);
  await expect(page.locator(".main-nav").getByRole("button", { name: "Demandes" })).toBeVisible();

  await closeContext(context);
});
