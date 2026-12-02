import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { formatDate, humanize, errorMessage } from "../lib/format";
import { useWorkspace } from "../state/workspace";
import { Button, Card, ErrorBlock, LoadingBlock, StatusBadge, Table } from "./ui";

export default function ProcessingDiagnostics({ caseId }: { caseId: number }) {
  const state = useAsync(() => api.getCaseQueuedJobs(caseId), [caseId]);
  const [busy, setBusy] = useState<number | null>(null), [error, setError] = useState<string | null>(null);
  const user = useWorkspace((store) => store.user);
  const loadEvidence = useWorkspace((store) => store.loadEvidence);
  const active = state.data?.some((job) => job.status === "QUEUED" || job.status === "RUNNING");
  useEffect(() => { if (!active || state.error) return; const timer = setTimeout(state.reload, 3000); return () => clearTimeout(timer); }, [active, state.data, state.error, state.reload]);
  async function act(id: number, action: "cancel" | "retry" | "resume") {
    setBusy(id); setError(null);
    try {
      if (action === "cancel") await api.cancelQueuedJob(id);
      else if (action === "resume") { await api.resumeQueuedJob(id); await loadEvidence(); }
      else await api.retryQueuedJob(id);
      state.reload();
    }
    catch (failure) { setError(errorMessage(failure)); } finally { setBusy(null); }
  }
  return <Card title="Processing diagnostics" eyebrow="Persisted case jobs" actions={<Button size="sm" onClick={state.reload}>Refresh jobs</Button>}>
    {(state.error || error) && <ErrorBlock message={error ?? state.error!} onRetry={state.reload} />}
    {!state.data && state.loading ? <LoadingBlock /> : !state.data?.length ? <p className="text-sm text-ink-2">No processing jobs recorded for this case.</p> : <Table headers={["Job", "Stage", "Attempt", "Timing and correlation", "Actions"]}>
      {state.data.map((job) => <tr key={job.id}>
        <td><p className="text-xs">#{job.id} · {humanize(job.kind)}</p><StatusBadge status={job.status} /></td>
        <td className="text-xs">{job.progress ?? 0}% · {job.cancel_requested ? "Cancellation requested" : job.status === "QUEUED" ? job.execution_mode === "inline" ? "Waiting for capacity — resume when available" : "Waiting for worker capacity" : humanize(job.status)}</td>
        <td className="text-xs">{job.attempts}/{job.max_attempts}</td>
        <td className="text-xs"><p>{formatDate(job.created_at)}</p>{job.diagnostics?.request_id && <p className="break-all">Request {job.diagnostics.request_id}</p>}<details><summary>Inclusive stage timings</summary><pre className="max-h-48 overflow-auto text-2xs">{JSON.stringify(job.diagnostics?.attempts ?? [], null, 2)}</pre></details></td>
        <td>{user && <div className="flex gap-1">{job.status === "QUEUED" && job.execution_mode === "inline" && <Button size="sm" disabled={busy !== null || job.cancel_requested} onClick={() => void act(job.id, "resume")}>Resume job</Button>}{["QUEUED", "RUNNING"].includes(job.status) && <Button size="sm" disabled={busy !== null || job.cancel_requested} onClick={() => void act(job.id, "cancel")}>Cancel</Button>}{["FAILED", "CANCELLED"].includes(job.status) && <Button size="sm" disabled={busy !== null} onClick={() => void act(job.id, "retry")}>Retry job</Button>}</div>}</td>
      </tr>)}
    </Table>}
  </Card>;
}
