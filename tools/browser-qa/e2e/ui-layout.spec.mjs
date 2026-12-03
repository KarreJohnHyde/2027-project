// UI/UX layout regression (UI-01 to UI-16 of docs/implementation/UI_REMEDIATION_LEDGER_2026-11-27.md), measured in the real
// application on the isolated synthetic stack. Geometry is in CSS pixels; tolerances are stated per check.
import { expect, test } from "@playwright/test";
import { ROUTES, VIEWPORTS, enter, measure } from "./ui-measure.mjs";

const PROSE_ROUTES = ["/universal", "/cases", "/examples", "/prognosis-studio", "/multimodal", "/risk", "/arena", "/research/organ-coverage", "/models", "/validation", "/reports"];

async function open(page, route) {
  await page.goto(route);
  await page.locator("h1").first().waitFor({ state: "visible", timeout: 20_000 });
  await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => {});
  return measure(page);
}

test("Validation Center aligns uploads with its other evaluation controls", async ({ page }) => {
  await enter(page);
  await page.goto("/validation");
  const task = page.getByTestId("evaluation-task");
  for (const viewport of [VIEWPORTS.desktop, { width: 900, height: 800 }]) {
    await page.setViewportSize(viewport);
    await task.selectOption("segmentation");
    const [select, reference, predicted, spacing] = await Promise.all([
      task.boundingBox(),
      page.getByLabel("Reference mask", { exact: true }).boundingBox(),
      page.getByLabel("Predicted mask", { exact: true }).boundingBox(),
      page.getByLabel("Spacing x", { exact: true }).boundingBox(),
    ]);
    expect(reference.y).toBeCloseTo(select.y, 0);
    expect(predicted.y).toBeCloseTo(spacing.y, 0);
    for (const box of [select, reference, predicted, spacing]) expect(box.height).toBeCloseTo(36, 0);
  }
});

test("shell: header and brand share one 56 px line, header controls are 32 px, the nav scrolls with an affordance", async ({ page }) => {
  await enter(page);
  await page.setViewportSize(VIEWPORTS.desktop);
  const shell = await open(page, "/");
  // UI-01: brand block and header have the same height and bottom edge (divider continuity), within 1 px.
  expect(Math.abs(shell.brand.h - shell.header.h)).toBeLessThanOrEqual(1);
  expect(Math.abs(shell.brand.y + shell.brand.h - (shell.header.y + shell.header.h))).toBeLessThanOrEqual(1);
  // UI-02: every interactive header control is 32 px on desktop (the passive status pill is also 32 px now).
  for (const control of shell.controls) expect(Math.abs(control.h - 32), `${control.label} is ${control.h}px`).toBeLessThanOrEqual(1);
  expect(Math.abs(shell.pill.h - 32)).toBeLessThanOrEqual(1);
  // UI-05: the list scrolls inside its own region above the footer, and shows a scroll shade while more is below.
  expect(shell.nav.overflow_y).toBe("auto");
  expect(shell.nav.scroll_h).toBeGreaterThan(shell.nav.client_h);
  expect(shell.nav.y + shell.nav.h).toBeLessThanOrEqual(shell.nav_footer.y + 1);
  const nav = page.getByRole("navigation", { name: "Primary" });
  expect(await nav.evaluate((element) => getComputedStyle(element).backgroundImage)).toContain("radial-gradient");
  const last = nav.getByRole("link").last();
  await last.focus(); // keyboard users reach the final link; the browser scrolls it into view
  const [lastBox, navBox] = await Promise.all([last.boundingBox(), nav.boundingBox()]);
  expect(lastBox.y + lastBox.height).toBeLessThanOrEqual(navBox.y + navBox.height + 1);
  // UI-06: KPI values use tabular numerals.
  expect(shell.metrics.length).toBeGreaterThan(0);
  for (const value of shell.metrics) expect(value).toContain("tabular-nums");
  // UI-10: overview cards keep their content height instead of stretching to the tallest neighbour.
  const activity = page.locator("section").filter({ has: page.getByRole("heading", { name: "Recent activity", exact: true }) });
  const fit = await activity.evaluate((element) => ({ card: element.getBoundingClientRect().height, row: element.parentElement.getBoundingClientRect().height }));
  expect(fit.card + 40).toBeLessThan(fit.row); // the short card no longer fills the taller row
});

