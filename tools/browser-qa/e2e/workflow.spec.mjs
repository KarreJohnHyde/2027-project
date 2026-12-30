// Actual application screens on the isolated QA stack. Optional supplied report
// inputs must be identity-redacted derivatives; they never enter the repository.
import { expect, test } from "@playwright/test";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { JOB_BUDGET_MS, authHeaders, researchRun, settleReports, waitForJob } from "./jobs.mjs";

test.use({ viewport: { width: 1536, height: 1024 }, launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

// The public CT control: an explicit MEDTWIN_E2E_NATIVE_CT_FILE, or the held-out RSNA slice that
// scripts/prepare_e2e_ct_control.py writes to the git-ignored .cache folder. Without either the test skips.
const PREPARED_CT_CONTROL = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../.cache/e2e-controls/public-ct-control.png");
const NATIVE_CT_FILE = process.env.MEDTWIN_E2E_NATIVE_CT_FILE || (existsSync(PREPARED_CT_CONTROL) ? PREPARED_CT_CONTROL : "");
// The native head CT series control: one de-identified CQ500 DICOM series written by scripts/prepare_e2e_ct_series.py to
// the git-ignored .cache folder (CC BY-NC-SA 4.0, evaluation only). Without it the series test skips.
const SERIES_DIR = process.env.MEDTWIN_E2E_HEAD_CT_SERIES_DIR
  || path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../.cache/e2e-controls/cq500-head-ct-series");
const SERIES_FILES = existsSync(SERIES_DIR) ? readdirSync(SERIES_DIR).filter((name) => name.endsWith(".dcm")).sort() : [];

async function post(page, endpoint, token, data, multipart) {
  const response = await page.request.post(`/api/v1${endpoint}`, { headers: token ? { Authorization: `Bearer ${token}` } : {}, ...(multipart ? { multipart } : { data }) });
  expect(response.ok(), `${endpoint}: HTTP ${response.status()}`).toBeTruthy();
  return response.json();
}

async function session(page, pseudonym) {
  const login = await post(page, "/auth/login", null, { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD });
  const token = login.access_token;
  const caseRecord = await post(page, "/cases", token, { pseudonymous_id: `${pseudonym}-${randomUUID().slice(0, 8)}`, description: "Isolated browser acceptance test. Research only; no patient identity or clinical validation." });
  // A normal API-issued QA credential in a fresh browser context. No user browser
  // state, account password UI or privileged authentication shortcut is used.
  await page.addInitScript(({ token, caseId }) => {
    localStorage.setItem("medtwin_token", token);
    localStorage.setItem("medtwin.selectedCase", String(caseId));
  }, { token, caseId: caseRecord.id });
  return { token, caseId: caseRecord.id };
}

async function upload(page, token, caseId, name, buffer, mimeType, examinationId) {
  return post(page, `/cases/${caseId}/uploads`, token, undefined, {
    file: { name, buffer, mimeType }, deidentified: "true", is_associated: "true",
    ...(examinationId ? { examination_id: String(examinationId) } : {}),
  });
}

function artifacts(testInfo) {
  const base = process.env.MEDTWIN_E2E_SCREENSHOT_DIR || testInfo.outputPath("screens");
  const folder = path.join(base, testInfo.title.replace(/[^a-z0-9]+/gi, "_").slice(0, 70));
  mkdirSync(folder, { recursive: true });
  return folder;
}

async function capture(page, folder, name) {
  await expect(page.locator("main")).toBeVisible();
  await page.screenshot({ path: path.join(folder, name + ".png"), fullPage: true });
}

test("report and photographed film remain usable across the complete application", async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const folder = artifacts(testInfo);
  const lobarAssetAvailable = process.env.MEDTWIN_E2E_NO_DERIVED_ASSETS !== "1" && existsSync(new URL("../../../public/anatomy/derived/brain-lobes-versal/standard.glb", import.meta.url));
  if (!lobarAssetAvailable) await page.route("**/anatomy/derived/**", (route) => route.fulfill({ status: 404, body: "Optional anatomy derivative is not published." }));
  const { token, caseId } = await session(page, "REPORT-FILM-BROWSER-ACCEPTANCE");
  const supplied = process.env.MEDTWIN_E2E_REPORT_FILE;
  const reportName = supplied ? "identity-redacted-report.pdf" : "synthetic-neuro-report.txt";
  const report = await upload(page, token, caseId, reportName,
    supplied ? readFileSync(supplied) : Buffer.from("SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT\nReport date: 2023-03-07\nRight high parietal lobe hemorrhagic contusion with mild perilesional edema.\nNo midline shift.\nNo skull fracture.\nRight parietal scalp soft tissue swelling.\n"),
    supplied ? "application/pdf" : "text/plain");
  let film;
  if (process.env.MEDTWIN_E2E_FILM_FILE) film = readFileSync(process.env.MEDTWIN_E2E_FILM_FILE);
  else {
    await page.goto("/");
    film = Buffer.from(await page.evaluate(() => {
      const canvas = document.createElement("canvas"); canvas.width = 1000; canvas.height = 480;
      const ctx = canvas.getContext("2d"); ctx.fillStyle = "black"; ctx.fillRect(0, 0, 1000, 480);
      for (let row = 0; row < 2; row++) for (let col = 0; col < 5; col++) {
        ctx.beginPath(); ctx.ellipse(col * 200 + 100, row * 240 + 120, 85, 105, 0, 0, Math.PI * 2);
        ctx.fillStyle = "#375f6e"; ctx.fill(); ctx.lineWidth = 12; ctx.strokeStyle = "white"; ctx.stroke();
        ctx.fillStyle = "#e64137"; ctx.fillRect(col * 200 + 30, row * 240 + 100, 20, 20);
      }
      return canvas.toDataURL("image/png").split(",")[1];
    }), "base64");
  }
  const image = await upload(page, token, caseId, "source-film-montage.png", film, "image/png");
  const processed = await settleReports(page.request, token, await post(page, `/cases/${caseId}/workflow/process-reports`, token, {}));
  expect(processed.results[0].status).toBe("SUCCEEDED");
  // Two separate attempts: each job finishes before the next request (an identical active job would be reused).
  for (let i = 0; i < 2; i++) {
    const attempt = await post(page, `/uploads/${image.id}/multimodel`, token, { model_ids: ["brain_ct_rsna_ich_classifier"], declared_input_type: "HEAD_CT" });
    await waitForJob(page.request, token, attempt.queued_job, { budgetMs: JOB_BUDGET_MS.image, label: `multimodel attempt ${i + 1}` });
  }
  const synthesis = await (await page.request.get(`/api/v1/cases/${caseId}/evidence-synthesis`, { headers: { Authorization: `Bearer ${token}` } })).json();
  expect(synthesis.model_findings).toHaveLength(0);
  expect(synthesis.abstentions).toHaveLength(1);
  expect(synthesis.abstentions[0].attempt_count).toBe(2);
  expect(synthesis.overall_disease_probability).toBeNull();
  writeFileSync(path.join(folder, "evidence-synthesis.json"), JSON.stringify(synthesis, null, 2));

  await page.goto("/cases");
  await expect(page.getByRole("heading", { name: "Integrated case workflow" })).toBeVisible();
  await expect(page.getByText("Combined", { exact: true })).toBeVisible();
  await capture(page, folder, "01-case-workflow");
  await page.goto("/documents");
  await page.getByLabel("Report", { exact: true }).selectOption({ label: reportName });
  await expect(page.locator('[data-testid="source-statement"]').first()).toBeVisible();
  await capture(page, folder, "02-document-intelligence");
  await page.goto(`/imaging?upload=${image.id}`);
  const panel = page.getByAltText("Source film panel 1, viewing preview only");
  await expect(panel).toBeVisible();
  // QA F04: neutral wording; a photograph does not establish CT modality or a montage layout.
  await expect(page.getByText(/This upload appears to be a photographed medical film; its modality and any panel layout are not established/)).toBeVisible();
  await expect(page.getByText(/CT film or montage|Original film montage/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run research model", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run chest radiograph model", exact: true })).toHaveCount(0);
  await capture(page, folder, "03-film-preview-and-model-gate");
  await page.getByRole("button", { name: "Panel 2", exact: true }).click();
  await expect(page.getByAltText("Source film panel 2, viewing preview only")).toBeVisible();
  await page.getByRole("button", { name: "Panel 2", exact: true }).click();
  await expect(page.getByAltText("Source film panel 2, viewing preview only")).toBeVisible();
  await capture(page, folder, "04-selected-source-panel");
  await page.goto("/multimodal");
  await expect(page.getByText("3 recorded attempts", { exact: false })).toHaveCount(0);
  await expect(page.getByText("2 recorded attempts", { exact: false })).toBeVisible();
  await expect(page.getByText("Model output modalities:", { exact: true })).toBeVisible();
  await capture(page, folder, "05-multimodal-synthesis");
  await page.getByRole("link", { name: "View reported brain region" }).first().click();
  await expect(page.locator("canvas").first()).toBeVisible({ timeout: 60_000 });
  if (lobarAssetAvailable) {
    await expect(page.locator("section").filter({ has: page.getByText("Selected structure", { exact: true }) }).getByText("Parietal lobe", { exact: true })).toBeVisible({ timeout: 60_000 });
  } else {
    // Clean CI checkouts omit derived geometry. Keep the report association
    // visible and require the preflight unavailable state, without attempting to render a missing mesh.
    await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible();
    await expect(page.getByText(/Documented region: Parietal lobe/).first()).toBeVisible();
    await expect(page.getByText("Click a structure in the model or the hierarchy.", { exact: false })).toBeVisible();
  }
  await capture(page, folder, "06-reported-atlas-region");
  for (const [route, name] of [["/documents/verify", "07-verification"], ["/history", "08-insufficient-history"], ["/prognosis-studio?organ=brain", "09-conditional-prognosis"], ["/models", "10-model-registry"], ["/datasets", "11-dataset-registry"]]) {
    await page.goto(route);
    await expect(page.locator("h1").first()).toBeVisible();
    await capture(page, folder, name);
  }
  await page.goto("/reports");
  const exportButton = page.getByRole("button", { name: "Export JSON", exact: true });
  await expect(exportButton).toBeEnabled({ timeout: 30_000 });
  const download = page.waitForEvent("download"); await exportButton.click();
  const file = await download; const exportPath = path.join(folder, "research-report.json"); await file.saveAs(exportPath);
  const exported = JSON.parse(readFileSync(exportPath));
  expect(exported.schema_version).toBe("medtwin-evidence-export-4.1.0");
  // META-03: every finding's score meaning travels with the export, and the stored score is copied unchanged.
  expect(exported.finding_score_semantics.map((row) => row.finding_id)).toEqual(exported.original_findings.map((finding) => finding.id));
  exported.finding_score_semantics.forEach((row, index) => expect(row.stored_score).toBe(exported.original_findings[index].raw_confidence));
  expect(exported.finding_score_semantics.every((row) => row.calibrated_probability === null || row.calibration_status === "APPLIED")).toBe(true);
  expect(exported.case_workflow.case_id).toBe(caseId);
  expect(exported.forecast_evaluation_history).toHaveLength(0);
  await capture(page, folder, "12-research-report");
  expect(errors).toEqual([]);
});

