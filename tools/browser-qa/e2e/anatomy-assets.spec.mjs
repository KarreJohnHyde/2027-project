import { expect, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { syntheticGlb } from "../fixtures/synthetic-glb.mjs";

test.use({ viewport: { width: 1536, height: 1024 }, launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

const bytes = syntheticGlb();
const fixturePath = "/anatomy/test-only/synthetic-triangle";
const manifest = JSON.parse(readFileSync(new URL("../../../public/anatomy/manifest.json", import.meta.url), "utf8"));
const fixture = structuredClone(manifest.variants[manifest.systems[0].default_variant]);
fixture.id = "synthetic-software-fixture";
fixture.label = "Synthetic triangle — software test only";
fixture.role = "SYNTHETIC_TEST_ONLY";
fixture.source = { title: fixture.label, author: "MedTwin procedural test generator", relative_path: "test-only (not published)", source_url: null, license_text: "CC0-1.0" };
fixture.license = { id: "CC0-1.0", class: "PUBLIC_DOMAIN", commercial_use: true, share_alike: false, redistribution: "PERMITTED" };
fixture.registration = { status: "SYNTHETIC_TEST_ONLY", representation_level: "SYNTHETIC_TEST_ONLY" };
fixture.frame = "synthetic test coordinates";
fixture.statistics = { triangles: 1, points: 0 };
fixture.group_by = "node";
fixture.structures = [{ id: "synthetic-triangle", source_key: "synthetic_triangle", label: "Synthetic triangle", label_source: "SOURCE_NAME", note: "Not anatomy", review_status: "SYNTHETIC_TEST_ONLY", nodes: ["synthetic_triangle"], triangles: 1 }];
fixture.labelled_structures = 1;
fixture.notes = ["Original software test fixture, not anatomy or medical evidence."];
fixture.tiers = Object.fromEntries(["standard", "preview"].map((tier) => [tier, { url: `${fixturePath}/${tier}.glb`, bytes: bytes.length, sha256: createHash("sha256").update(bytes).digest("hex"), triangles: 1, points: 0, geometry_changed: false, transforms: ["original procedural software test fixture"] }]));
manifest.variants[fixture.id] = fixture;
manifest.systems[0] = { ...manifest.systems[0], label: fixture.label, summary: fixture.notes[0], variants: [fixture.id], default_variant: fixture.id };

async function open(page, respond) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/anatomy/manifest.json", (route) => route.fulfill({ json: manifest }));
  await page.route("**/anatomy/test-only/**/*.glb", respond);
  const login = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(login.ok()).toBeTruthy();
  await page.addInitScript((token) => localStorage.setItem("medtwin_token", token), (await login.json()).access_token);
  await page.goto("/anatomy-studio");
  // Match the studio's existing startup budget (report-export.spec): initial lazy-module/WebGL startup
  // can exceed the default assertion timeout under shared CPU load. Asset assertions still run below.
  await expect(page.locator("canvas")).toBeVisible({ timeout: 60_000 });
  return errors;
}

function valid(route) {
  const ranged = route.request().headers().range;
  return route.fulfill({ status: ranged ? 206 : 200, contentType: "model/gltf-binary", headers: ranged ? { "Content-Range": `bytes 0-19/${bytes.length}` } : {}, body: ranged ? bytes.subarray(0, 20) : bytes });
}

test("preview serves bounded byte ranges and closes invalid requests", async ({ request }) => {
  const asset = "/anatomy/manifest.json";
  const response = await request.get(asset, { headers: { Range: "bytes=0-19" } });
  expect(response.status()).toBe(206);
  expect(response.headers()["content-range"]).toMatch(/^bytes 0-19\/\d+$/);
  expect(await response.body()).toEqual(readFileSync(new URL("../../../public/anatomy/manifest.json", import.meta.url)).subarray(0, 20));
  const invalid = await request.get(asset, { headers: { Range: "bytes=999999999-" } });
  expect(invalid.status()).toBe(416);
  expect((await invalid.body()).length).toBe(0);
});

test("a clean checkout renders original labelled GLB geometry and preserves selection across navigation", async ({ page }) => {
  test.setTimeout(240_000);
  let loads = 0;
  const errors = await open(page, (route) => { if (!route.request().headers().range) loads++; return valid(route); });
  const structure = page.getByRole("button", { name: "Synthetic triangle", exact: true });
  await expect(structure).toBeVisible({ timeout: 60_000 });
  const pageHeading = page.getByRole("heading", { name: "Live Anatomy Studio", level: 1, exact: true });
  await expect(pageHeading).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  const inspector = page.locator("main aside").last();
  const systemHeading = inspector.getByRole("heading", { level: 2 }).first();
  await expect(systemHeading).toBeVisible();
  expect((await pageHeading.boundingBox()).y).toBeLessThan((await systemHeading.boundingBox()).y);
  await structure.click();
  await expect(page.getByTestId("anatomy-assets-unavailable")).toHaveCount(0);
  await page.goto("/models");
  await page.goto("/anatomy-studio");
  await expect(structure).toBeVisible({ timeout: 60_000 });
  expect(loads).toBeGreaterThan(0); // A canvas or successful preflight alone does not count as a rendered model.
  expect(errors).toEqual([]);
});

for (const mode of ["HTML fallback", "404 HTML", "wrong MIME", "invalid GLB", "LFS pointer", "network failure"]) {
  test(`${mode} is refused before rendering and Retry models recovers at the same URL`, async ({ page }) => {
    let repaired = false;
    let fullLoads = 0;
    const errors = await open(page, (route) => {
      if (!route.request().headers().range) fullLoads++;
      if (repaired) return valid(route);
      if (mode === "network failure") return route.abort("failed");
      const html = "<!doctype html><html>SPA fallback</html>";
      return route.fulfill({
        status: mode === "404 HTML" ? 404 : 200,
        contentType: mode.includes("HTML") ? "text/html" : mode === "wrong MIME" ? "application/json" : "model/gltf-binary",
        body: mode === "wrong MIME" ? bytes : mode === "LFS pointer" ? "version https://git-lfs.github.com/spec/v1\noid sha256:missing" : html,
      });
    });
    await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible();
    expect(fullLoads).toBe(0);
    repaired = true;
    await page.getByRole("button", { name: "Retry models", exact: true }).click();
    await expect(page.getByRole("button", { name: "Synthetic triangle", exact: true })).toBeVisible();
    await expect(page.getByTestId("anatomy-assets-unavailable")).toHaveCount(0);
    expect(fullLoads).toBeGreaterThan(0);
    expect(errors).toEqual([]);
  });
}

test("missing preview and standard tiers stay unavailable with no synthetic fallback anatomy", async ({ page }) => {
  const errors = await open(page, (route) => route.fulfill({ status: 404, body: "Not published" }));
  await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible();
  await page.getByRole("radio", { name: "Preview", exact: true }).click();
  await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible();
  await page.getByRole("radio", { name: "Standard", exact: true }).click();
  await expect(page.getByTestId("anatomy-assets-unavailable")).toBeVisible();
  await expect(page.getByRole("button", { name: "Synthetic triangle", exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});
