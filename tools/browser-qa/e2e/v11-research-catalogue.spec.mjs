import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test.beforeEach(async ({ page }) => {
  const login = await page.request.post("/api/v1/auth/login", {
    data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD },
  });
  expect(login.ok()).toBe(true);
  await page.addInitScript(token => localStorage.setItem("medtwin_token", token), (await login.json()).access_token);
});

test("browse the registered lung profile hierarchy in both directions", async ({ page }) => {
  await page.goto("/research/organ-coverage?organ=organ%3Arespiratory%3Aleft-upper-lung-lobe");
  await page.getByRole("link", { name: "Left lung", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Left lung", exact: true })).toBeVisible();
  await page.getByText(/^Substructure profiles \(/).click();
  const upper = page.getByRole("link", { name: /left upper (lung )?lobe/i });
  await upper.click();
  expect(new URL(page.url()).searchParams.get("organ")).toBe("organ:respiratory:left-upper-lung-lobe");
  await expect(page.getByText(/Mapped targets.*lung_upper_lobe_left/)).toBeVisible();
});

test("export the VerSe source comparison with unsupported transitional levels retained", async ({ page }) => {
  await page.goto("/datasets");
  await page.getByRole("radio", { name: "Expansion roadmap" }).click();
  await page.getByText("VerSe CT label comparison", { exact: true }).click();
  await expect(page.getByText(/24 of 26 annotated vertebral levels/)).toBeVisible({ timeout: 60_000 });
  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export label comparison" }).click();
  const report = JSON.parse(await readFile(await (await pending).path(), "utf8"));
  expect(report.rows).toHaveLength(28);
  expect(report.rows.filter(row => row.state === "NO_MATCHING_OUTPUT").map(row => row.anatomy)).toEqual(["L6", "T13"]);
  expect(report.evaluation_status).toBe("LABEL_COMPARISON_ONLY");
});