test("synthetic reviewed history supports real comparison and baseline output", async ({ page }, testInfo) => {
  const folder = artifacts(testInfo);
  const { token, caseId } = await session(page, "SYNTHETIC-LONGITUDINAL-BROWSER-ACCEPTANCE");
  for (const [date, value] of [["2024-01-01", 70], ["2024-02-01", 72], ["2024-03-01", 76]]) {
    const exam = await post(page, `/cases/${caseId}/examinations`, token, { exam_date: date + "T00:00:00", modality: "REPORT" });
    await upload(page, token, caseId, `synthetic-${date}.txt`, Buffer.from(`SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT\nReport date: ${date}\nHeart rate: ${value} bpm.\n`), "text/plain", exam.id);
  }
  const processed = await settleReports(page.request, token, await post(page, `/cases/${caseId}/workflow/process-reports`, token, {}));
  expect(processed.results.map((result) => result.status)).toEqual(["SUCCEEDED", "SUCCEEDED", "SUCCEEDED"]);
  const measurements = await (await page.request.get(`/api/v1/cases/${caseId}/measurements`, { headers: { Authorization: `Bearer ${token}` } })).json();
  expect(measurements.filter(m => m.name === "heart_rate")).toHaveLength(3);
  for (const findingId of new Set(measurements.map(m => m.finding_id))) await post(page, `/reviews/${findingId}`, token, { review_status: "CONFIRMED", reviewer_comments: "Synthetic fixture checked for automated software testing; not clinical review." });
  await page.goto("/history");
  await expect(page.getByRole("button", { name: "Compare", exact: true })).toBeDisabled();
  await page.getByRole("checkbox", { name: /these two examinations belong to the same patient/ }).check();
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Heart rate heart_rate", exact: true })).toBeVisible();
  await capture(page, folder, "01-observed-comparison");
  await page.goto("/prognosis-studio?organ=heart");
  await page.getByLabel("Observed variable").selectOption("heart_rate|bpm");
  await page.getByRole("checkbox", { name: /these historical observations belong to the same patient/ }).check();
  await page.getByRole("button", { name: "Backtest history", exact: true }).click();
  await expect(page.getByText("Backtest only", { exact: true }).last()).toBeVisible();
  await expect(page.getByText("Backtest MAE / RMSE", { exact: true })).toBeVisible();
  await capture(page, folder, "02-research-baseline");
  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "Saved longitudinal forecast evaluations" })).toBeVisible();
  const download = page.waitForEvent("download"); await page.getByRole("button", { name: "Export JSON", exact: true }).click();
  const file = await download; const exportPath = path.join(folder, "synthetic-longitudinal-report.json"); await file.saveAs(exportPath);
  const data = JSON.parse(readFileSync(exportPath));
  expect(data.forecast_evaluation_history[0].predicted_value).toBeNull();
  expect(data.forecast_evaluation_history[0].baseline_analysis.forecast_date).toBeNull();
  expect(data.forecast_evaluation_history[0].baseline_analysis.chronological_series).toHaveLength(3);
  await capture(page, folder, "03-saved-forecast-report");
});

