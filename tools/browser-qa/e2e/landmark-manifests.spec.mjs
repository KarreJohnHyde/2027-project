// Runs only on the isolated Playwright stack. Coordinates and report are synthetic.
import { expect, test } from "@playwright/test";
import { analysisRun } from "./jobs.mjs";

test("landmark UI submits explicit measured pairs and refuses self-approval", async ({ page }) => {
  // The registered account signs this browser in by its HttpOnly cookie; the test's own API calls use a bearer token.
  await page.goto("/account");
  await page.fill("#account-identifier", process.env.MEDTWIN_E2E_USERNAME);
  await page.fill("#account-secret", process.env.MEDTWIN_E2E_PASSWORD);
  await page.getByRole("button", { name: "Open account" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible({ timeout: 30_000 });
  const login = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const cases = await (await page.request.get("/api/v1/cases", { headers })).json();
  const caseId = cases[0].id;
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, {
    headers,
    multipart: {
      file: { name: "synthetic-landmark-note.txt", mimeType: "text/plain", buffer: Buffer.from("SYNTHETIC TEST ONLY\nLiver lesion noted.\n") },
      deidentified: "true",
    },
  });
  expect(upload.status()).toBe(201);
  const uploadId = (await upload.json()).id;
  const job = await page.request.post(`/api/v1/uploads/${uploadId}/analysis-jobs`, { headers });
  // Queued for the worker (202), then awaited: the stored analysis run must be complete before its findings are used.
  expect(job.status()).toBe(202);
  const analysis = await analysisRun(page.request, headers.Authorization.slice("Bearer ".length), job, { label: "landmark report" });
  expect(analysis.status).toBe("COMPLETED");
  const findings = await (await page.request.get(`/api/v1/cases/${caseId}/findings`, { headers })).json();
  // A report finding's label summarises its statements; the lesion is one of the statements.
  const finding = findings.find(item => (item.report_statements ?? []).some(statement => /lesion/i.test(statement.entity ?? "")));
  expect(finding).toBeTruthy();
  const source = [[0, 0, 0], [20, 0, 0], [0, 20, 0], [0, 0, 20], [7, 8, 9], [4, 6, 8]];
  const gate = await page.request.post(`/api/v1/findings/${finding.id}/registration-gate`, {
    headers, data: { finding_id: finding.id, coordinate_frame: "SYNTHETIC_DECLARED_MM", landmarks_source: source,
      landmarks_target: source.map(([x, y, z]) => [x + 5, y + 6, z + 7]), threshold_mm: 3 },
  });
  expect(gate.status()).toBe(200);
  const evaluation = await gate.json();
  expect(evaluation.registration_quality_passed).toBe(true);
  expect(evaluation.passed_gate).toBe(false);
  expect(evaluation.representation_level).toBe("L1");
  await page.evaluate(id => localStorage.setItem("medtwin.selectedCase", String(id)), caseId);
  await page.goto("/anatomy-studio");
  await page.getByText("Case landmark manifests — coordinate review", { exact: true }).click();
  await page.locator("#landmark-finding").selectOption(String(finding.id));
  await page.getByText("Registration evaluation history", { exact: true }).click();
  await expect(page.getByText(new RegExp(`Evaluation #${evaluation.evaluation_id} — EVALUATED`))).toBeVisible();
  const evaluationCard = page.getByText(new RegExp(`Evaluation #${evaluation.evaluation_id} — EVALUATED`)).locator("..");
  await expect(evaluationCard.getByText(/Historical claims remain unvalidated/)).toBeVisible();
  await page.getByText("Propose measured landmark correspondences", { exact: true }).click();
  await expect(page.locator("#landmark-limit")).toHaveValue("");
  await expect(page.locator("#landmark-fit")).toHaveValue("");
  await page.locator("#landmark-frame").fill("SYNTHETIC_LPS_mm_to_Atlas_mm");
  await page.locator("#landmark-region").fill("liver");
  await page.locator("#landmark-limit").fill("3");
  const fit = [
    { source: [0, 0, 0], target: [5, 6, 7] },
    { source: [10, 0, 0], target: [15, 6, 7] },
    { source: [0, 10, 0], target: [5, 16, 7] },
  ];
  const heldOut = [{ source: [0, 0, 10], target: [5, 6, 17] }];
  await page.locator("#landmark-fit").fill(JSON.stringify(fit));
  await page.locator("#landmark-held-out").fill(JSON.stringify(heldOut));
  await page.getByLabel("These measurements belong to this case/finding", { exact: false }).check();
  await page.getByRole("button", { name: "Submit for independent review" }).click();
  await expect(page.getByText(/Manifest #\d+ proposed for coordinate review\./)).toBeVisible();
  const manifests = await (await page.request.get(`/api/v1/findings/${finding.id}/landmark-manifests`, { headers })).json();
  const manifest = manifests.at(-1);
  expect(manifest.status).toBe("PROPOSED");
  expect(manifest.fit_landmarks).toEqual(fit);
  await page.locator("summary").filter({ hasText: `Manifest #${manifest.id}` }).click();
  await expect(page.getByRole("table").filter({ has: page.getByText("Fitting landmarks — declared millimetres (source geometry unverified)", { exact: true }) })).toBeVisible();
  await expect(page.getByText(/The proposer cannot approve or reject their own manifest/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve manifest", exact: true })).toHaveCount(0);
  await expect(page.getByText(/L3 patient-specific reconstruction are unvalidated/)).toBeVisible();
});
