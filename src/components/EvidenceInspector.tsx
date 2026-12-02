import { Card, ErrorBlock, KeyValue, LoadingBlock } from "./ui";
import { api } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { humanize } from "../lib/format";
import { useEffect } from "react";
import { Link } from "../lib/router";

export default function EvidenceInspector({ caseId, uploadId, kind, itemId, onLocate }: { caseId: number; uploadId: number; kind: "measurement" | "statement"; itemId: number; onLocate: (page: number) => void }) {
  const state = useAsync(() => api.inspectEvidence(caseId, kind, itemId), [caseId, kind, itemId]);
  const mismatch = Boolean(state.data && state.data.source.upload_id !== uploadId);
  useEffect(() => { const page = state.data?.source.page; if (page && !mismatch) onLocate(page); }, [state.data, onLocate, mismatch]);
  if (mismatch) return <Card title="Evidence inspector"><ErrorBlock message="This evidence belongs to a different source upload." />{state.data!.source.upload_id ? <Link className="text-xs text-accent-text underline" to={`/documents/verify?upload=${state.data!.source.upload_id}&item=${kind === "measurement" ? "m" : "s"}${itemId}`}>Open the correct source</Link> : <p className="text-xs">The original upload is unavailable.</p>}</Card>;
  return <Card title="Evidence inspector" eyebrow="Original extraction and reviewed view">
    {state.error ? <ErrorBlock message={state.error} onRetry={state.reload} /> : !state.data ? <LoadingBlock /> : <div className="space-y-3">
      <KeyValue items={[
        { label: "Source", value: state.data.source.filename ?? "Source unavailable" },
        { label: "Page", value: state.data.source.page ?? "Not recorded" },
        { label: "Source state", value: state.data.source.active ? "Active" : "Inactive or missing" },
        { label: "Extraction method", value: humanize(state.data.extraction_method) },
        { label: "Review", value: humanize(state.data.review_status) },
      ]} />
      <blockquote className="whitespace-pre-wrap rounded border border-line p-3 text-sm">{String(state.data.original.source_span ?? "No source excerpt recorded")}</blockquote>
      <p className="break-all text-2xs text-ink-3">Stored source SHA-256: {state.data.source.sha256 ?? "Not recorded"}</p>
      <details><summary className="cursor-pointer text-xs">Original values, approved view and correction history</summary><pre className="max-h-72 overflow-auto whitespace-pre-wrap text-2xs">{JSON.stringify({ original: state.data.original, reviewed: state.data.reviewed_view, corrections: state.data.corrections, source_coordinates: state.data.source }, null, 2)}</pre></details>
      <p className="text-xs text-ink-3">Review corrections preserve the original extraction. Source binding does not establish clinical accuracy.</p>
    </div>}
  </Card>;
}
