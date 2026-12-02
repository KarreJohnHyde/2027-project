import { useState } from "react";
import { api, type LongitudinalPreflight } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { errorMessage, humanize } from "../lib/format";
import { Button, Card, ErrorBlock, StatusBadge } from "./ui";

export default function LongitudinalIntakePanel() {
  const readiness = useAsync(() => api.getLongitudinalReadiness(), []);
  const [result, setResult] = useState<LongitudinalPreflight | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  async function check(file?: File) {
    setBusy(true); setError(null); setResult(null);
    try {
      if (file && file.size > 2 * 1024 * 1024) throw new Error("Metadata file must be smaller than 2 MiB.");
      const payload: unknown = file ? JSON.parse(await file.text()) : await api.getLongitudinalTemplate();
      setResult(await api.preflightLongitudinal(payload));
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  return <Card title="Longitudinal data intake" className="mb-4">
    {readiness.error && <ErrorBlock message={readiness.error} onRetry={readiness.reload} />}
    {readiness.data && <><StatusBadge status={readiness.data.status} /><p className="mt-2 text-xs text-ink-2">{readiness.data.notice}</p>
      <ul className="my-3 list-inside list-disc text-xs text-ink-2">{readiness.data.requirements.map(r => <li key={r}>{r}</li>)}</ul></>}
    <div className="flex flex-wrap items-center gap-3"><Button size="sm" loading={busy} onClick={() => void check()}>Test synthetic longitudinal intake</Button>
      <label className="text-xs">Validate cohort metadata<input aria-label="Longitudinal cohort metadata file" className="mt-1 block" type="file" accept="application/json,.json" disabled={busy} onChange={e => { const f = e.target.files?.[0]; if (f) void check(f); e.target.value = ""; }} /></label></div>
    <p className="mt-2 text-xs text-ink-3">Use pseudonymous metadata. No scans are opened or stored by this check. Synthetic checks and declarations cannot activate training, forecasts or patient-specific 3D mapping.</p>
    {result && <div role="region" aria-label="Longitudinal intake result" className="mt-3 text-xs"><p className="font-medium">{result.metadata_checks_passed ? "Metadata checks passed" : "Metadata needs correction"}: {result.patients} patients, {result.examinations} examinations.</p><p className="mt-1">{humanize(result.status)}</p><ul className="mt-2 space-y-1">{result.issues.map((issue, i) => <li key={i}>{issue.patient_id ? `${issue.patient_id}: ` : ""}{humanize(issue.code)}</li>)}</ul><p className="mt-2 text-ink-3">{result.notice}</p></div>}
    {error && <ErrorBlock message={error} />}
  </Card>;
}
