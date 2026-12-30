import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { analysisRun, authHeaders } from "./jobs.mjs";
import { missingLocalArtifacts } from "./local-artifacts.mjs";

async function signIn(page) {
  const login = await page.request.post("/api/v1/auth/login", {
    data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD },
  });
  expect(login.ok()).toBe(true);
  const token = (await login.json()).access_token;
  await page.addInitScript(value => localStorage.setItem("medtwin_token", value), token);
  return token;
}

test("kidney profile reports unavailable geometry or opens the packaged reference", async ({ page }) => {
  await signIn(page);
  await page.goto("/research/organ-coverage?organ=organ%3Aurinary%3Akidneys");
  const link = page.getByRole("link", { name: "Open Kidney with renal pyramids and vessels in Anatomy Studio", exact: true });
  if (missingLocalArtifacts(["public/anatomy/derived/kidney-payoman/standard.glb"]).length) {
    await expect(page.getByText("No local direct reference geometry", { exact: true })).toBeVisible();
    await expect(link).toHaveCount(0);
    return;
  }
  await expect(link).toBeVisible();
  const loaded = page.waitForResponse(response =>
    new URL(response.url()).pathname === "/anatomy/derived/kidney-payoman/standard.glb" &&
    response.status() === 200 && !response.request().headers().range);
  await link.click();
  const file = await loaded;
  expect(new URL(file.url()).origin).toBe(new URL(page.url()).origin);
  const params = new URL(page.url()).searchParams;
  expect(params.get("system")).toBe("kidneys");
  expect(params.get("variant")).toBe("kidney-payoman");
  await expect(page.getByRole("button", { name: "Kidney (outer surface)", exact: true })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Show evidence overlay", exact: true })).toHaveAttribute("aria-pressed", "false");
});

test("browse an organ, inspect its model evidence, and export both registries", async ({ page }) => {
  await signIn(page);
  await page.goto("/research/organ-coverage");
  const search = page.getByRole("searchbox", { name: "Search coverage" });
  await search.fill("gallbladder");
  await expect(page.getByRole("heading", { name: "Gallbladder", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Forecast eligibility" })).toBeVisible();
  await page.getByRole("button", { name: "Find citations" }).click();
  await expect(page.getByText("No matching citations in the current case evidence.")).toBeVisible();
  const catalogueDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export full catalogue" }).click();
  const catalogue = JSON.parse(await readFile(await (await catalogueDownload).path(), "utf8"));
  expect(catalogue.items.length).toEqual(catalogue.summary.structures);
  const organ = catalogue.items.find(item => item.label === "Gallbladder");
  expect(organ.task_coverage.some(task => task.state === "NO_MODEL_TARGET_LINK")).toBeTruthy();
  await search.fill("no-such-organ-123");
  await expect(page.getByText("No matching structures")).toBeVisible();
  await search.fill("gallbladder");
  await page.getByRole("link", { name: "View evaluation evidence" }).first().click();
  await expect(page.getByRole("region", { name: "Strict research targets" })).toBeVisible();
  await expect(page.getByLabel("Registered model", { exact: true })).toHaveValue(organ.models[0].model_id);
  const ledgerDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export model ledger" }).click();
  const ledger = JSON.parse(await readFile(await (await ledgerDownload).path(), "utf8"));
  expect(ledger.model_id).toBe(organ.models[0].model_id);
  expect(ledger.counts.expected).toBe(ledger.rows.length);
  expect(Array.isArray(ledger.historical_metrics)).toBe(true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/research/organ-coverage?organ=${encodeURIComponent(organ.id)}`);
  await expect(page.getByRole("heading", { name: "Gallbladder", exact: true })).toBeVisible();
  const overflows = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflows).toBe(false);
  await page.goto("/research/organ-coverage?organ=unregistered-organ");
  await expect(page.getByText("Requested profile unavailable")).toBeVisible();
});

test("follow a negated organ citation back to its uploaded source", async ({ page }) => {
  const token = await signIn(page);
  const headers = authHeaders(token);
  const created = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: `coverage-${randomUUID()}` } });
  expect(created.status()).toBe(201);
  const caseId = (await created.json()).id;
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    file: { name: "synthetic-organ.txt", mimeType: "text/plain", buffer: Buffer.from("FINDINGS\nThe left kidney shows no hydronephrosis.\n") },
    deidentified: "true",
  } });
  expect(uploaded.status()).toBe(201);
  const fileId = (await uploaded.json()).id;
  const queued = await page.request.post(`/api/v1/uploads/${fileId}/analysis-jobs`, { headers });
  const run = await analysisRun(page.request, token, queued, { label: "organ citation extraction" });
  expect(run.status).toBe("COMPLETED");
  await page.addInitScript(id => localStorage.setItem("medtwin.selectedCase", String(id)), caseId);
  await page.goto("/research/organ-coverage?organ=organ%3Aurinary%3Aleft-kidney");
  await page.getByRole("button", { name: "Find citations" }).click();
  const citation = page.getByRole("listitem").filter({ has: page.getByText("Hydronephrosis", { exact: true }) });
  await expect(citation).toContainText("Negated");
  await citation.getByRole("link", { name: "Open source report" }).click();
  await expect(page.getByLabel("Report", { exact: true })).toHaveValue(String(fileId));
  await expect(page).toHaveURL(new RegExp(`/documents/verify\\?upload=${fileId}.*item=s[0-9]+`));
});

test("coverage opens only a registered prognosis system and leaves evaluation to the researcher", async ({ page }) => {
  await signIn(page);
  const evaluations = [];
  page.on("request", request => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prognosis/evaluate")) {
      evaluations.push(request.url());
    }
  });
  await page.goto("/research/organ-coverage?organ=organ%3Aurinary%3Aleft-kidney");
  await expect(page.getByRole("heading", { name: "Forecast eligibility" })).toBeVisible();
  const open = page.getByRole("link", { name: "Open Prognosis Studio", exact: true });
  await expect(open).toHaveCount(0);
  await page.goto("/research/organ-coverage?organ=organ%3Aurinary%3Akidneys");
  await expect(open).toHaveAttribute("href", /\/prognosis-studio\?organ=kidneys$/);
  await open.click();
  const system = page.getByLabel("Organ system", { exact: true });
  const evaluate = page.getByRole("button", { name: "Evaluate", exact: true });
  await expect(system).toHaveValue("kidneys");
  await expect(evaluate).toBeEnabled();
  for (const url of ["/prognosis-studio?organ=unregistered-system", "/prognosis-studio"]) {
    await page.goto(url);
    await expect(system.locator('option[value="kidneys"]')).toBeAttached();
    await expect(system).toHaveValue("");
    await expect(evaluate).toBeDisabled();
  }
  expect(evaluations).toHaveLength(0);
});

test("follow mapped and unmapped kidney datasets to their exact audit records", async ({ page }) => {
  await signIn(page);
  const kidneys = "/research/organ-coverage?organ=organ%3Aurinary%3Akidneys";
  const models = Promise.withResolvers();
  await page.route("**/api/v1/models", async route => {
    await models.promise;
    await route.continue();
  });
  try {
    await page.goto(kidneys);
    await page.getByRole("link", { name: "TEZ_ROI_AUG kidney stone detection (Roboflow)" }).click();
    await expect(page.getByLabel("Filter audited task units")).toHaveValue("tez-roi-aug-kidney-stone");
    await expect(page.getByText("kidney stone boxes (class Tas_Var)", { exact: true })).toBeVisible();
  } finally {
    models.resolve();
  }
  await expect(page.getByText("Dataset version", { exact: true })).toBeVisible();
  await page.goto(kidneys);
  await page.getByText("Registry records without a structure link", { exact: true }).click();
  await page.getByRole("link", { name: "kidney-disease-csv", exact: true }).click();
  await expect(page.getByText("No task target was defined", { exact: true })).toBeVisible();
  await page.goto("/datasets?dataset=kidney-disease-csv&task=unregistered-task");
  await expect(page.getByText("Requested audit record unavailable", { exact: true })).toBeVisible();
});

test("a missing scan citation never displays another scan in the same case", async ({ page }) => {
  const headers = authHeaders(await signIn(page));
  const created = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: `scan-link-${randomUUID()}` } });
  expect(created.status()).toBe(201);
  const caseId = (await created.json()).id;
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    file: { name: "synthetic-scan.png", mimeType: "image/png",
      buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2xkAAAAASUVORK5CYII=", "base64") },
    deidentified: "true",
  } });
  expect(uploaded.status()).toBe(201);
  const fileId = (await uploaded.json()).id;
  await page.addInitScript(id => localStorage.setItem("medtwin.selectedCase", String(id)), caseId);
  await page.goto("/imaging?upload=999999999");
  await expect(page.getByText("Requested scan unavailable", { exact: true })).toBeVisible();
  const picker = page.getByLabel("Imaging upload", { exact: true });
  await expect(picker).toHaveValue("");
  await picker.selectOption(String(fileId));
  await expect(page).toHaveURL(new RegExp(`/imaging\\?upload=${fileId}$`));
  await expect(picker).toHaveValue(String(fileId));
  await page.goBack();
  await expect(page.getByText("Requested scan unavailable", { exact: true })).toBeVisible();
});
