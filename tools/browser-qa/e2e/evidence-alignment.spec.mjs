// META-05 evidence alignment and META-03 score semantics in the real application. Synthetic fixtures only.
import { expect, test } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { enter, measure } from "./ui-measure.mjs";

const fixtures = path.join(process.env.MEDTWIN_E2E_STATE, "fixtures");
mkdirSync(fixtures, { recursive: true });

test("case findings are aligned per finding without a combined probability, and scores are never shown as percentages", async ({ page }, testInfo) => {
  await enter(page, "SYNTHETIC-ALIGNMENT");
  await page.goto("/cases");
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Evidence alignment across modalities", exact: true }) });
  await expect(panel.getByText("No findings to align", { exact: true })).toBeVisible({ timeout: 30_000 });

  const report = path.join(fixtures, "alignment-report.txt");
  writeFileSync(report, ["SYNTHETIC E2E FIXTURE - NOT A PATIENT RECORD", "Report date: 2026-10-24",
    "Haemoglobin 13.2 g/dL (Reference range 12.0 - 15.5 g/dL)", "No pleural effusion is identified."].join("\n"));
  await page.goto("/upload", { waitUntil: "networkidle" });
  await page.setInputFiles("[data-testid=upload-file]", report);
  await page.check("[data-testid=same-case-confirmation]");
  await page.check("[data-testid=deidentified-attestation]");
  await page.click("[data-testid=upload-submit]");
  await expect(page.getByText(/^(Completed|Not run)$/i).first()).toBeVisible({ timeout: 90_000 });

  await page.goto("/cases", { waitUntil: "networkidle" });
  await expect(page.locator("[data-testid=finding-record]").first()).toBeVisible({ timeout: 30_000 });
  const sections = panel.locator("[data-testid=alignment]");
  await expect(sections.first()).toBeVisible({ timeout: 30_000 });
  await expect(sections.first().getByText(/combined probability: none computed/)).toBeVisible();
  await expect(sections.first().getByText(/Learned fusion: Declined/i)).toBeVisible();

  // Every score display names what its number is and never renders it as a percentage.
  const scores = page.locator("[data-testid=confidence-semantics]");
  await expect(scores.first()).toBeVisible();
  for (const text of await scores.allInnerTexts()) {
    expect(text).toMatch(/^(No score|Raw score|Uncalibrated score|Calibrated probability|Point estimate|Score meaning not declared)/);
    expect(text).not.toMatch(/\d+(\.\d+)?\s*%/);
  }

  await panel.screenshot({ path: testInfo.outputPath("alignment-panel.png") });
  await page.locator("[data-testid=finding-record]").first().screenshot({ path: testInfo.outputPath("finding-score.png") });
  console.log(`screenshots: ${testInfo.outputPath("")}`);
  await page.setViewportSize({ width: 390, height: 844 });
  expect((await measure(page)).overflow_x).toBeLessThanOrEqual(1);
});
