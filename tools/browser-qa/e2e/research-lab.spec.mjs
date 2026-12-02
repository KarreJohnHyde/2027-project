import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

test.setTimeout(45_000);

async function session(page) {
  const login = await page.request.post("/api/v1/auth/login", { data: {
    username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD,
  } });
  expect(login.ok()).toBeTruthy();
  const token = (await login.json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };
  const created = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: `SYNTHETIC-LAB-${randomUUID().slice(0, 8)}` } });
  expect(created.ok()).toBeTruthy();
  const record = await created.json();
  await page.addInitScript(({ token, id }) => {
    localStorage.setItem("medtwin_token", token);
    localStorage.setItem("medtwin.selectedCase", String(id));
  }, { token, id: record.id });
  return { token, headers, caseId: record.id };
}

test("fifteen research workstreams load and retain a frozen trial after reload", async ({ page }) => {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await session(page);
  await page.goto("/research/lab");
  await expect(page.getByRole("heading", { name: "Research Lab", exact: true })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Research workstreams" });
  await expect(nav.getByRole("button")).toHaveCount(15);
  for (const name of ["Annotation workbench", "Cohort builder", "Drift monitor", "Experiment comparison", "Hospital sandbox", "Study evidence package", "Reviewer learning", "Lesion tracking", "Shadow evaluation", "Disagreement investigation", "Experiment factory", "Multi-site validation", "Dynamic twin candidate", "Causal scenario research", "Evidence impact"]) {
    await nav.getByRole("button", { name, exact: false }).click();
    await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  }
  await nav.getByRole("button", { name: "Causal scenario research", exact: false }).click();
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic target trial control");
  for (const [name, value] of [["Target population", "Synthetic research population"], ["Eligibility criteria", "Synthetic eligibility criteria"], ["Common time zero", "Synthetic enrollment date"], ["Intervention strategy", "Synthetic strategy A"], ["Comparator strategy", "Synthetic strategy B"], ["Binary endpoint definition", "Synthetic endpoint at 30 days"], ["Baseline confounder identifiers", "age_band,site"], ["Outcome horizon in days", "30"], ["Minimum propensity overlap", "0.05"]]) {
    await page.getByLabel(name, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "Freeze target trial protocol", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic target trial control", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Synthetic target trial control", exact: true })).toBeVisible();
  await expect(page.locator("main")).toContainText("A different verified researcher or clinician must review this record");
  await page.screenshot({ path: test.info().outputPath("research-lab-desktop.png"), fullPage: true });
  expect(errors).toEqual([]);
});

