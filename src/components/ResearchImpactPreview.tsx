import { useState } from "react";
import { api } from "../services/api";
import { errorMessage, humanize } from "../lib/format";
import type { ImpactPreview } from "../types/researchLab";
import { Button, ErrorBlock, StatusBadge } from "./ui";

export default function ResearchImpactPreview({ caseId, sourceId, reviewId }: { caseId: number; sourceId?: number; reviewId?: number }) {
  const [result, setResult] = useState<ImpactPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function inspect() {
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.previewResearchImpact(caseId, sourceId ? { source_id: sourceId } : { review_id: reviewId })); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  return <div className="space-y-2">
    <Button size="sm" loading={busy} onClick={() => void inspect()}>Preview change impact</Button>
    {error && <ErrorBlock message={error} />}
    {result && <div className="rounded-lg border border-line p-3 text-xs leading-5" role="status">
      <p className="font-medium">{result.affected_evidence.length} linked evidence items and {result.affected_products.length} registered products may be affected.</p>
      <p className="mt-1 text-ink-2">Refresh {result.recompute_views.join(", ").toLowerCase()} after the change.</p>
      {result.affected_products.length > 0 && <ul className="mt-2 space-y-1">{result.affected_products.map(p => <li key={p.id}><StatusBadge status="NEEDS_REFRESH" /> {p.title} · {humanize(p.kind)}</li>)}</ul>}
      <p className="mt-2 text-ink-3">{result.precision} {result.export_notice}</p>
    </div>}
  </div>;
}
