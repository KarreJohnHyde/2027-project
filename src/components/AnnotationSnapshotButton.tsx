import { useState } from "react";
import { api } from "../services/api";
import { Button } from "./ui";

export default function AnnotationSnapshotButton({ caseId }: { caseId: number }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function exportSnapshot() {
    setBusy(true); setError(null);
    try {
      const { blob } = await api.requestBlob(`/reviews/cases/${caseId}/annotation-snapshot`);
      const url = URL.createObjectURL(blob); const link = document.createElement("a");
      link.href = url; link.download = `case-${caseId}-annotation-snapshot.json`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { setBusy(false); }
  }
  return <div><Button size="sm" disabled={busy} onClick={() => void exportSnapshot()}>{busy ? "Exporting…" : "Export annotation snapshot"}</Button><p className="mt-1 text-2xs text-ink-3">Private review versions and source hashes. Rights, de-identification and split review are required before training.</p>{error && <p role="alert" className="text-xs text-critical-text">{error}</p>}</div>;
}
