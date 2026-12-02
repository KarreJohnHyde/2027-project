import { useState } from "react";
import { api, type DocumentFieldResult } from "../services/api";
import { Button, Card, ErrorBlock, FileInput, KeyValue } from "./ui";

export default function DocumentFieldBenchmarkPanel({ savedResult }: { savedResult?: DocumentFieldResult }) {
  const [gold, setGold] = useState<File | null>(null), [predicted, setPredicted] = useState<File | null>(null);
  const [deidentified, setDeidentified] = useState(false), [independent, setIndependent] = useState(false);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<DocumentFieldResult | null>(savedResult ?? null);
  async function evaluate() {
    if (!gold || !predicted) return;
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.evaluateDocumentFields(gold, predicted, deidentified, independent)); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { setBusy(false); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = "document-field-evaluation.json"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <Card title="Document field evaluation" eyebrow="Independent reference comparison · research only">
    <p className="mb-3 text-xs text-ink-2">Compare frozen field keys, exact numeric values, units, assertion, temporality and source boxes. Source hashes and subject/site splits must match. Synthetic controls measure evaluator arithmetic only.</p>
    <div className="space-y-3">
      <label className="block text-xs">Gold field annotations<FileInput className="mt-1" accept="application/json,.json" aria-label="Gold field annotations" onChange={(event) => setGold(event.target.files?.[0] ?? null)} /></label>
      <label className="block text-xs">Predicted document fields<FileInput className="mt-1" accept="application/json,.json" aria-label="Predicted document fields" onChange={(event) => setPredicted(event.target.files?.[0] ?? null)} /></label>
      <label className="flex gap-2 text-xs"><input type="checkbox" checked={deidentified} onChange={(event) => setDeidentified(event.target.checked)} />These artifacts contain authorized, de-identified research data or synthetic controls.</label>
      <label className="flex gap-2 text-xs"><input type="checkbox" checked={independent} onChange={(event) => setIndependent(event.target.checked)} />Reference annotations were prepared independently of predictions, or are explicitly synthetic evaluator controls.</label>
      <Button size="sm" disabled={!gold || !predicted || !deidentified || !independent || busy} onClick={() => void evaluate()}>{busy ? "Evaluating fields…" : "Evaluate document fields"}</Button>
      {error && <ErrorBlock message={error} />}
      {result && <div role="region" aria-label="Document field results" className="space-y-3">
        <p className="text-sm">Saved run {result.run_id} · {result.n} held-out source documents · {result.status}</p>
        <KeyValue items={[{ label: "Reference fields", value: result.reference_fields }, { label: "Predicted fields", value: result.predicted_fields }, { label: "Joint precision", value: result.joint_precision ?? "Undefined: no predictions" }, { label: "Joint recall", value: result.joint_recall ?? "Undefined: no reference fields" }, { label: "Screenshot false positives", value: result.software_capture_false_positives }]} />
        <Button size="sm" onClick={download}>Download field evaluation</Button>
        <details><summary className="text-xs">Metrics, manifest binding and limitations</summary><pre className="max-h-80 overflow-auto text-2xs">{JSON.stringify(result, null, 2)}</pre></details>
      </div>}
    </div>
  </Card>;
}
