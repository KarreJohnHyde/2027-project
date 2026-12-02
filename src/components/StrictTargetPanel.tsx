import { useState } from "react";
import { Download } from "lucide-react";
import { Button, Card, EmptyState, ErrorBlock, LoadingBlock, Metric, SelectInput, StatusBadge, Table } from "./ui";
import { humanize } from "../lib/format";
import { downloadJson } from "../lib/downloadJson";
import { useAsync } from "../lib/useAsync";
import { universalJson } from "../services/universal";

type ModelSummary = {
  model_id: string; display_name: string; task: string; status: string; blocker: string | null;
  counts: { expected: number; evaluated: number; passing: number; failing: number; missing_blocked: number; not_applicable: number };
  point_target_met: boolean; ci_supported: boolean; protocol_sha256: string | null;
};
type TargetIndex = {
  models: ModelSummary[];
  summary: { models: number; frozen_protocols: number; point_target_met: number; ci_supported: number };
};
type TargetDetail = ModelSummary & {
  prospective_count: number;
  prospective_requirements: { metric: string; class_label: string; subgroup: string; target: number | null; unit: string; comparison: string | null }[];
  historical_source_status: string;
  rows: {
    metric: string; class_label: string; subgroup: string; unit: string; comparison: string; target: number | null;
    target_exact: string; raw_value: number | null; raw_value_exact: string | null; ci_low_exact: string | null; ci_high_exact: string | null;
    support_n: number | null; support_patients: number | null; status: string; blocker: string | null; next_action: string;
  }[];
  historical_metrics: { metric: string; raw_value: number | null; support: number | null; source: string; report: string; historical_status: string }[];
};

function ModelTargets({ id }: { id: string }) {
  const result = useAsync(signal => universalJson<TargetDetail>(`/metrics/strict-targets/${encodeURIComponent(id)}`, { signal }), [id]);
  if (result.error) return <ErrorBlock message={result.error} onRetry={result.reload} />;
  const model = result.data;
  if (!model) return <LoadingBlock label="Reading the target ledger" />;
  const counts = model.counts;
  return <div className="space-y-3">
    <Card title={model.display_name} eyebrow={humanize(model.task)} actions={<StatusBadge status={model.status} />}>
      {model.blocker && <p className="mb-2 text-sm">{humanize(model.blocker)}</p>}
      {model.protocol_sha256 && <p className="mb-2 break-all text-xs text-ink-2">Frozen protocol · <code>{model.protocol_sha256}</code></p>}
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {Object.entries({ Expected: counts.expected, Evaluated: counts.evaluated, Passing: counts.passing, Failing: counts.failing,
          "Missing or blocked": counts.missing_blocked, "Predeclared exclusions": counts.not_applicable }).map(([label, value]) =>
          <div key={label}><dt className="text-xs text-ink-2">{label}</dt><dd className="text-xl font-semibold tabular">{value}</dd></div>)}
      </dl>
      <Button className="mt-3" size="sm" icon={Download} onClick={() => downloadJson(model, `medtwin-targets-${model.model_id}.json`)}>Export model ledger</Button>
    </Card>
    {!model.protocol_sha256 && model.prospective_count > 0 && <details className="rounded-xl border border-line bg-surface p-4">
      <summary className="text-sm font-medium">Proposed metric scope ({model.prospective_count})</summary>
      <p className="my-2 text-xs text-ink-2">These candidate rows come from the model task and registered classes. A reviewer must define applicability, units, bounds, subgroups and support before freezing a protocol.</p>
      <div className="max-h-96 overflow-auto"><Table dense headers={["Metric", "Class", "Subgroup", "Proposed bound"]}>
        {model.prospective_requirements.map(row => <tr key={JSON.stringify([row.metric, row.class_label, row.subgroup])}>
          <td>{row.metric}</td><td>{row.class_label}</td><td>{row.subgroup}</td>
          <td>{row.target === null ? "Requires protocol" : `${row.comparison} ${row.target} ${row.unit}`}</td>
        </tr>)}
      </Table></div>
    </details>}
    {model.rows.length > 0 && <Card title="Predeclared metrics">
      <Table dense headers={["Metric and scope", "Target", "Estimate", "Confidence interval", "Rows / patients", "Outcome"]}>
        {model.rows.map((row, index) => <tr key={index}>
          <td>{row.metric}<span className="block text-xs text-ink-2">{[row.class_label, row.subgroup].filter(Boolean).join(" · ")}</span></td>
          <td>{row.comparison} {row.target_exact} {row.unit}</td><td>{row.raw_value_exact ?? row.raw_value ?? "—"}</td>
          <td>{row.ci_low_exact !== null && row.ci_high_exact !== null ? `${row.ci_low_exact} – ${row.ci_high_exact}` : "Unavailable"}</td>
          <td>{row.support_n ?? "—"} / {row.support_patients ?? "—"}</td><td><StatusBadge status={row.status} />
            {row.blocker && <p className="mt-1 text-xs">{humanize(row.blocker)}</p>}{row.next_action && <p className="text-xs text-ink-2">{row.next_action}</p>}</td>
        </tr>)}
      </Table>
    </Card>}
    <Card title="Historical measurements" eyebrow="Previously recorded evidence">
      {model.historical_metrics.length ? <Table dense headers={["Metric", "Reported value", "Support", "Source report"]}>
        {model.historical_metrics.map((entry, index) => <tr key={index}><td>{entry.metric}</td><td className="tabular">{entry.raw_value ?? "—"}</td>
          <td>{entry.support ?? "—"}</td><td className="break-all">{entry.report || entry.source}</td></tr>)}
      </Table> : <p className="text-xs text-ink-2">{model.historical_source_status === "HISTORICAL_LEDGER_UNAVAILABLE" ? "The historical ledger is unavailable." : "No historical measurement is linked to this model."}</p>}
    </Card>
  </div>;
}

export default function StrictTargetPanel({ initialModel }: { initialModel: string | null }) {
  const index = useAsync(signal => universalJson<TargetIndex>("/metrics/strict-targets", { signal }), []);
  const [chosen, setChosen] = useState(initialModel ?? "");
  if (index.error) return <ErrorBlock message={index.error} onRetry={index.reload} />;
  if (!index.data) return <LoadingBlock label="Reading registered evaluation targets" />;
  const { models, summary } = index.data;
  const selected = chosen || models[0]?.model_id;
  return <section aria-label="Strict research targets" className="space-y-4">
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      <Metric label="Registered models" value={summary.models} />
      <Metric label="With frozen protocols" value={summary.frozen_protocols} />
      <Metric label="Meeting all point targets" value={summary.point_target_met} />
      <Metric label="With interval support" value={summary.ci_supported} />
    </div>
    <p className="max-w-3xl text-sm text-ink-2">Coverage of eligible inputs and rejection of unsupported inputs must each exceed 0.98. Incorrect refusals and acceptance of unsupported inputs must each stay below 0.02 on their respective populations. A processing failure counts separately from a refusal. Required performance metrics are assessed for each declared class and subgroup.</p>
    {models.length ? <>
      <label className="block max-w-lg text-xs text-ink-2">Registered model
        <SelectInput aria-label="Registered model" value={selected} onChange={event => setChosen(event.target.value)}>
          {chosen && !models.some(model => model.model_id === chosen) && <option value={chosen}>{chosen} (unavailable)</option>}
          {models.map(model => <option key={model.model_id} value={model.model_id}>{model.display_name}</option>)}
        </SelectInput>
      </label>
      {selected && <ModelTargets key={selected} id={selected} />}
    </> : <EmptyState title="No registered models" detail="The registry has no models to assess." />}
  </section>;
}