test("case evidence discards an earlier response after returning to a case", async ({ page }) => {
  const { token, caseId } = await session(page, "SYNTHETIC-EVIDENCE-ORDER");
  const other = await post(page, "/cases", token, { pseudonymous_id: `SYNTHETIC-OTHER-${randomUUID().slice(0, 8)}` });
  const firstFile = "synthetic-first-case.txt";
  const otherFile = "synthetic-other-case.txt";
  await upload(page, token, caseId, firstFile, Buffer.from("Synthetic first case."), "text/plain");
  await upload(page, token, other.id, otherFile, Buffer.from("Synthetic other case."), "text/plain");

  const endpoint = `**/api/v1/cases/${caseId}/uploads`;
  const { promise: held, resolve: release } = Promise.withResolvers();
  await page.route(endpoint, async (route) => {
    await held;
    await route.fulfill({ json: [] });
  }, { times: 1 });

  const started = page.waitForRequest(endpoint);
  const selected = page.getByLabel("Selected case", { exact: true });
  const uploads = page.getByTestId("upload-record");
  try {
    await page.goto("/cases");
    await started;
    await selected.selectOption(String(other.id));
    await expect(uploads.filter({ hasText: otherFile })).toBeVisible();
    await selected.selectOption(String(caseId));
    await expect(uploads.filter({ hasText: firstFile })).toBeVisible();
  } catch (error) {
    release();
    throw error;
  }

  const expired = page.waitForResponse(endpoint);
  release();
  await (await expired).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await expect(uploads.filter({ hasText: firstFile })).toBeVisible();
  await expect(uploads.filter({ hasText: otherFile })).toHaveCount(0);
});