test("pages: header order, badges, sticky rail, prose measure and readable sizes", async ({ page }) => {
  await enter(page);
  await page.setViewportSize(VIEWPORTS.desktop);
  // UI-07: the report page starts with its one h1.
  const reports = await open(page, "/reports");
  expect(reports.h1.count).toBe(1);
  expect(reports.h1.first.y).toBeLessThan(200);
  // UI-03, UI-09, UI-14 on /universal.
  const universal = await open(page, "/universal");
  for (const badge of universal.badges) expect(badge.icons, badge.text).toBeLessThanOrEqual(1);
  const bar = universal.badges.slice(0, 3).map((badge) => badge.h);
  expect(Math.max(...bar) - Math.min(...bar)).toBeLessThanOrEqual(1);
  expect(universal.asides[0].position).toBe("sticky");
  // The full search placeholder fits its field (it was cut to "synony" in a 15rem rail).
  const search = page.getByRole("textbox", { name: "Search conditions and anatomy" });
  const fit = await search.evaluate((input) => {
    const style = getComputedStyle(input);
    const context = document.createElement("canvas").getContext("2d");
    context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const room = input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    return { needed: context.measureText(input.placeholder).width, room };
  });
  expect(fit.needed).toBeLessThanOrEqual(fit.room);
  // UI-04: page actions align with the title block, not the end of a long description.
  const imaging = await open(page, "/imaging");
  if (imaging.page_actions) expect(Math.abs(imaging.page_actions.y - imaging.h1.first.y)).toBeLessThanOrEqual(12);
  // UI-12 and UI-14 across the routes the audit named.
  for (const route of PROSE_ROUTES) {
    const result = await open(page, route);
    expect(result.prose_max, `${route} prose width`).toBeLessThanOrEqual(760);
  }
  for (const route of ["/universal", "/models", "/arena"]) {
    const result = await open(page, route);
    expect(result.tiny, `${route} text under 11 px`).toEqual([]);
  }
});

