// UI/UX measurement (opt-in): MEDTWIN_UI_AUDIT_OUT=<folder> npx playwright test e2e/ui-audit.spec.mjs
// Records DOM geometry and screenshots of every navigable route at desktop, laptop and phone widths on the isolated
// synthetic stack. It asserts nothing; ui-layout.spec.mjs holds the regression assertions.
import { test } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { ROUTES, VIEWPORTS, enter, measure } from "./ui-measure.mjs";

const OUT = process.env.MEDTWIN_UI_AUDIT_OUT;
test.skip(!OUT, "set MEDTWIN_UI_AUDIT_OUT to record measurements");
test.setTimeout(900_000);

test("record layout geometry and screenshots for every route and viewport", async ({ page, browserName }) => {
  await enter(page);
  const results = { browser: `${browserName} ${page.context().browser()?.version() ?? ""}`, taken_at: new Date().toISOString(), routes: {} };
  for (const [name, viewport] of Object.entries(VIEWPORTS)) {
    mkdirSync(path.join(OUT, name), { recursive: true });
    await page.setViewportSize(viewport);
    for (const route of ROUTES) {
      const errors = [];
      const onError = (message) => { if (message.type() === "error") errors.push(message.text().slice(0, 200)); };
      page.on("console", onError);
      await page.goto(route);
      await page.locator("h1").first().waitFor({ state: "visible", timeout: 20_000 }).catch(() => {});
      await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => {});
      const key = `${name} ${route}`;
      results.routes[key] = { ...(await measure(page)), console_errors: errors };
      await page.screenshot({ path: path.join(OUT, name, `${route === "/" ? "overview" : route.slice(1).replaceAll("/", "_")}.png`), fullPage: true });
      page.off("console", onError);
    }
  }
  writeFileSync(path.join(OUT, "measurements.json"), JSON.stringify(results, null, 1));
});
