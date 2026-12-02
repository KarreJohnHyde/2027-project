import { useState } from "react";
import { api } from "../services/api";
import { Button, Card, FileInput } from "./ui";

export default function PairedBenchmarkPanel() {
  const [file, setFile] = useState<File | null>(null);
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function evaluate() {
    if (!file) return;
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.evaluatePairedBenchmark(file, attested)); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { setBusy(false); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = "paired-benchmark.json"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <Card title="Paired multimodal benchmark" eyebrow="Frozen predictions · research only">
    <p className="mb-3 text-xs text-ink-2">Upload a medtwin.paired-benchmark.v1 JSON protocol with pseudonymous patient groups, source hashes, dated evidence and frozen model predictions. Comparisons use the same held-out cases and preserve missing inputs and disagreements. Results remain exploratory.</p>
    <FileInput aria-label="Paired benchmark protocol" accept=".json,application/json" onChange={(event) => { setFile(event.target.files?.[0] ?? null); setResult(null); }} />
    <label className="my-3 flex items-start gap-2 text-xs"><input type="checkbox" checked={attested} onChange={(event) => setAttested(event.target.checked)} />I confirm this protocol contains only de-identified, authorized research artifacts or labelled synthetic fixtures.</label>
    <Button disabled={!file || !attested || busy} onClick={() => void evaluate()}>{busy ? "Evaluating…" : "Evaluate paired protocol"}</Button>
    {error && <p role="alert" className="mt-2 text-xs text-critical-text">{error}</p>}
    {result && <div className="mt-3 space-y-2"><p className="text-xs">Saved run {String(result.run_id)} · {String(result.n)} supplied samples · clinical activation disabled</p><Button size="sm" onClick={download}>Download paired evaluation</Button><details><summary className="text-xs">Source audit, per-modality metrics and common-cohort comparisons</summary><pre className="max-h-96 overflow-auto whitespace-pre-wrap text-2xs">{JSON.stringify(result, null, 2)}</pre></details></div>}
  </Card>;
}
