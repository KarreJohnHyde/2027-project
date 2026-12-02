import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

async function enter(page) {
  const response = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(response.ok()).toBeTruthy();
  const token = (await response.json()).access_token;
  const result = await page.request.post("/api/v1/cases", { headers: { Authorization: `Bearer ${token}` }, data: { pseudonymous_id: `SYNTHETIC-USABILITY-${randomUUID().slice(0, 8)}` } });
  expect(result.ok()).toBeTruthy(); const record = await result.json();
  await page.addInitScript(({ token, id }) => { localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(id)); }, { token, id: record.id });
  await page.goto("/models");
  await expect(page.getByRole("heading", { name: "Models and activation gates", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Refresh registry", exact: true })).toBeEnabled({ timeout: 30000 });
}

test("workspace search supports keyboard navigation, traps focus and restores its trigger", async ({ page }) => {
  await enter(page);
  const trigger = page.getByRole("button", { name: "Search workspace (Ctrl+K)", exact: true });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Find a workspace", exact: true });
  const search = dialog.getByRole("textbox", { name: "Search workspace pages", exact: true });
  await expect(search).toBeFocused();
  await search.fill("processing");
  await expect(dialog.getByRole("status")).toHaveText("2 destinations");
  await search.press("ArrowDown");
  await expect(dialog.getByRole("button", { name: /Processing diagnostics/ })).toBeFocused();
  await dialog.getByRole("button", { name: "Close dialog", exact: true }).focus();
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.locator("button").last()).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(dialog.getByRole("button", { name: "Close dialog", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible(); await expect(trigger).toBeFocused();
  expect(await page.evaluate(() => document.body.style.overflow)).not.toBe("hidden");
  await page.keyboard.press("Control+k"); await search.fill("processing"); await search.press("Enter");
  await expect(page).toHaveURL(/\/processing$/);
  await expect(page.getByRole("heading", { name: "Processing diagnostics", exact: true }).first()).toBeVisible();
});

test("model search and recovery filters agree across the evidence matrix and cards", async ({ page }, testInfo) => {
  await enter(page);
  const search = page.getByRole("textbox", { name: "Search models", exact: true });
  await search.fill("blood_smear_malaria");
  await expect(page.getByRole("status").filter({ hasText: "Showing 1 of" })).toBeVisible();
  await expect(page.getByRole("table").getByText("blood_smear_malaria_cell_classifier", { exact: true })).toBeVisible();
  await page.getByRole("radio", { name: "Model cards", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Malaria|malaria/ })).toBeVisible();
  await search.fill("SYNTHETIC_NO_SUCH_MODEL");
  await expect(page.getByText("No models match these filters", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Show all models", exact: true }).click();
  await expect(search).toHaveValue("");
  await page.getByRole("combobox", { name: "Research availability", exact: true }).selectOption("attention");
  await search.fill("ct_kidney_tumour");
  await expect(page.getByText("FAILED TARGET: zero held-out Dice for renal_tumour. Upload inference is blocked; a zero mask must not imply absence of disease.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Clear filters", exact: true }).click();
  await search.fill("echonet");
  await expect(page.getByText(/One-epoch, 16-video development control; negative test R2/)).toBeVisible();
  await expect(page.getByText("R(2+1)-D spatiotemporal convolutional network", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("model-discovery-desktop.png"), fullPage: true });
});

test("mobile navigation and search remain usable without horizontal overflow", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await enter(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("button", { name: "Search workspace (Ctrl+K)", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Find a workspace", exact: true });
  await dialog.getByRole("textbox", { name: "Search workspace pages", exact: true }).fill("zzzz-no-page");
  await expect(dialog.getByText("No matching workspace", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("workspace-search-mobile.png"), fullPage: true });
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  await page.getByRole("navigation", { name: "Primary", exact: true }).getByRole("link", { name: "Processing diagnostics", exact: true }).click();
  await expect(page).toHaveURL(/\/processing$/);
});
