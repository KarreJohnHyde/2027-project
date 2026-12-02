import { useState } from "react";
import { api, type TemporalBenchmarkResult } from "../services/api";
import { Button, Card, FileInput } from "./ui";

export default function TemporalBenchmarkPanel({ savedResult }: { savedResult?: TemporalBenchmarkResult }) {
  const [file, setFile] = useState<File | null>(null);
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TemporalBenchmarkResult | null>(savedResult ?? null);
  const [error, setError] = useState<string | null>(null);
  async function evaluate() {
    if (!file) return;
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.evaluateTemporalBenchmark(file, attested)); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { setBusy(false); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = "temporal-baselines.json"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <Card title="Chronological baseline evaluation" eyebrow="Recorded outcomes · research only">
    <p className="mb-3 text-xs text-ink-2">Compare persistence and linear baselines against recorded future measurements using a frozen protocol. Results show equal-patient MAE and RMSE, source hashes and excluded origins. This evaluation does not enable live patient forecasts.</p>
    <FileInput aria-label="Temporal benchmark protocol" accept=".json,application/json" disabled={busy} onChange={(event) => { setFile(event.target.files?.[0] ?? null); setAttested(false); setError(null); setResult(null); }} />
    <label className="my-3 flex items-start gap-2 text-xs"><input type="checkbox" checked={attested} disabled={busy} onChange={(event) => setAttested(event.target.checked)} />I confirm the protocol contains authorized, de-identified observations or labelled synthetic fixtures.</label>
    <Button disabled={!file || !attested || busy} onClick={() => void evaluate()}>{busy ? "Evaluating…" : "Evaluate temporal baselines"}</Button>
    {error && <p role="alert" className="mt-2 text-xs text-critical-text">{error}</p>}
    {result && <div className="mt-3 space-y-2" role="status"><p className="text-xs">Saved run {result.run_id} · {result.n} observed outcome comparisons · {result.status === "SYNTHETIC_SOFTWARE_TEST" ? "Synthetic software control" : "Exploratory supplied research observations"}</p>
      <div className="grid gap-2 sm:grid-cols-2">{Object.entries(result.metrics).map(([name, metric]) => <p key={name} className="text-xs">{name}: MAE {metric.mae ?? "unavailable"} {result.unit}, RMSE {metric.rmse ?? "unavailable"} {result.unit} · {metric.patients} patients</p>)}</div>
      <Button size="sm" onClick={download}>Download temporal evaluation</Button>
      <details><summary className="text-xs">Chronology, source audit and exclusions</summary><pre className="max-h-96 overflow-auto whitespace-pre-wrap text-2xs">{JSON.stringify(result, null, 2)}</pre></details>
    </div>}
  </Card>;
}