test("case uploads remain available after a transient findings error", async ({ page }) => {
  const { token, caseId } = await session(page, "SYNTHETIC-EVIDENCE-RETRY");
  const filename = "synthetic-evidence-retry.txt";
  await upload(page, token, caseId, filename, Buffer.from("Synthetic retry fixture."), "text/plain");
  const endpoint = `**/api/v1/cases/${caseId}/findings`;
  await page.route(endpoint, (route) => route.fulfill({ status: 502 }), { times: 1 });
  const failed = page.waitForResponse((response) => response.url().endsWith(`/cases/${caseId}/findings`) && response.status() === 502);
  await page.goto("/cases");
  await failed;
  await expect(page.getByTestId("upload-record").filter({ hasText: filename })).toBeVisible({ timeout: 10_000 });
});

test("historical comparison discards a response after the examination pair changes", async ({ page }) => {
  const { token, caseId } = await session(page, "SYNTHETIC-COMPARISON-RESPONSE");
  const exams = [];
  for (const date of ["2025-01-01", "2025-02-01", "2025-03-01"]) {
    exams.push(await post(page, `/cases/${caseId}/examinations`, token, { exam_date: `${date}T00:00:00`, modality: "REPORT" }));
  }
  await page.goto("/history");
  const confirmation = page.getByRole("checkbox", { name: /these two examinations belong to the same patient/ });
  const compare = page.getByRole("button", { name: "Compare", exact: true });
  const endpoint = `**/api/v1/cases/${caseId}/compare`;
  const { promise: held, resolve: release } = Promise.withResolvers();
  await page.route(endpoint, async (route) => {
    await held;
    await route.continue();
  }, { times: 1 });

  await confirmation.check();
  const requested = page.waitForRequest(endpoint);
  try {
    await compare.click();
    expect((await requested).postDataJSON().prior_exam_id).toBe(exams[0].id);
    await page.getByLabel("Prior examination").selectOption(String(exams[1].id));
    await expect(confirmation).not.toBeChecked();
    await confirmation.check();
  } finally {
    release();
  }

  await expect(compare).toBeEnabled();
  await expect(page.getByText("Interval 59 days.")).toHaveCount(0);
  await expect(page.getByText("Comparison not run")).toBeVisible();
  await compare.click();
  await expect(page.getByText("Interval 28 days.")).toBeVisible();
});

