// Actual API + encrypted disposable DB + browser, no background worker.
import { expect, test } from "@playwright/test";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

async function busyControl(action, identifier = 0) {
  const code = `import os,sys,json,re
from pathlib import Path
from sqlalchemy.engine import make_url
state=Path(os.environ['MEDTWIN_E2E_STATE']).resolve()
url=make_url(os.environ['MEDTWIN_INLINE_QA_DB'])
assert url.get_backend_name()=='sqlite'
target=Path(url.database).resolve()
assert target.parent==state and target.name=='e2e.db' and target.is_file()
key=os.environ['MEDTWIN_INLINE_QA_DB_KEY']; assert re.fullmatch('[0-9a-fA-F]{64}',key)
os.environ.update(DATABASE_URL=os.environ['MEDTWIN_INLINE_QA_DB'],MEDTWIN_DB_ENCRYPTION='sqlcipher',MEDTWIN_DB_KEY=key,DEV_SEED_ENABLED='false')
sys.path.insert(0,str(Path.cwd()/'backend'))
from app.database import SessionLocal
from app.models.entities import QueuedJob
from datetime import datetime,timedelta,timezone
with SessionLocal() as db:
 if sys.argv[1]=='hold':
  row=QueuedJob(kind='SYNTHETIC_BUSY_NO_HANDLER',resource='CPU',status='RUNNING',attempts=1,lease_owner='inline-qa-fixture',lease_expires_at=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(minutes=5),payload={})
  db.add(row);db.commit();print(json.dumps({'id':row.id}))
 else:
  row=db.get(QueuedJob,int(sys.argv[2]))
  assert row.kind=='SYNTHETIC_BUSY_NO_HANDLER' and row.lease_owner=='inline-qa-fixture'
  row.status='SUCCEEDED';row.lease_owner=None;row.lease_expires_at=None;row.finished_at=datetime.now(timezone.utc).replace(tzinfo=None);db.commit()
  print(json.dumps({'released':True}))
`;
  const { stdout } = await promisify(execFile)(process.env.MEDTWIN_E2E_PYTHON, ["-c", code, action, String(identifier)], {
    cwd: new URL("../../..", import.meta.url), env: { ...process.env, CUDA_VISIBLE_DEVICES: "-1" }, timeout: 30_000,
  });
  return JSON.parse(stdout.trim());
}

test("inline capacity deferral resumes the same persisted job after capacity returns", async ({ page }) => {
  const login = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  expect(login.status()).toBe(200);
  const token = (await login.json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };
  const caseResponse = await page.request.post("/api/v1/cases", { headers, data: { pseudonymous_id: "SYNTHETIC-INLINE-ADMISSION" } });
  expect(caseResponse.status()).toBe(201);
  const caseId = (await caseResponse.json()).id;
  await page.addInitScript(({ token, caseId }) => {
    localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(caseId));
  }, { token, caseId });
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers, multipart: {
    file: { name: "synthetic.txt", mimeType: "text/plain", buffer: Buffer.from("SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL\n") }, deidentified: "true",
  } });
  expect(upload.status()).toBe(201);
  const uploaded = await upload.json();
  expect(uploaded.file_hash).toMatch(/^[a-f0-9]{64}$/);
  const busy = await busyControl("hold");
  const deferred = await page.request.post(`/api/v1/uploads/${uploaded.id}/analysis-jobs`, { headers });
  expect(deferred.status()).toBe(409);
  const job = (await deferred.json()).queued_job;
  expect(job.attempts).toBe(0);
  await page.goto("/processing");
  const row = page.getByRole("row").filter({ hasText: new RegExp(`#${job.id}\\b`) });
  await expect(row.getByRole("button", { name: "Resume job", exact: true })).toBeVisible();
  const stillDeferred = page.waitForResponse(response => response.url().endsWith(`/jobs/${job.id}/resume`));
  await row.getByRole("button", { name: "Resume job", exact: true }).click();
  expect((await stillDeferred).status()).toBe(409);
  expect((await (await page.request.get(`/api/v1/jobs/${job.id}`, { headers })).json()).attempts).toBe(0);
  await busyControl("release", busy.id);
  const resumed = page.waitForResponse(response => response.url().endsWith(`/jobs/${job.id}/resume`));
  await row.getByRole("button", { name: "Resume job", exact: true }).click();
  const complete = await resumed;
  expect(complete.status()).toBe(200);
  expect((await complete.json()).status).toBe("SUCCEEDED");
  await expect(row).toContainText(/succeeded/i);
  await page.reload();
  await expect(row).toContainText(/succeeded/i);
  const final = await (await page.request.get(`/api/v1/jobs/${job.id}`, { headers })).json();
  expect(final.attempts).toBe(1);
  const findings = await (await page.request.get(`/api/v1/cases/${caseId}/findings`, { headers })).json();
  expect(findings.length).toBeGreaterThan(0);
  const uploads = await (await page.request.get(`/api/v1/cases/${caseId}/uploads`, { headers })).json();
  expect(uploads.find(item => item.id === uploaded.id).file_hash).toBe(uploaded.file_hash);
});
