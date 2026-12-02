// Durable background jobs on the browser stack. With MEDTWIN_JOB_EXECUTION=worker the API answers 202 with the
// queued job and the worker process computes it. These helpers wait for the terminal state within an explicit
// budget, fail the test when the budget is exceeded or the job did not succeed, and read the stored result back
// through the API. A queued or running job is never counted as success.
import { expect } from "@playwright/test";

const TERMINAL = new Set(["SUCCEEDED", "FAILED", "CANCELLED"]);

// Upper bounds for one job, from creation to completion, on the reference workstation under the contention run
// (12 busy-loop processes on 16 cores during a CPU training run). Generous for these light jobs; the native head CT
// series has its own workload budget in workflow.spec.mjs.
export const JOB_BUDGET_MS = { report: 90_000, image: 90_000 };

export function authHeaders(token) {
  return { Authorization: `Bearer ${token}` };
}

// The API stores naive UTC timestamps.
const utc = (value) => Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);

export function serverSeconds(job) {
  return job.created_at && job.finished_at ? (utc(job.finished_at) - utc(job.created_at)) / 1000 : null;
}

export async function waitForJob(request, token, job, { budgetMs, label = job.kind, intervalMs = 500 }) {
  const started = Date.now();
  let current = job;
  while (!TERMINAL.has(current.status)) {
    expect(Date.now() - started, `${label}: job ${current.id} still ${current.status} after ${budgetMs} ms `
      + `(progress ${current.progress ?? 0}%, ${current.message ?? "no message"})`).toBeLessThan(budgetMs);
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    const response = await request.get(`/api/v1/jobs/${current.id}`, { headers: authHeaders(token) });
    expect(response.ok(), `${label}: GET /jobs/${current.id}: HTTP ${response.status()}`).toBeTruthy();
    current = await response.json();
  }
  expect(current.status, `${label}: job ${current.id} ended ${current.status}: ${current.last_error ?? current.message ?? ""}`).toBe("SUCCEEDED");
  return { job: current, waitedMs: Date.now() - started, serverSeconds: serverSeconds(current) };
}

async function stored(request, token, path) {
  const response = await request.get(`/api/v1${path}`, { headers: authHeaders(token) });
  expect(response.ok(), `GET ${path}: HTTP ${response.status()}`).toBeTruthy();
  return response.json();
}

// A research-inference response: queued jobs are awaited, then the stored run is read back.
export async function researchRun(request, token, response, { budgetMs = JOB_BUDGET_MS.image, label }) {
  expect(response.ok(), `${label}: HTTP ${response.status()}`).toBeTruthy();
  const body = await response.json();
  if (!body.queued_job) return body;
  expect(response.status(), `${label}: a queued job is answered with 202`).toBe(202);
  const { job } = await waitForJob(request, token, body.queued_job, { budgetMs, label });
  return stored(request, token, `/research-inference/${job.result_ref.inference_run_id}`);
}

// An analysis-jobs response (report extraction): queued jobs are awaited, then the stored analysis run is read back.
export async function analysisRun(request, token, response, { budgetMs = JOB_BUDGET_MS.report, label }) {
  expect(response.ok(), `${label}: HTTP ${response.status()}`).toBeTruthy();
  const body = await response.json();
  if (!body.queued_job) return body;
  expect(response.status(), `${label}: a queued job is answered with 202`).toBe(202);
  const { job } = await waitForJob(request, token, body.queued_job, { budgetMs, label });
  return stored(request, token, `/analysis-jobs/${job.result_ref.inference_run_id}`);
}

// POST /cases/{id}/workflow/process-reports: every report's job is awaited; results carry the final job state.
export async function settleReports(request, token, processed, { budgetMs = JOB_BUDGET_MS.report } = {}) {
  const results = [];
  for (const result of processed.results) {
    if (result.job && !TERMINAL.has(result.job.status)) {
      const { job } = await waitForJob(request, token, result.job, { budgetMs, label: `report upload ${result.upload_id}` });
      results.push({ ...result, status: job.status, job });
    } else {
      results.push(result);
    }
  }
  return { ...processed, results };
}
