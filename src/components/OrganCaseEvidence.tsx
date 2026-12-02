import { useState } from "react";
import { Button, Card, ErrorBlock, LoadingBlock, StatusBadge } from "./ui";
import { formatDate, humanize, shortHash } from "../lib/format";
import { Link } from "../lib/router";
import { useAsync } from "../lib/useAsync";
import { universalJson } from "../services/universal";
import { useWorkspace } from "../state/workspace";

type Citation = {
  node_id: string; kind: "SOURCE_MENTION" | "MODEL_OUTPUT_TARGET"; label: string;
  source_file_id: number; finding_id: number | null; examination_id: number | null; review_status: string;
  timestamp: string | null; source_sha256: string; source_page: number | null; source_start: number | null;
  source_end: number | null; source_span: string | null; excerpt: string | null; assertion: string | null;
  laterality: string | null; temporality?: string | null; certainty?: string | null;
  model_id: string | null; checkpoint_sha256: string | null;
};
type Matches = { case_id: number; organ_id: string; truncated: boolean; total_matches: number; model_registry_available: boolean; items: Citation[] };

function SourceCitation({ row }: { row: Citation }) {
  const report = row.kind === "SOURCE_MENTION";
  const params = new URLSearchParams({ upload: String(row.source_file_id) });
  if (row.source_page != null) params.set("page", String(row.source_page));
  const record = /^(statement|measurement):(\d+)$/.exec(row.node_id);
  if (report && record) params.set("item", record[1][0] + record[2]);
  return <li className="space-y-1 border-t border-line py-3 text-xs first:border-0">
    <div className="flex flex-wrap items-center gap-2"><strong>{row.label}</strong><StatusBadge status={row.review_status} /></div>
    <p>{report ? "Source mention" : "Native model output"}{[row.assertion, row.temporality, row.certainty, row.laterality].filter(Boolean).map(value => ` · ${humanize(value)}`).join("")}</p>
    {row.excerpt && <blockquote className="border-l-2 border-line-strong pl-2 text-ink-2">{row.excerpt}</blockquote>}
    <p className="text-ink-2">Upload {row.source_file_id}{row.examination_id != null && ` · Exam ${row.examination_id}`}
      {row.source_page != null && ` · Page ${row.source_page}`}{row.source_start != null && row.source_end != null && ` · Characters ${row.source_start}–${row.source_end}`}
      {row.timestamp && ` · ${formatDate(row.timestamp)}`} · <code title={row.source_sha256}>{shortHash(row.source_sha256)}</code>
    </p>
    {row.model_id && <p className="break-words text-ink-2">{row.model_id} · Checkpoint <code title={row.checkpoint_sha256 ?? undefined}>{shortHash(row.checkpoint_sha256)}</code></p>}
    <Link className="inline-block text-accent-text underline" to={`${report ? "/documents/verify" : "/imaging"}?${params}`}>{report ? "Open source report" : "Open source scan"}</Link>
  </li>;
}

export default function OrganCaseEvidence({ organId, caseId, caseLabel }: { organId: string; caseId: number; caseLabel: string }) {
  const [open, setOpen] = useState(false);
  const revision = useWorkspace(state => state.evidenceVersion);
  const matches = useAsync(signal => open ? universalJson<Matches>(
    `/universal/structures/coverage/${encodeURIComponent(organId)}/case-evidence?case_id=${caseId}&limit=40`, { signal }) : null, [open, organId, caseId, revision]);
  const data = matches.data?.case_id === caseId && matches.data.organ_id === organId ? matches.data : null;
  return <Card title="Selected case evidence" eyebrow={caseLabel} actions={<Button size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide citations" : "Find citations"}</Button>}>
    {!open && <p className="text-xs text-ink-2">Find source mentions and recorded model outputs that match this structure in the selected case.</p>}
    {open && matches.loading && <LoadingBlock label="Checking current case evidence" />}
    {open && matches.error && <ErrorBlock message={matches.error} onRetry={matches.reload} />}
    {open && data && <>
      {!data.model_registry_available && <p className="text-xs text-warning-text">The model registry was unavailable while resolving scan outputs.</p>}
      <p className="text-xs text-ink-2">{data.truncated ? `Showing ${data.items.length} citations from a bounded evidence search.`
        : data.items.length ? `${data.items.length} matching citations.` : "No matching citations in the current case evidence."}</p>
      <ul>{data.items.map(row => <SourceCitation key={JSON.stringify([row.node_id, row.kind, row.label, row.source_start])} row={row} />)}</ul>
    </>}
  </Card>;
}