test("public digital CT control shows real checkpoint output separately", async ({ page }, testInfo) => {
  test.skip(!NATIVE_CT_FILE, "Requires a local public-dataset control image (run scripts/prepare_e2e_ct_control.py).");
  const folder = artifacts(testInfo);
  const { token, caseId } = await session(page, "PUBLIC-DATASET-CT-RESEARCH-CONTROL");
  const image = await upload(page, token, caseId, "public-digital-ct-control.png", readFileSync(NATIVE_CT_FILE), "image/png");
  const run = await researchRun(page.request, token, await page.request.post(`/api/v1/uploads/${image.id}/research-inference`, {
    headers: authHeaders(token), data: { model_id: "brain_ct_rsna_ich_classifier", declared_input_type: "HEAD_CT" } }), { label: "public CT control" });
  expect(run.status).toBe("COMPLETED");
  expect(run.research_output.type).toBe("multilabel_classification");
  writeFileSync(path.join(folder, "research-model-output.json"), JSON.stringify(run, null, 2));
  await page.goto(`/imaging?upload=${image.id}`);
  await page.getByLabel("Research image type").selectOption("HEAD_CT");
  await expect(page.getByRole("columnheader", { name: "Probability", exact: true })).toBeVisible();
  await expect(page.getByText("Research only · not clinically validated", { exact: true })).toBeVisible();
  // QA F05: a wheel gesture over the viewer changes only the image zoom; the page itself must not scroll with it.
  const viewer = page.locator('[role="img"]:has(button[aria-label="Reset zoom"])').first();
  await viewer.scrollIntoViewIfNeeded();
  const zoomLabel = viewer.locator("span.tabular");
  await expect(zoomLabel).toHaveText("100%");
  const roomBelow = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight - window.scrollY);
  expect(roomBelow, "the page must be able to scroll down, or this check would pass vacuously").toBeGreaterThan(240);
  const box = await viewer.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, 240);
  await expect(zoomLabel).toHaveText("89%");
  expect((await viewer.boundingBox()).y).toBe(box.y);
  await capture(page, folder, "01-real-ct-model-output");
  await page.goto("/multimodal");
  await expect(page.getByRole("link", { name: "Open stored model output", exact: true })).toBeVisible();
  await capture(page, folder, "02-scan-only-model-evidence");
});

// Workload budget for the native series job: queue wait, series assembly from the encrypted uploads, model load and
// two network passes per slice (applicability score, then classification), measured on the server from the job's
// creation to its completion. Measured 2026-11-16 with scripts/bench_head_ct_series.py on the 16-core development
// workstation during a CPU training run, with one inference thread: 0.12 s per slice for the passes, 0.17 s with 12
// further busy processes. PyTorch's default 16-thread pool needed 4.4 s per slice under that load; this budget
// rejects that configuration while allowing for model loading and slower hardware.
const SERIES_SECONDS_PER_SLICE = 2;

