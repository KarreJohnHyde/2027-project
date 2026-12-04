import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

const gi = "gi_kvasir_v2_classifier";
const gastrovision = "gi_gastrovision_27class_classifier";
const fracture = "bone_fracture_detector";
const chest = "cxr_torchxrayvision_densenet121";
const empty = "No comparable report and model output in the available evidence.";
const limit = "Negative findings remain uncorroborated";

async function openCase(page) {
  const auth = await page.request.post("/api/v1/auth/login", { data: {
    username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD,
  } });
  expect(auth.ok()).toBe(true);
  const token = (await auth.json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };
  const created = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: `ui-alignment-${randomUUID()}` } });
  expect(created.status()).toBe(201);
  const caseId = (await created.json()).id;
  await page.addInitScript(({ token, caseId }) => {
    localStorage.setItem("medtwin_token", token);
    localStorage.setItem("medtwin.selectedCase", String(caseId));
  }, { token, caseId });
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    deidentified: "true", is_associated: "true",
    file: { name: "synthetic-pixel.png", mimeType: "image/png",
      buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2xkAAAAASUVORK5CYII=", "base64") },
  } });
  expect(upload.status()).toBe(201);
  return { caseId, uploadId: (await upload.json()).id };
}

function pair(modelId, runId, uploadId) {
  const label = modelId === chest ? "Pneumothorax" : modelId === fracture ? "fracture" : "polyps";
  return { model_id: modelId, model_run_id: runId, model_upload_id: uploadId, model_finding_id: 8,
    model_label: label, model_reading: modelId === chest ? "Below operating point" :
      modelId === fracture ? "Detection above display threshold" : "Highest-scoring image class",
    score: modelId === chest ? 0.1 : 0.91, report_upload_id: 72, report_page: 1, report_statement_id: 41,
    report_entity: label, report_status: modelId === gi ? "AFFIRMED" : "NEGATED", examination_id: 7,
    report_quote: modelId === gi ? "A polyp is present." : `No ${label.toLowerCase()}.`,
    is_discordant: modelId === fracture };
}

function output(modelId, positive) {
  if (modelId === gi || modelId === gastrovision) {
    const label = modelId === gi ? (positive ? "polyps" : "normal-pylorus")
      : (positive ? "Esophagitis" : "Normal esophagus");
    return { type: "classification", top_class: label, top_probability: 0.91, classes: [{ class: label, probability: 0.91 }] };
  }
  return { type: "detection", class: "fracture", image_size: [1, 1], display_score_threshold: 0.5,
    boxes: positive ? [{ bbox_xyxy: [0, 0, 1, 1], score: 0.91, above_display_threshold: true }] : [] };
}

// These fixtures exercise the rendering contract without executing an imaging model.
for (const modelId of [gi, fracture]) {
  test(`${modelId} discloses the positive-only scope for unpaired and paired runs`, async ({ page }) => {
    const { caseId, uploadId } = await openCase(page);
    const runs = [101, 102].map(id => ({ id, case_id: caseId, upload_id: uploadId, model_name: modelId,
      status: "COMPLETED", completed_at: "2026-01-01T10:00:00Z", research_provenance: {},
      research_output: output(modelId, id === 102) }));
    const items = [pair(modelId, 102, uploadId)];
    await page.route(`**/uploads/${uploadId}/research-inference`, route => route.fulfill({ json: { file_id: uploadId, runs } }));
    await page.route(`**/cases/${caseId}/concordance`, route => route.fulfill({ json: { case_id: caseId, items, truncated: false } }));
    await page.goto(`/imaging?upload=${uploadId}`);
    const panel = page.getByRole("region", { name: "Report comparison for this run" });
    await expect(panel.getByRole("note")).toContainText("only positive model findings");
    await expect(panel.getByRole("note")).toContainText(limit);
    await expect(panel.getByRole("note")).toContainText("without triggering a disagreement flag");
    await expect(panel.getByText(empty)).toBeVisible();
    await expect(panel.getByRole("row")).toHaveCount(0);
    await page.getByLabel("Stored research run").selectOption("102");
    await expect(panel.getByRole("note")).toContainText(limit);
    await expect(panel.getByText(items[0].is_discordant ? "Review disagreement" : "Report and model agree")).toBeVisible();
    await expect(panel.getByRole("link", { name: /Report #72/ })).toHaveAttribute("href", /upload=72/);
    await expect(panel.getByRole("link", { name: /run #102/ })).toHaveAttribute("href", `/imaging?upload=${uploadId}`);
    await page.goto("/multimodal");
    await expect(page.getByRole("note").filter({ hasText: limit })).toContainText("only positive model findings");
    await expect(page.getByText(items[0].model_reading, { exact: false })).toBeVisible();
    items.length = 0;
    await page.reload();
    await expect(page.getByText(empty)).toBeVisible();
    await expect(page.getByRole("note").filter({ hasText: limit })).toBeVisible();
  });
}

test("GastroVision classification remains visible without a report comparison", async ({ page }) => {
  const { caseId, uploadId } = await openCase(page);
  const run = { id: 103, case_id: caseId, upload_id: uploadId, model_name: gastrovision, status: "COMPLETED",
    completed_at: "2026-01-01T10:00:00Z", research_provenance: {}, research_output: output(gastrovision, true) };
  await page.route(`**/uploads/${uploadId}/research-inference`, route => route.fulfill({ json: { file_id: uploadId, runs: [run] } }));
  await page.goto(`/imaging?upload=${uploadId}`);
  await expect(page.getByText("Esophagitis", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Report comparison for this run" })).toHaveCount(0);
});

test("a chest score below the operating point can agree with a negated report", async ({ page }) => {
  const { caseId, uploadId } = await openCase(page);
  const items = [pair(chest, 211, uploadId)];
  await page.route(`**/cases/${caseId}/concordance`, route => route.fulfill({ json: { case_id: caseId, items, truncated: false } }));
  await page.goto("/multimodal");
  await expect(page.getByText("Below operating point", { exact: false })).toBeVisible();
  await expect(page.getByText("Report and model agree", { exact: true })).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: limit })).toHaveCount(0);

  await page.route("**/chest-radiograph-model", route => route.fulfill({ json: { available: true, publisher: {} } }));
  await page.route(`**/uploads/${uploadId}/chest-radiograph-analysis`, route => route.fulfill({ json: {
    id: 211, research_output: { attention: [], anatomy: [], findings: [], image_size: [1, 1],
      analysis_square: [0, 0, 1], input_checks: { status: "APPLICABLE" }, operating_point: 0.5, weak_margin: 0.1 },
  } }));
  await page.goto(`/imaging?upload=${uploadId}`);
  await page.getByLabel("This upload is a frontal (PA or AP) chest radiograph.").check();
  await page.getByRole("button", { name: "Run chest radiograph model" }).click();
  await expect(page.getByText("Report and model agree", { exact: true })).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: limit })).toHaveCount(0);
});
