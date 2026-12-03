import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { researchRun } from "./jobs.mjs";
import { missingLocalArtifacts, modelArtifact } from "./local-artifacts.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");

async function session(page) {
  const login = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(login.ok()).toBeTruthy();
  const token = (await login.json()).access_token, headers = { Authorization: `Bearer ${token}` };
  const response = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: `SYNTHETIC-ENABLEMENT-${Date.now()}` } });
  expect(response.ok()).toBeTruthy();
  const caseId = (await response.json()).id;
  await page.addInitScript(({ token, caseId }) => { localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(caseId)); }, { token, caseId });
  return { token, headers, caseId };
}

test("longitudinal metadata checks run without activating an unavailable cohort", async ({ page }) => {
  const { headers } = await session(page);
  await page.goto("/risk");
  await page.getByRole("button", { name: "Test synthetic longitudinal intake", exact: true }).click();
  const result = page.getByRole("region", { name: "Longitudinal intake result" });
  await expect(result).toContainText("Metadata checks passed: 3 patients, 9 examinations.");
  await expect(result).toContainText("Longitudinal Dataset Unavailable", { ignoreCase: true });
  const template = await (await page.request.get("/api/v1/research/longitudinal-template", { headers })).json();
  template.patients[0].examinations[0].patient_link_id = "UNCONFIRMED-OTHER-PATIENT";
  await page.getByLabel("Longitudinal cohort metadata file").setInputFiles({ name: "synthetic-invalid-linkage.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(template)) });
  await expect(result).toContainText("Metadata needs correction");
  await expect(result).toContainText("Patient Linkage Unverified", { ignoreCase: true });
  const state = await (await page.request.get("/api/v1/research/longitudinal-readiness", { headers })).json();
  expect(state.status).toBe("LONGITUDINAL_DATASET_UNAVAILABLE");
  expect(state.training_authorized).toBe(false); expect(state.patient_specific_mapping_activated).toBe(false);
});

test("legacy brain entry dispatches real CT inference with the specialist identity", async ({ page }) => {
  const modelId = "brain_ct_rsna_ich_classifier";
  const control = process.env.MEDTWIN_E2E_NATIVE_CT_FILE || ".cache/e2e-controls/public-ct-control.png";
  const missing = missingLocalArtifacts([control, modelArtifact(modelId, "checkpoint_path"), modelArtifact(modelId, "ood_reference_path")]);
  test.skip(missing.length > 0, `Requires: ${missing.join(", ")}`);
  const { token, headers, caseId } = await session(page);
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    file: { name: "public-ct-control.png", mimeType: "image/png", buffer: readFileSync(path.resolve(ROOT, control)) }, deidentified: "true", is_associated: "true" } });
  expect(upload.ok()).toBeTruthy(); const fileId = (await upload.json()).id;
  await page.goto("/models?search=brain_imaging_adapter");
  await page.getByRole("radio", { name: "Model cards", exact: true }).check();
  await page.getByRole("button", { name: "Open specialist dispatcher", exact: true }).click();
  await page.getByLabel("Compatibility source contract and task").selectOption("0");
  await expect(page.getByText(/^Required source:/)).toContainText("non-contrast axial head CT slice");
  await page.getByLabel("Compatibility source upload").selectOption(String(fileId));
  await page.getByLabel("I checked the source against the selected provider's complete input contract.").check();
  const pending = page.waitForResponse(r => r.url().endsWith(`/uploads/${fileId}/compatibility-inference`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Run selected specialist", exact: true }).click();
  const response = await pending;
  expect(response.ok(), await response.text()).toBeTruthy();
  const dispatch = (await response.json()).compatibility_dispatch;
  expect(dispatch.provider_id).toBe("brain_ct_rsna_ich_classifier");
  expect(dispatch.original_architecture_available).toBe(false);
  const run = await researchRun(page.request, token, response, { label: "Explicit legacy compatibility CT dispatch" });
  expect(run.status).toBe("COMPLETED"); expect(run.model_name).toBe("brain_ct_rsna_ich_classifier");
  await expect(page.getByText(/Research only.*not clinically validated/).first()).toBeVisible();
  const refused = await page.request.post(`/api/v1/uploads/${fileId}/compatibility-inference`, { headers, data: {
    model_id: "brain_imaging_adapter", task: "segmentation", declared_input_type: "CT", attest_source_input: true } });
  expect(refused.status()).toBe(400);
});
