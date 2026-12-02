import { useId, useState, type FormEvent } from "react";
import { RefreshCw } from "lucide-react";
import { api, type BiomedBertExtractResponse } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { errorMessage, humanize } from "../lib/format";
import { canRunBiomedBertProbe, formatBiomedBertHeldOut } from "../lib/governanceAndBiomedbert";
import { useWorkspace } from "../state/workspace";
import {
  Badge,
  Button,
  Card,
  ErrorBlock,
  Field,
  KeyValue,
  LoadingBlock,
  SelectInput,
  StatusBadge,
  Table,
  TextArea,
  Unavailable,
} from "./ui";

export default function BiomedBertExperimentalPanel() {
  const formPrefix = useId();
  const statusQuery = useAsync(() => api.getBiomedBertStatus(), []);
  const user = useWorkspace((state) => state.user);
  const data = statusQuery.data;

  const servedTasks = data?.tasks.filter((task) => task.served) ?? [];
  const [selectedTask, setSelectedTask] = useState("");
  const activeTask = servedTasks.some((task) => task.task_id === selectedTask)
    ? selectedTask
    : (servedTasks[0]?.task_id ?? "");

  const [text, setText] = useState("");
  const [deidentified, setDeidentified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [extractError, setExtractError] = useState<string | null>(null);
  const [result, setResult] = useState<BiomedBertExtractResponse | null>(null);

  const canRun = canRunBiomedBertProbe(Boolean(data?.serving_enabled), user);

  async function runExtract(event: FormEvent) {
    event.preventDefault();
    if (!activeTask || !canRun || !deidentified) return;
    setBusy(true);
    setExtractError(null);
    setResult(null);
    try {
      const response = await api.extractBiomedBertSpans(activeTask, text);
      setResult(response);
    } catch (error) {
      setExtractError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Experimental BiomedBERT Phase 1 candidates"
      eyebrow="Literature-only frozen-encoder probes · META-08"
      actions={
        <>
          {data && <StatusBadge status={data.lifecycle} wrap />}
          {data && (
            <StatusBadge
              status={data.serving_enabled ? "AVAILABLE" : "DISABLED"}
              label={data.serving_enabled ? "Opt-in serving on" : "Serving off by default"}
            />
          )}
          <Button size="sm" icon={RefreshCw} loading={statusQuery.loading} onClick={statusQuery.reload}>
            Refresh status
          </Button>
        </>
      }
    >
      {statusQuery.loading && !data ? (
        <LoadingBlock label="Checking experimental BiomedBERT status" />
      ) : statusQuery.error ? (
        <ErrorBlock message={statusQuery.error} onRetry={statusQuery.reload} />
      ) : !data ? null : (
        <div className="space-y-4">
          <KeyValue
            columns={3}
            items={[
              { label: "Switch", value: <code>{data.switch}</code> },
              { label: "Output kind", value: "Spans without scores (no probabilities)" },
              {
                label: "Report pipeline impact",
                value: data.feeds_reports
                  ? "Connected"
                  : "None — never replaces scispaCy, medSpaCy, or rule extraction",
              },
              { label: "Evaluated domain", value: data.domain.evaluated_domain },
              { label: "Out-of-domain boundary", value: data.domain.outside_evaluated_domain },
              { label: "Promotion", value: humanize(data.promotion) },
            ]}
          />

          <div className="overflow-x-auto">
            <Table
              headers={["Task", "Serving", "Labels", "Freeze integrity", "Literature held-out (1x)"]}
              dense
            >
              {data.tasks.map((task) => (
                <tr key={task.task_id}>
                  <td className="font-medium text-ink">
                    <code>{task.task_id}</code>
                    {task.frozen_at && (
                      <span className="mt-0.5 block text-2xs text-ink-3">Frozen {task.frozen_at}</span>
                    )}
                  </td>
                  <td>
                    <StatusBadge
                      status={task.served ? "RESEARCH_ONLY_UNVALIDATED" : "NOT_SERVED"}
                      label={task.served ? "Opt-in served" : "Not served"}
                      wrap
                    />
                    {task.not_served_reason && (
                      <p className="mt-1 max-w-xs text-2xs leading-4 text-ink-3">{task.not_served_reason}</p>
                    )}
                  </td>
                  <td className="text-xs text-ink-2">
                    {task.labels.length > 0 ? task.labels.join(", ") : "Gold-cue scope only"}
                  </td>
                  <td>
                    <StatusBadge status={task.integrity} wrap />
                  </td>
                  <td className="tabular text-xs text-ink-2">{formatBiomedBertHeldOut(task.held_out)}</td>
                </tr>
              ))}
            </Table>
          </div>

          {data.limitations.length > 0 && (
            <ul className="list-disc space-y-1 pl-4 text-xs leading-5 text-ink-2">
              {data.limitations.map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          )}

          {!data.serving_enabled ? (
            <Unavailable
              compact
              code="DISABLED"
              reason={
                <>
                  Opt-in span extraction is disabled unless the server starts with <code>{data.switch}</code>.
                  Candidate freeze hashes and literature held-out results remain inspectable above.
                </>
              }
            />
          ) : !canRun ? (
            <Unavailable
              compact
              code="BLOCKED"
              reason="Running experimental BiomedBERT extraction requires a verified researcher or administrator account."
            />
          ) : (
            <form onSubmit={(event) => void runExtract(event)} className="space-y-3 rounded-lg border border-line bg-surface-2 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-xs font-medium text-ink">In-memory literature span probe</p>
                <Badge tone="warning">No case writes · No probabilities</Badge>
              </div>
              <Field label="Candidate task" htmlFor={`${formPrefix}-task`}>
                <SelectInput
                  id={`${formPrefix}-task`}
                  value={activeTask}
                  onChange={(event) => setSelectedTask(event.target.value)}
                >
                  {servedTasks.map((task) => (
                    <option key={task.task_id} value={task.task_id}>
                      {task.task_id} ({task.labels.join(", ")})
                    </option>
                  ))}
                </SelectInput>
              </Field>
              <Field
                label="De-identified biomedical text (evaluated on PubMed / BioScope literature only)"
                htmlFor={`${formPrefix}-text`}
              >
                <TextArea
                  id={`${formPrefix}-text`}
                  rows={4}
                  maxLength={32768}
                  placeholder="Paste de-identified biomedical abstract or sentence text. Hospital notes and OCR output have no evaluation; text is processed in memory and not stored."
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  required
                />
              </Field>
              <label className="flex items-start gap-2 text-xs leading-5 text-ink-2">
                <input
                  type="checkbox"
                  checked={deidentified}
                  onChange={(event) => setDeidentified(event.target.checked)}
                  className="mt-1 accent-[var(--mt-accent)]"
                />
                I confirm this text contains no direct patient identifiers (processed in memory only; never stored or written to a case)
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  loading={busy}
                  disabled={!activeTask || !deidentified || !text.trim()}
                >
                  Run experimental probe
                </Button>
              </div>
              {extractError && <ErrorBlock message={extractError} />}
              {result && (
                <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={result.output_status} wrap />
                    <span className="text-xs text-ink-2">
                      {result.spans.length} span{result.spans.length === 1 ? "" : "s"} returned · scores: null (not scored or calibrated)
                    </span>
                  </div>
                  {result.spans.length > 0 ? (
                    <div className="overflow-x-auto">
                      <Table headers={["Label", "Start", "End", "Text"]} dense>
                        {result.spans.map((span, index) => (
                          <tr key={`${span.label}-${span.start}-${span.end}-${index}`}>
                            <td className="font-medium text-ink">{span.label}</td>
                            <td className="tabular">{span.start}</td>
                            <td className="tabular">{span.end}</td>
                            <td className="break-words text-ink-2">{span.text}</td>
                          </tr>
                        ))}
                      </Table>
                    </div>
                  ) : (
                    <p className="text-xs text-ink-3">No candidate spans matched this input text.</p>
                  )}
                </div>
              )}
            </form>
          )}
        </div>
      )}
    </Card>
  );
}