test("universal workspace: fewer nested boxes, every notice kept (UI-09)", async ({ page }) => {
  await enter(page);
  await page.setViewportSize(VIEWPORTS.desktop);
  await open(page, "/universal");
  const borders = (locator) => locator.evaluate((element) => {
    const style = getComputedStyle(element);
    return [style.borderTopWidth, style.borderRightWidth, style.borderBottomWidth, style.borderLeftWidth].map(parseFloat);
  });
  // The case panels' tab bar is a row with a bottom rule, not a box around the tabs.
  const tabs = page.getByRole("tablist", { name: "Case workspace panels" });
  await expect(tabs).toBeVisible();
  const [top, right, bottom, left] = await borders(tabs.locator(".."));
  expect([top, right, left]).toEqual([0, 0, 0]);
  expect(bottom).toBeGreaterThan(0);
  // The ICD-10 reference notice keeps its text, with a single rule instead of a box.
  const notice = page.getByText(/Official classification reference/).locator("..");
  if (await notice.count()) {
    const [noticeTop, noticeRight, noticeBottom, noticeLeft] = await borders(notice.first());
    expect([noticeTop, noticeRight, noticeBottom]).toEqual([0, 0, 0]);
    expect(noticeLeft).toBeGreaterThan(0);
  }
  // Model tiles inside the capability card are tinted, not bordered boxes inside a bordered card.
  for (const tile of await page.getByRole("link", { name: "Inspect input contract" }).locator("..").all()) {
    expect((await borders(tile)).every((width) => width === 0)).toBe(true);
  }
  // Nothing safety-relevant was removed with the borders.
  for (const text of ["Clinical activation disabled", "Catalogue ≠ diagnosis"]) await expect(page.getByText(text, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Export evidence snapshot" })).toBeVisible();
});

test("loading keeps the page heading (UI-11)", async ({ page }) => {
  await enter(page);
  await page.setViewportSize(VIEWPORTS.desktop);
  for (const [route, api] of [["/research/analytics", "**/api/v1/analytics/research"], ["/risk", "**/api/v1/risk/registry"]]) {
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route(api, async (request) => { await held; await request.continue(); });
    await page.goto(route);
    await expect(page.getByRole("status").filter({ hasText: /Loading|Computing/ }).first()).toBeVisible();
    await expect(page.locator("h1")).toHaveCount(1);
    const before = await page.locator("h1").boundingBox();
    release();
    await page.waitForLoadState("networkidle", { timeout: 20_000 }).catch(() => {});
    await expect(page.locator("h1")).toHaveCount(1);
    const after = await page.locator("h1").boundingBox();
    expect(Math.abs(after.y - before.y)).toBeLessThanOrEqual(1); // no layout jump of the heading
    await page.unroute(api);
  }
});

test("every route: one h1 and no page-level horizontal overflow at desktop, phone and 320 px", async ({ page }) => {
  test.setTimeout(600_000);
  await enter(page);
  for (const viewport of [VIEWPORTS.desktop, VIEWPORTS.phone, { width: 320, height: 640 }]) {
    await page.setViewportSize(viewport);
    for (const route of ROUTES) {
      const result = await open(page, route);
      expect(result.overflow_x, `${route} at ${viewport.width}px`).toBeLessThanOrEqual(1);
      expect(result.h1.count, `${route} at ${viewport.width}px`).toBe(1);
    }
  }
});

test("tablet, short desktop, dark theme and 125 % text keep the shell usable", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  await enter(page);
  const routes = ["/", "/universal", "/cases", "/reports", "/models"];
  const cases = [
    { name: "tablet-768", viewport: { width: 768, height: 1024 } },
    { name: "short-desktop", viewport: { width: 1440, height: 640 } },
    { name: "dark-desktop", viewport: VIEWPORTS.desktop, dark: true },
    { name: "text-125-laptop", viewport: VIEWPORTS.laptop, scale: "125%" },
  ];
  for (const variant of cases) {
    await page.setViewportSize(variant.viewport);
    await page.emulateMedia({ colorScheme: variant.dark ? "dark" : "light" });
    for (const route of routes) {
      await page.goto(route);
      if (variant.scale) await page.evaluate((scale) => { document.documentElement.style.fontSize = scale; }, variant.scale);
      await page.locator("h1").first().waitFor({ state: "visible", timeout: 20_000 });
      const result = await measure(page);
      expect(result.overflow_x, `${route} ${variant.name}`).toBeLessThanOrEqual(1);
      expect(result.h1.count, `${route} ${variant.name}`).toBe(1);
      if (variant.viewport.width >= 1024) expect(result.nav.y + result.nav.h, `${route} ${variant.name} nav`).toBeLessThanOrEqual(result.nav_footer.y + 1);
    }
    await page.screenshot({ path: testInfo.outputPath(`${variant.name}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
});

test("phone header: a readable case picker, 40 px touch targets and every action reachable (UI-02, UI-16)", async ({ page }) => {
  await enter(page);
  for (const viewport of [VIEWPORTS.phone, { width: 360, height: 740 }, { width: 320, height: 640 }]) {
    await page.setViewportSize(viewport);
    const result = await open(page, "/");
    // 320 px leaves 109 px beside three 40 px touch targets; wider phones get at least 120 px.
    expect(result.select.w, `case picker at ${viewport.width}px`).toBeGreaterThanOrEqual(viewport.width >= 360 ? 120 : 100);
    for (const control of result.controls) expect(control.h, `${control.label} at ${viewport.width}px`).toBeGreaterThanOrEqual(39);
    await expect(page.getByRole("button", { name: "New case", exact: true })).toBeHidden(); // on phones, cases are created on /cases
    await expect(page.getByRole("button", { name: "Add evidence", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Theme:/ })).toBeHidden();
  }
  // The theme stays reachable in Settings on phones.
  await page.goto("/settings");
  await expect(page.getByRole("radiogroup", { name: "Theme" })).toBeVisible();
});
