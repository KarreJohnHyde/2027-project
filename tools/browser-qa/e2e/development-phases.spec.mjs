import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { analysisRun } from "./jobs.mjs";

async function session(page) {
  const login = await page.request.post("/api/v1/auth/login", {data:{username:process.env.MEDTWIN_E2E_USERNAME,password:process.env.MEDTWIN_E2E_PASSWORD}});
  expect(login.ok()).toBeTruthy(); const token=(await login.json()).access_token, headers={Authorization:`Bearer ${token}`};
  const response=await page.request.post("/api/v1/cases",{headers,data:{pseudonymous_id:`SYNTHETIC-PHASES-${randomUUID().slice(0,8)}`}});
  expect(response.ok()).toBeTruthy(); const record=await response.json();
  await page.addInitScript(({token,id})=>{localStorage.setItem("medtwin_token",token);localStorage.setItem("medtwin.selectedCase",String(id));},{token,id:record.id});
  return {token,headers,caseId:record.id};
}

test("classification objective retains uncertainty and survives reopening", async ({ page }, testInfo) => {
  await session(page);
  await page.goto("/validation");
  const rows = Array.from({ length: 20 }, (_, index) => `${index % 2},${index % 2 ? 0.9 : 0.1}`);
  await page.getByLabel("Predictions (CSV)", { exact: true }).setInputFiles({
    name: "synthetic-perfect-small-sample.csv", mimeType: "text/csv",
    buffer: Buffer.from(`y_true,y_score\n${rows.join("\n")}\n`),
  });
  const evaluated = page.waitForResponse(response => response.url().endsWith("/evaluation/classification") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Compute metrics", exact: true }).click();
  const response = await evaluated;
  expect(response.ok()).toBeTruthy();
  const result = await response.json();
  expect(result.classification_target.status).toBe("UNCERTAINTY_CROSSES_TARGET");
  expect(result.evaluation_context.reporting_status).toBe("EXPLORATORY");
  const objective = page.getByRole("region", { name: "Classification performance objective" });
  await expect(objective).toContainText("Accuracy and precision above 98%");
  await expect(objective).toContainText("Uncertainty crosses target");
  await expect(objective).toContainText("10 / 10");
  await page.screenshot({ path: testInfo.outputPath("classification-objective.png"), fullPage: true });
  await page.reload();
  await page.getByRole("radio", { name: "Runs", exact: true }).click();
  await page.getByRole("row").filter({ hasText: `#${result.run_id}` }).getByRole("button", { name: "Open", exact: true }).click();
  await expect(objective).toContainText("Uncertainty crosses target");
});

test("structured field evaluation saves, downloads and reopens with explicit synthetic status",async({page})=>{
  await session(page); await page.goto("/validation");
  await page.getByLabel("Gold field annotations",{exact:true}).setInputFiles(fileURLToPath(new URL("../../../docs/fixtures/document-fields-gold-v1.json",import.meta.url)));
  await page.getByLabel("Predicted document fields",{exact:true}).setInputFiles(fileURLToPath(new URL("../../../docs/fixtures/document-fields-prediction-v1.json",import.meta.url)));
  await page.getByRole("checkbox",{name:/artifacts contain authorized, de-identified/}).check();
  await page.getByRole("checkbox",{name:/Reference annotations were prepared independently/}).check();
  await page.getByRole("button",{name:"Evaluate document fields",exact:true}).click();
  const region=page.getByRole("region",{name:"Document field results"});
  await expect(region).toContainText("SYNTHETIC_SOFTWARE_TEST");
  const wait=page.waitForEvent("download");await region.getByRole("button",{name:"Download field evaluation"}).click();
  const result=JSON.parse(readFileSync(await(await wait).path(),"utf8"));expect(result.joint_recall).toBe(1);expect(result.clinical_activation).toBe(false);
  await page.reload();await page.getByRole("radio",{name:"Runs",exact:true}).click();
  await page.getByRole("row").filter({hasText:`#${result.run_id}`}).getByRole("button",{name:"Open",exact:true}).click();
  await expect(page.getByRole("region",{name:"Document field results"})).toContainText("SYNTHETIC_SOFTWARE_TEST");
});

test("source inspector opens a persisted measurement and processing diagnostics show completed stage timings",async({page})=>{
  const {token,headers,caseId}=await session(page);
  const upload=await page.request.post(`/api/v1/cases/${caseId}/uploads`,{headers,multipart:{deidentified:"true",file:{name:"synthetic-source.txt",mimeType:"text/plain",buffer:Buffer.from("SYNTHETIC SOFTWARE FIXTURE\nSerum creatinine 1.1 mg/dL (0.7 - 1.3).\nNo pleural effusion.")}}});
  expect(upload.ok()).toBeTruthy();const source=await upload.json();
  const run=await page.request.post(`/api/v1/uploads/${source.id}/analysis-jobs`,{headers});
  await analysisRun(page.request,token,run,{label:"synthetic source inspector"});
  const measurements=await(await page.request.get(`/api/v1/cases/${caseId}/measurements`,{headers})).json();expect(measurements.length).toBeGreaterThan(0);
  await page.goto(`/documents/verify?upload=${source.id}&item=m${measurements[0].id}`);
  await expect(page.getByText("Stored source SHA-256:",{exact:false})).toContainText(source.file_hash);
  await expect(page.getByRole("heading",{name:"Evidence inspector",exact:true})).toBeVisible();
  await page.goto("/processing");
  await expect(page.locator("main")).toContainText("SUCCEEDED");
  await page.getByText("Inclusive stage timings",{exact:true}).first().click();
  await expect(page.locator("main")).toContainText('"analysis"');
});

test("hardware acquisition is absent while digital recordings remain available",async({page})=>{
  const {headers,caseId}=await session(page);
  const response=await page.request.post(`/api/v1/cases/${caseId}/device-signals`,{headers,data:{source_kind:"SYNTHETIC_SOFTWARE_TEST"}});
  expect(response.status()).toBe(404);
  await page.goto("/multimodal");
  await expect(page.getByLabel("Device session ID",{exact:true})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Monitor device session",exact:true})).toHaveCount(0);
  await expect(page.getByText("No ECG record supplied.",{exact:false})).toBeVisible();
  await expect(page.getByRole("link",{name:"Add ECG evidence",exact:true})).toBeVisible();
});

test("deployment smoke exercises actual proxy HTTP upload and recorded WebSocket acknowledgements",async({baseURL})=>{
  const result=await promisify(execFile)(process.execPath,[fileURLToPath(new URL("../deployment-smoke.mjs",import.meta.url)),baseURL],{timeout:60000,maxBuffer:128*1024});
  expect(JSON.parse(result.stdout).status).toBe("SYNTHETIC_PROXY_HTTP_AND_WEBSOCKET_PASSED");
});

test("retired bridge refuses without credentials, samples or hardware access",async({baseURL})=>{
  let failure;
  try {
    await promisify(execFile)(process.env.MEDTWIN_E2E_PYTHON || "python",[fileURLToPath(new URL("../../../scripts/device_signal_bridge.py",import.meta.url)),"--base-url",baseURL,"--case-id","1","--serial-port","MUST_NOT_OPEN"],{timeout:10000,maxBuffer:65536,windowsHide:true});
  } catch(error) { failure=error; }
  expect(failure?.code).toBe(2);
  expect(failure.stdout).toBe("");
  const result=JSON.parse(failure.stderr.trim());
  expect(result.reason_code).toBe("HARDWARE_ACQUISITION_UNSUPPORTED");
  expect(result.hardware_opened).toBe(false);
  expect(result.raw_signal_logged).toBe(false);
});
