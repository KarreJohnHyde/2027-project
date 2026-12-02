// META-10 forecast supervision in the real application: observed history and a descriptive trend from synthetic,
// dated laboratory results; a learned-model request abstains with its reason; another case sees none of this case's
// values; the panel fits a phone. All values are synthetic.
import { expect, test } from "@playwright/test";
import { enter, measure } from "./ui-measure.mjs";

async function addCreatinine(page, token, caseId, rows) {
  for (const [date, value] of rows) {
    const response = await page.request.post(`/api/v1/cases/${caseId}/lab-reports`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { report_title: "Synthetic renal panel", lab_name: "Synthetic laboratory", sample_type: "SERUM",
              collection_time: `${date}T08:00:00+00:00`, results: [{ code: "CREAT", value }] },
    });
    expect(response.ok(), await response.text()).toBeTruthy();
  }
}

async function check(panel, endpoint, kind) {
  await panel.getByRole("combobox", { name: "Forecast endpoint" }).selectOption({ label: endpoint });
  await panel.getByRole("combobox", { name: "Requested output" }).selectOption({ label: kind });
  await panel.getByRole("button", { name: "Check request", exact: true }).click();
}

test("observed history and a descriptive trend are shown; a learned-model request abstains; another case sees nothing", async ({ page }) => {
  const { token, caseId } = await enter(page, "SYNTHETIC-FORECAST");
  await addCreatinine(page, token, caseId, [["2026-01-10", 1.0], ["2026-03-10", 1.2], ["2026-05-10", 1.4]]);
  await page.goto("/biomarkers");
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Forecast supervision", exact: true }) });
  await expect(panel).toBeVisible();

  await check(panel, "Creatinine (kidney), mg/dL", "Measured trend (descriptive)");
  await expect(panel.getByText("Measured trend (descriptive, not a prediction)").first()).toBeVisible();
  await expect(panel.getByText(/It is not a forecast and is not extended past the last observation/)).toBeVisible();
  await expect(panel.getByRole("table").getByRole("row")).toHaveCount(4); // header + three observations
  await expect(panel.getByText(/^1 → 1\.4 mg\/dL over \d+ days \(3 observations\)/)).toBeVisible(); // formatNumber drops trailing zeros

  await check(panel, "Creatinine (kidney), mg/dL", "Learned model prediction");
  await expect(panel.getByText("Unsupported forecast").first()).toBeVisible();
  await expect(panel.getByText(/Abstained: .*Model unavailable/i)).toBeVisible();
  await expect(panel.getByText(/→/)).toHaveCount(0); // no trend line accompanies an abstention

  // A second case has no laboratory values: its panel abstains for lack of evidence.
  const other = await page.request.post("/api/v1/cases", { headers: { Authorization: `Bearer ${token}` }, data: { pseudonymous_id: "SYNTHETIC-FORECAST-EMPTY" } });
  expect(other.ok()).toBeTruthy();
  await page.goto("/biomarkers"); // reload so the case list includes the new case, then switch as a user would
  await page.getByRole("combobox", { name: "Selected case" }).selectOption({ label: "SYNTHETIC-FORECAST-EMPTY" });
  await expect(panel.getByRole("button", { name: "Check request", exact: true })).toBeVisible();
  await check(panel, "Creatinine (kidney), mg/dL", "Measured trend (descriptive)");
  await expect(panel.getByText("Insufficient evidence").first()).toBeVisible();
  await expect(panel.getByRole("table")).toHaveCount(0);

  await page.setViewportSize({ width: 390, height: 844 });
  const layout = await measure(page);
  expect(layout.overflow_x).toBeLessThanOrEqual(1);
});