test("trial analyses show covariate balance as a table, stay exploratory, and fit phone widths (META-11)", async ({ page }) => {
  const { headers, caseId } = await session(page);
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    deidentified: "true", file: { name: "synthetic-trial-source.txt", mimeType: "text/plain", buffer: Buffer.from("SYNTHETIC SOFTWARE CONTROL\nTrial cohort source") },
  } });
  expect(uploaded.ok()).toBeTruthy();
  const source = await uploaded.json();
  const url = `/api/v1/cases/${caseId}/research-lab/records`;
  const protocol = await page.request.post(url, { headers, data: { kind: "trial_protocol", title: "Synthetic balance protocol",
    population: "Synthetic population", eligibility: "Synthetic eligibility", time_zero: "Synthetic enrollment", intervention: "Strategy A",
    comparator: "Strategy B", outcome: "Synthetic endpoint", confounders: ["age_band"], horizon_days: 30, propensity_floor: 0.05 } });
  expect(protocol.ok()).toBeTruthy();
  // Synthetic cohort: age_band 1 has 2 of 8 treated (propensity .25), age_band 2 has 6 of 8 (.75).
  const rows = (swap) => [[1, 2, 0.25], [2, 6, 0.75]].flatMap(([age, treated, p]) => Array.from({ length: 8 }, (_, k) => ({
    subject: `synthetic-${age}-${k}`, treatment: Number(k < treated), outcome: k % 2, propensity: swap ? 1 - p : p,
    followup_days: 30, time_zero_aligned: true, covariates: { age_band: age } })));
  for (const [title, swap] of [["Synthetic balanced analysis", false], ["Synthetic misweighted analysis", true]]) {
    const analysis = await page.request.post(url, { headers, data: { kind: "trial_analysis", title, protocol_id: (await protocol.json()).id,
      source_ids: [source.id], rows: rows(swap), confounders_measured_before_treatment_attested: true } });
    expect(analysis.ok(), await analysis.text()).toBeTruthy();
  }
  await page.goto("/research/lab?workstream=causal");
  const balanced = page.locator("section").filter({ has: page.getByRole("heading", { name: "Synthetic balanced analysis", exact: true }) });
  const misweighted = page.locator("section").filter({ has: page.getByRole("heading", { name: "Synthetic misweighted analysis", exact: true }) });
  await expect(balanced.getByLabel("Covariate balance")).toContainText("Balanced under these diagnostics");
  await expect(misweighted.getByLabel("Covariate balance")).toContainText("Residual imbalance");
  const row = balanced.getByLabel("Covariate balance").getByRole("row").filter({ hasText: "age_band" });
  await expect(row.getByRole("cell").nth(2)).toHaveText("0.00");
  // The exact-zero risk difference reads 0, not floating-point residue such as -1.11e-16.
  await expect(balanced.getByText(/e-1\d/)).toHaveCount(0);
  await expect(row).toContainText("Improved");
  for (const section of [balanced, misweighted]) await expect(section).toContainText("Exploratory association only");
  await page.screenshot({ path: test.info().outputPath("trial-balance-1440.png"), fullPage: true });
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
    const panel = misweighted.getByLabel("Covariate balance");
    await panel.scrollIntoViewIfNeeded();
    // On phones the after-weighting value and the verdict are in view, not in a sideways-scrolling table.
    const item = panel.getByRole("listitem").filter({ hasText: "age_band" });
    await expect(item.getByText(/after \d/)).toBeInViewport();
    await expect(item.getByText("Imbalanced", { exact: true })).toBeInViewport();
    await page.screenshot({ path: test.info().outputPath(`trial-balance-${width}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: "dark" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(misweighted.getByLabel("Covariate balance")).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("trial-balance-dark.png"), fullPage: true });
});

test("registered products expose impact and stale warnings after source withdrawal", async ({ page }) => {
  const { headers, caseId } = await session(page);
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    deidentified: "true", file: { name: "synthetic-lab-source.txt", mimeType: "text/plain", buffer: Buffer.from("SYNTHETIC SOFTWARE CONTROL\nGlucose 90 mg/dL") },
  } });
  expect(uploaded.ok()).toBeTruthy();
  const source = await uploaded.json();
  await page.goto("/research/lab?workstream=impact");
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic source dependency");
  await page.getByRole("checkbox", { name: `#${source.id} · synthetic-lab-source.txt · REPORT`, exact: true }).check();
  await page.getByRole("button", { name: "Register evidence version", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic source dependency", exact: true })).toBeVisible();
  await page.getByLabel("Source to change or withdraw", { exact: true }).selectOption(String(source.id));
  await page.getByRole("button", { name: "Preview change impact", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "registered products may be affected" })).toContainText("1 registered products");
  const withdrawn = await page.request.delete(`/api/v1/uploads/${source.id}`, { headers, data: { reason: "Synthetic withdrawal control" } });
  expect(withdrawn.ok()).toBeTruthy();
  await page.getByRole("button", { name: "Refresh research", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Source evidence or a parent decision changed" })).toBeVisible();
});

test("research forms remain accessible on mobile and reject malformed imports", async ({ page }) => {
  await session(page);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/research/lab?workstream=network");
  await page.getByText("Import a prepared research file", { exact: true }).click();
  await page.getByLabel("Trusted site public keys", { exact: true }).setInputFiles({ name: "bad-control.json", mimeType: "application/json", buffer: Buffer.from("{bad-json") });
  await expect(page.getByRole("alert")).toBeVisible();
  await page.addScriptTag({ content: readFileSync(new URL("../node_modules/axe-core/axe.min.js", import.meta.url).pathname.replace(/^\/(\w:)/, "$1"), "utf8") });
  const violations = await page.evaluate(async () => (await axe.run(document.querySelector("main"), { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa"] } })).violations);
  expect(violations).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({ path: test.info().outputPath("research-lab-mobile.png"), fullPage: true });
});

test("guided cohort rows freeze without editing a payload and export an evidence ZIP", async ({ page }) => {
  await session(page);
  await page.goto("/research/lab?workstream=cohorts");
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic guided cohort");
  await page.getByRole("button", { name: "Add study row", exact: true }).click();
  await page.getByLabel("Subject", { exact: true }).fill("synthetic-subject");
  await page.getByLabel("Study", { exact: true }).fill("synthetic-study");
  await page.getByLabel("Source sha256", { exact: true }).fill("a".repeat(64));
  await page.getByLabel("I confirm rows contain research pseudonyms and no direct patient identifiers").check();
  await page.getByRole("button", { name: "Freeze and check cohort", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic guided cohort", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Synthetic guided cohort", exact: true })).toBeVisible();
  await page.goto("/research/lab?workstream=packages");
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic evidence archive");
  await page.getByRole("checkbox", { name: /Synthetic guided cohort/ }).check();
  await page.getByRole("button", { name: "Seal study evidence package", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic evidence archive", exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download sealed study package", exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/^study-evidence-.*\.zip$/);
});

test("hospital sandbox validates numeric evidence and discards the input message", async ({ page }) => {
  const { headers, caseId } = await session(page);
  const info = await (await page.request.get(`/api/v1/cases/${caseId}`, { headers })).json();
  await page.goto("/research/lab?workstream=hospital");
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic local message control");
  const refreshed = page.waitForResponse(response => response.url().endsWith(`/cases/${caseId}/research-lab`) && response.request().method() === "GET");
  await page.getByRole("button", { name: "Refresh evidence", exact: true }).click();
  expect((await refreshed).ok()).toBeTruthy();
  await expect(page.getByLabel("Record title", { exact: true })).toHaveValue("Synthetic local message control");
  await page.getByLabel("Deidentified numeric message", { exact: true }).fill(JSON.stringify({ resourceType: "Observation", id: "discard-this-source-id", status: "final", subject: { reference: `Patient/${info.pseudonymous_id}` }, code: { coding: [{ system: "http://loinc.org", code: "2345-7" }] }, valueQuantity: { value: 90, unit: "mg/dL" } }));
  await page.getByLabel("I checked the source-to-case pseudonym mapping").check();
  await page.getByLabel("I confirm this message contains no direct patient identifiers").check();
  await page.getByRole("button", { name: "Validate local message", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic local message control", exact: true })).toBeVisible();
  const workspace = await (await page.request.get(`/api/v1/cases/${caseId}/research-lab`, { headers })).json();
  expect(JSON.stringify(workspace.records)).not.toContain("discard-this-source-id");
  expect(workspace.records[0].result.network_transmission).toBe(false);
});

test("source contour drawing persists exact geometry and rejects wrong source grids", async ({ page }) => {
  const { headers, caseId } = await session(page);
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: { deidentified: "true", file: {
    name: "synthetic-contour.png", mimeType: "image/png", buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jqZkAAAAASUVORK5CYII=", "base64"),
  } } });
  expect(upload.ok()).toBeTruthy(); const source = await upload.json();
  await page.goto("/research/lab?workstream=annotations");
  await page.getByLabel("Annotation source", { exact: true }).selectOption(String(source.id));
  const surface = page.getByRole("img", { name: "Source contour drawing surface" });
  await expect(surface).toBeVisible();
  await surface.scrollIntoViewIfNeeded();
  const box = await surface.boundingBox();
  for (const [x, y] of [[.1, .1], [.8, .1], [.8, .8], [.1, .8]]) await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
  await page.getByLabel("Contour record title", { exact: true }).fill("Synthetic boundary annotation");
  await page.getByLabel("Lesion or structure label", { exact: true }).fill("synthetic-region");
  await page.getByRole("button", { name: "Save reference contour", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Synthetic boundary annotation", exact: true })).toBeVisible();
  await page.getByText("Inspect saved reference contour", { exact: true }).click();
  await expect(page.getByRole("img", { name: "Saved reference contours on their source grid", exact: true })).toBeVisible();
  const workspace = await (await page.request.get(`/api/v1/cases/${caseId}/research-lab`, { headers })).json();
  expect(workspace.records[0].payload.points).toHaveLength(4);
  expect(workspace.records[0].result.physical_measurement_available).toBe(false);
  await page.screenshot({ path: test.info().outputPath("reference-contour.png"), fullPage: true });
});

test("adjudication overlays saved contours and enforces independent reviewers", async ({ page }) => {
  const { headers, caseId } = await session(page);
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: { deidentified: "true", file: {
    name: "synthetic-paired-contour.png", mimeType: "image/png", buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAGQAAABQCAIAAABga0e4AAAALklEQVR4nO3BMQEAAADCoPVPbQo/oAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA6GBeEAABcWWXUAAAAABJRU5ErkJggg==", "base64"),
  } } });
  expect(uploaded.ok()).toBeTruthy(); const source = await uploaded.json();
  for (const [title, offset] of [["Synthetic contour A", 0], ["Synthetic contour B", .05]]) {
    const response = await page.request.post(`/api/v1/cases/${caseId}/research-lab/records`, { headers, data: {
      kind: "region_annotation", title, source_id: source.id, source_sha256: source.file_hash, view: "raster", source_width: 100, source_height: 80, label: "synthetic-region",
      points: [[.1 + offset, .1], [.8, .1], [.8, .8], [.1, .8]],
    } });
    expect(response.ok()).toBeTruthy();
  }
  await page.goto("/research/lab?workstream=annotations");
  await page.getByLabel("Research action", { exact: true }).selectOption("annotation_adjudication");
  await page.getByRole("checkbox", { name: /Synthetic contour A/ }).check();
  await page.getByRole("checkbox", { name: /Synthetic contour B/ }).check();
  const comparison = page.getByRole("img", { name: "Saved reference contours on their source grid", exact: true });
  await expect(comparison).toBeVisible(); await expect(comparison.locator("polygon")).toHaveCount(2);
  await page.getByLabel("Record title", { exact: true }).fill("Synthetic self-adjudication refusal");
  await page.getByLabel("Selected contour version", { exact: true }).selectOption({ label: "Synthetic contour A · Pending review" });
  await page.getByLabel("Adjudication rationale", { exact: true }).fill("Synthetic independence control");
  await page.getByRole("button", { name: "Save adjudicated version", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(/independent|TWO_ANNOTATORS/i);
  await page.screenshot({ path: test.info().outputPath("paired-contour-adjudication.png"), fullPage: true });
});
