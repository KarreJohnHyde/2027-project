import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";

async function session(page) {
  const response = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(response.ok()).toBeTruthy();
  const token = (await response.json()).access_token;
  const created = await page.request.post("/api/v1/cases", { headers: { Authorization: `Bearer ${token}` }, data: { pseudonymous_id: `SYNTHETIC-EXPANSION-${randomUUID().slice(0,8)}` } });
  expect(created.ok()).toBeTruthy();
  const record = await created.json();
  await page.addInitScript(({token, caseId}) => { localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(caseId)); }, {token, caseId: record.id});
  return { token, caseId: record.id };
}

test("paired protocol is evaluated, saved and downloaded through Validation Center", async ({ page }) => {
  await session(page);
  await page.goto("/validation");
  await page.getByLabel("Paired benchmark protocol").setInputFiles(fileURLToPath(new URL("../../../docs/fixtures/paired-benchmark-v1.json", import.meta.url)));
  await page.getByRole("checkbox", { name: /this protocol contains only de-identified/ }).check();
  await page.getByRole("button", { name: "Evaluate paired protocol", exact: true }).click();
  await expect(page.getByText(/Saved run \d+ · 4 supplied samples/)).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download paired evaluation", exact: true }).click();
  const result = JSON.parse(readFileSync(await (await download).path(), "utf8"));
  expect(result.comparisons[0].n).toBe(3);
  expect(result.clinical_activation).toBe(false);
  expect(result.evaluation_context.reporting_status).toBe("EXPLORATORY");
});

test("temporal baseline protocol computes recorded outcomes and downloads without enabling forecasts", async ({ page }) => {
  await session(page);
  await page.goto("/validation");
  await page.getByLabel("Temporal benchmark protocol").setInputFiles(fileURLToPath(new URL("../../../docs/fixtures/temporal-benchmark-v1.json", import.meta.url)));
  await page.getByRole("checkbox", { name: /protocol contains authorized, de-identified observations/ }).check();
  await page.getByRole("button", { name: "Evaluate temporal baselines", exact: true }).click();
  await expect(page.getByText(/3 observed outcome comparisons/)).toBeVisible();
  await expect(page.getByText(/linear: MAE 0 fixture_unit/)).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download temporal evaluation", exact: true }).click();
  const result = JSON.parse(readFileSync(await (await download).path(), "utf8"));
  expect(result.metrics.persistence.mae).toBe(2);
  expect(result.status).toBe("SYNTHETIC_SOFTWARE_TEST");
  expect(result.live_forecast_eligible).toBe(false);
  expect(result.clinical_activation).toBe(false);
  expect(result.evaluation_context.reporting_status).toBe("EXPLORATORY");
  await page.reload();
  await page.getByRole("radio", { name: "Runs", exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: `#${result.run_id}` });
  await row.getByRole("button", { name: "Open", exact: true }).click();
  await expect(page.getByText(/3 observed outcome comparisons/)).toBeVisible();
});

test("private annotation snapshot download retains source hashes and training refusal", async ({ page }) => {
  const {token, caseId} = await session(page);
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers: { Authorization: `Bearer ${token}` }, multipart: { deidentified: "true", file: { name: "synthetic.txt", mimeType: "text/plain", buffer: Buffer.from("SYNTHETIC SOFTWARE FIXTURE\nGlucose 90 mg/dL.\n") } } });
  expect(upload.ok()).toBeTruthy();
  await page.goto("/reports");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export annotation snapshot", exact: true }).click();
  const result = JSON.parse(readFileSync(await (await download).path(), "utf8"));
  expect(result.snapshot.sources).toHaveLength(1);
  expect(result.snapshot.sources[0].sha256).toMatch(/^[a-f0-9]{64}$/);
  expect(result.snapshot.training_eligible).toBe(false);
});

test("native slice links select the requested plane after initial and same-page navigation", async ({ page }) => {
  const {token, caseId} = await session(page);
  // Original NIfTI-1 software phantom, no medical data or prediction. Coded anisotropic RAS geometry.
  const bytes = Buffer.alloc(352 + 8*8*8*4);
  bytes.writeInt32LE(348, 0); bytes.writeInt16LE(3, 40);
  for (let axis=0; axis<3; axis++) { bytes.writeInt16LE(8, 42+2*axis); bytes.writeFloatLE(axis+1, 80+4*axis); }
  bytes.writeInt16LE(16, 70); bytes.writeInt16LE(32, 72); bytes.writeFloatLE(352, 108);
  bytes[123]=2; bytes.write("SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT", 148);
  bytes.writeInt16LE(1, 254);
  bytes.writeFloatLE(1, 280); bytes.writeFloatLE(2, 300); bytes.writeFloatLE(3, 320);
  bytes.write("n+1\0", 344);
  for (let index=0; index<512; index++) bytes.writeFloatLE(index, 352+4*index);
  const uploaded = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers: { Authorization: `Bearer ${token}` }, multipart: { deidentified: "true", file: { name: "synthetic-native.nii", mimeType: "application/octet-stream", buffer: bytes } } });
  expect(uploaded.ok()).toBeTruthy(); const id=(await uploaded.json()).id;
  // The first NIfTI preview can initialize its optional local reader. Assert the actual
  // source metadata response within a bounded budget before checking the slice controls.
  const metadata = page.waitForResponse((response) => response.url().endsWith(`/uploads/${id}/imaging/metadata`), { timeout: 30_000 });
  await page.goto(`/imaging?upload=${id}&nativeSlice=1`);
  expect((await metadata).status()).toBe(200);
  await expect(page.getByRole("slider", {name: "Slice index", exact: true})).toHaveValue("1");
  await page.evaluate((url) => { history.pushState(null, "", url); window.dispatchEvent(new PopStateEvent("popstate")); }, `/imaging?upload=${id}&nativeSlice=5`);
  await expect(page.getByRole("slider", {name: "Slice index", exact: true})).toHaveValue("5");
  await expect(page.getByAltText(/synthetic-native.nii slice 6/)).toBeVisible();
});