test("native head CT series is analysed slice by slice", async ({ page }, testInfo) => {
  test.skip(SERIES_FILES.length < 3, "Requires a local native head CT control series (run scripts/prepare_e2e_ct_series.py).");
  const budgetMs = SERIES_SECONDS_PER_SLICE * SERIES_FILES.length * 1000;
  test.setTimeout(180_000 + budgetMs);
  const folder = artifacts(testInfo);
  const { token, caseId } = await session(page, "PUBLIC-DATASET-HEAD-CT-SERIES");
  for (const name of SERIES_FILES) await upload(page, token, caseId, name, readFileSync(path.join(SERIES_DIR, name)), "application/dicom");
  await page.goto("/imaging");
  await page.getByRole("radio", { name: "DICOM series" }).or(page.getByRole("button", { name: "DICOM series" })).first().click();
  await page.getByRole("button", { name: "Assemble series" }).click();
  await expect(page.getByText("Research model on this series", { exact: true })).toBeVisible({ timeout: 60_000 });
  // The model list loads after the card; with more than one series model a chooser appears.
  const chooser = page.getByLabel("Series research model");
  const perSlice = page.getByText(/read on its own \(this model never sees neighbouring slices\)/);
  await expect(chooser.or(perSlice).first()).toBeVisible({ timeout: 30_000 });
  if (await chooser.count()) await chooser.selectOption("brain_ct_rsna_ich_classifier");
  await expect(page.getByText(/read on its own \(this model never sees neighbouring slices\)/)).toBeVisible();
  await page.getByLabel("This series is a non-contrast axial head CT (every slice of one series).").check();
  await capture(page, folder, "01-assembled-native-series");
  const accepted = page.waitForResponse((response) => response.request().method() === "POST"
    && response.url().endsWith(`/cases/${caseId}/dicom-series/research-inference`));
  await page.getByRole("button", { name: "Run model" }).click();
  const response = await accepted;
  // The request only queues the job; the worker process runs the model.
  expect(response.status()).toBe(202);
  const queued = (await response.json()).queued_job;
  expect(queued.kind).toBe("RESEARCH_SERIES_INFERENCE");
  expect(queued.execution_mode).toBe("worker");
  const { job, waitedMs, serverSeconds } = await waitForJob(page.request, token, queued, { budgetMs, label: "native head CT series" });
  expect(job.attempts).toBe(1);
  expect(job.progress).toBe(100);
  expect(serverSeconds * 1000, `server time ${serverSeconds} s for ${SERIES_FILES.length} slices`).toBeLessThanOrEqual(budgetMs);
  // The saved result, read back from the database: every slice accounted for, pending human review.
  const headers = authHeaders(token);
  const run = await (await page.request.get(`/api/v1/research-inference/${job.result_ref.inference_run_id}`, { headers })).json();
  expect(run.status).toBe("COMPLETED");
  expect(run.research_output.type).toBe("series_slice_multilabel");
  expect(run.research_output.slices).toHaveLength(SERIES_FILES.length);
  expect(run.research_output.slices_analysed + run.research_output.slices_refused).toBe(SERIES_FILES.length);
  expect(run.findings.map((finding) => finding.review_status)).toEqual(["PENDING_HUMAN_REVIEW"]);
  const caseJobs = await (await page.request.get(`/api/v1/cases/${caseId}/jobs`, { headers })).json();
  expect(caseJobs.filter((item) => item.kind === "RESEARCH_SERIES_INFERENCE").map((item) => [item.id, item.status])).toEqual([[job.id, "SUCCEEDED"]]);
  const timing = { slices: SERIES_FILES.length, budget_seconds: budgetMs / 1000, server_seconds: serverSeconds, client_wait_seconds: waitedMs / 1000,
    job: { id: job.id, status: job.status, attempts: job.attempts, execution_mode: job.execution_mode, created_at: job.created_at, started_at: job.started_at, finished_at: job.finished_at },
    run: { id: run.id, execution_time_ms: run.execution_time_ms, slices_analysed: run.research_output.slices_analysed, slices_refused: run.research_output.slices_refused } };
  writeFileSync(path.join(folder, "series-job-timing.json"), JSON.stringify(timing, null, 2));
  testInfo.annotations.push({ type: "series-job-seconds", description: `${serverSeconds} of ${budgetMs / 1000} (${SERIES_FILES.length} slices)` });
  // The page shows the stored output once its polling sees the finished job.
  await expect(page.getByText(/^Model input: each slice alone/)).toBeVisible({ timeout: 15_000 });
  // Every label row of the series table shows a number; the result stays a research output pending review.
  await expect(page.getByRole("columnheader", { name: "Highest over the series", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Any intracranial haemorrhage", exact: true })).toBeVisible();
  await capture(page, folder, "02-series-model-output");
  await page.reload();
  await page.getByRole("radio", { name: "DICOM series" }).or(page.getByRole("button", { name: "DICOM series" })).first().click();
  await page.getByRole("button", { name: "Assemble series" }).click();
  await expect(page.getByRole("columnheader", { name: "Highest over the series", exact: true })).toBeVisible({ timeout: 30_000 });
  const restoredJobs = await (await page.request.get(`/api/v1/cases/${caseId}/jobs`, { headers })).json();
  expect(restoredJobs.filter(item => item.kind === "RESEARCH_SERIES_INFERENCE")).toHaveLength(1);
});
