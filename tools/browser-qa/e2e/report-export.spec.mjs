// Report generation through the application's own report path, on the isolated QA stack with a synthetic report only.
// The Reports page offers "Export JSON" and "Print / save PDF" (window.print()); this test exports the JSON and prints
// the same page to PDF with the browser's print engine (page.pdf after emulating print media), which is what the
// button does in a user's browser. Screens, the PDF and the JSON go to MEDTWIN_E2E_SCREENSHOT_DIR and
// MEDTWIN_E2E_REPORT_DIR (defaults: the test's output folder). No patient document is used.
import { expect, test } from "@playwright/test";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { settleReports } from "./jobs.mjs";

// Anatomy models are published locally only (public/anatomy is not in Git; CI builds without them).
// MEDTWIN_E2E_NO_ANATOMY_ASSETS=1 reproduces that on a workstation by answering every model request with 404.
const ANATOMY_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../public/anatomy");
const anatomyModelsPublished = process.env.MEDTWIN_E2E_NO_ANATOMY_ASSETS !== "1" && existsSync(ANATOMY_DIR)
  && readdirSync(ANATOMY_DIR, { recursive: true }).some((name) => String(name).endsWith(".glb"));

test.use({ viewport: { width: 1536, height: 1024 }, launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

const SYNTHETIC_REPORT = [
  "SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT",
  "Report date: 2026-03-14",
  "Serum creatinine 1.1 mg/dL (0.7 - 1.3)",
  "Hemoglobin 13.2 g/dL (13.0 - 17.0)",
  "Glucose 92 mg/dL (70 - 100)",
  "No pleural effusion.",
  "Possible mild hepatic steatosis.",
  "Rule out pulmonary embolism.",
].join("\n") + "\n";

async function post(page, endpoint, token, data, multipart) {
  const response = await page.request.post(`/api/v1${endpoint}`, { headers: token ? { Authorization: `Bearer ${token}` } : {}, ...(multipart ? { multipart } : { data }) });
  expect(response.ok(), `${endpoint}: HTTP ${response.status()}`).toBeTruthy();
  return response.json();
}

function folders(testInfo) {
  const screens = process.env.MEDTWIN_E2E_SCREENSHOT_DIR ? path.join(process.env.MEDTWIN_E2E_SCREENSHOT_DIR, "report-export") : testInfo.outputPath("screens");
  const reports = process.env.MEDTWIN_E2E_REPORT_DIR || testInfo.outputPath("reports");
  mkdirSync(screens, { recursive: true });
  mkdirSync(reports, { recursive: true });
  return { screens, reports };
}

async function capture(page, folder, name) {
  await expect(page.locator("main")).toBeVisible();
  await page.screenshot({ path: path.join(folder, `${name}.png`), fullPage: true });
}

test("synthetic report is analysed, reviewed and exported as JSON and a printed PDF", async ({ page }, testInfo) => {
  test.setTimeout(240_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  if (!anatomyModelsPublished) await page.route("**/anatomy/**/*.glb", (route) => route.fulfill({ status: 404, body: "Anatomy model not published in this build." }));
  const { screens, reports } = folders(testInfo);
  const login = await post(page, "/auth/login", null, { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD });
  const token = login.access_token;
  const caseRecord = await post(page, "/cases", token, { pseudonymous_id: `REPORT-EXPORT-${randomUUID().slice(0, 8)}`, description: "Synthetic report export test. Research only; no patient identity." });
  await page.addInitScript(({ token, caseId }) => {
    localStorage.setItem("medtwin_token", token);
    localStorage.setItem("medtwin.selectedCase", String(caseId));
  }, { token, caseId: caseRecord.id });
  await post(page, `/cases/${caseRecord.id}/uploads`, token, undefined, {
    file: { name: "synthetic-lab-report.txt", buffer: Buffer.from(SYNTHETIC_REPORT), mimeType: "text/plain" }, deidentified: "true", is_associated: "true",
  });
  const processed = await settleReports(page.request, token, await post(page, `/cases/${caseRecord.id}/workflow/process-reports`, token, {}));
  expect(processed.results[0].status).toBe("SUCCEEDED");
  const measurements = await (await page.request.get(`/api/v1/cases/${caseRecord.id}/measurements`, { headers: { Authorization: `Bearer ${token}` } })).json();
  const creatinine = measurements.find((row) => row.name === "creatinine");
  expect(creatinine?.value).toBe(1.1);
  expect(creatinine?.unit).toBe("mg/dL");
  writeFileSync(path.join(reports, "measurements.json"), JSON.stringify(measurements, null, 2));

  await page.goto("/documents");
  await page.getByLabel("Report", { exact: true }).selectOption({ label: "synthetic-lab-report.txt" });
  await expect(page.locator('[data-testid="source-statement"]').first()).toBeVisible();
  await capture(page, screens, "01-document-intelligence");
  await page.goto("/documents/verify");
  // Source-linked values with their printed intervals, and the clinical context of each statement, are shown for review.
  await expect(page.getByRole("heading", { name: "Check extracted values against the source" })).toBeVisible();
  await expect(page.getByText("Creatinine 1.1 mg/dL").first()).toBeVisible();
  await expect(page.getByText("Interval 0.7 - 1.3").first()).toBeVisible();
  await expect(page.getByText("Negated").first()).toBeVisible();
  await expect(page.getByText("Uncertain").first()).toBeVisible();
  await capture(page, screens, "02-document-verification");

  await page.goto("/reports");
  const exportButton = page.getByRole("button", { name: "Export JSON" });
  await expect(exportButton).toBeEnabled({ timeout: 90_000 });
  await expect(page.getByRole("button", { name: "Print / save PDF" })).toBeEnabled();
  // QA F01: a rule-out mention keeps its HYPOTHETICAL qualifier beside the assertion in the synthesis, on screen and in print.
  const ruleOut = page.getByTestId("report-synthesis-section").getByRole("row").filter({ hasText: "Pulmonary embolism" });
  await expect(ruleOut.locator('[title="HYPOTHETICAL"]')).toBeVisible();
  await capture(page, screens, "03-report-view");
  const [download] = await Promise.all([page.waitForEvent("download"), exportButton.click()]);
  const jsonPath = path.join(reports, "case-report-export.json");
  await download.saveAs(jsonPath);
  const exported = JSON.parse(readFileSync(jsonPath, "utf8"));
  expect(JSON.stringify(exported)).toContain("creatinine");
  await page.emulateMedia({ media: "print" });
  // QA F06: in print the report identity comes first and the synthesis follows as an appendix.
  const titleBox = await page.getByRole("heading", { name: /MedTwin research evidence report/ }).boundingBox();
  const synthesisBox = await page.getByTestId("report-synthesis-section").boundingBox();
  expect(titleBox && synthesisBox && titleBox.y < synthesisBox.y).toBe(true);
  const pdfPath = path.join(reports, "case-report-print.pdf");
  await page.pdf({ path: pdfPath, format: "A4", printBackground: true, margin: { top: "12mm", bottom: "12mm", left: "10mm", right: "10mm" } });
  await page.emulateMedia({ media: "screen" });
  expect(readFileSync(pdfPath).subarray(0, 5).toString()).toBe("%PDF-");

  await page.goto("/models");
  await expect(page.getByRole("heading").first()).toBeVisible();
  await capture(page, screens, "04-model-registry");
  await page.goto("/validation");
  await expect(page.getByRole("heading").first()).toBeVisible();
  await capture(page, screens, "05-validation-center");
  await page.goto("/anatomy-studio");
  await expect(page.locator("canvas").first()).toBeVisible({ timeout: 60_000 });
  // Without published models (CI), the studio says so explicitly and never starts a load that would fail.
  if (!anatomyModelsPublished) await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible({ timeout: 30_000 });
  else await expect(page.getByTestId("anatomy-assets-unavailable")).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  await capture(page, screens, `06-anatomy-studio${anatomyModelsPublished ? "" : "-models-unavailable"}`);
  expect(errors).toEqual([]);
});
