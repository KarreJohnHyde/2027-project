import { useState } from "react";
import { Button, Card, ErrorBlock, Field, KeyValue, SelectInput, StatusBadge, Table, TextInput, Unavailable } from "./ui";
import { universalJson } from "../services/universal";
import { formatDate, formatNumber, humanize } from "../lib/format";

/** META-10 supervision (POST /cases/{id}/forecast-supervision). The backend decides and abstains; this view shows
 * exactly what it returned. Nothing is stored and nothing is extrapolated here. */
type Supervision = {
  output_kind: string; requested_kind: string; display_label: string; reasons: string[]; endpoint_id: string; unit: string;
  index_date: string | null; horizon_days: number | null; stored: boolean;
  checks: { usable_observations?: number; distinct_dates?: number; minimum_observations?: number; excluded_after_index?: number; identical_duplicates_collapsed?: number };
  observed_history: Array<{ observed_at: string; value: number; unit: string; source_id: string; source_kind: string }>;
  trend?: { first_value: number; last_value: number; absolute_change: number; span_days: number; change_per_365_days: number | null; observations: number; notice: string };
  prediction: Record<string, unknown> | null;
};

// Mirrors the backend's registered endpoints (forecast_supervisor.ENDPOINTS), which remain authoritative: a mismatch is refused there.
const ENDPOINTS = [
  { id: "egfr", organ: "kidney", unit: "mL/min/1.73m2", label: "eGFR (kidney)" },
  { id: "creatinine", organ: "kidney", unit: "mg/dL", label: "Creatinine (kidney)" },
  { id: "hba1c", organ: "endocrine", unit: "%", label: "HbA1c (endocrine)" },
  { id: "alt", organ: "liver", unit: "U/L", label: "ALT (liver)" },
  { id: "lvef", organ: "heart", unit: "%", label: "LVEF (heart)" },
];
const KINDS = [
  { id: "OBSERVED_HISTORY", label: "Observed history" },
  { id: "MEASURED_TREND", label: "Measured trend (descriptive)" },
  { id: "RESEARCH_ESTIMATE", label: "Research estimate" },
  { id: "MODEL_PREDICTION", label: "Learned model prediction" },
  { id: "RESEARCH_SIMULATION", label: "Research simulation" },
];
const FORWARD = new Set(["RESEARCH_ESTIMATE", "MODEL_PREDICTION", "RESEARCH_SIMULATION"]);

export default function ForecastSupervisionPanel({ caseId }: { caseId: number }) {
  const [endpoint, setEndpoint] = useState(ENDPOINTS[0].id);
  const [kind, setKind] = useState(KINDS[0].id);
  const [horizon, setHorizon] = useState("180");
  const [result, setResult] = useState<Supervision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = ENDPOINTS.find((item) => item.id === endpoint)!;

  async function run() {
    setBusy(true); setError(null);
    try {
      const body = { organ: chosen.organ, endpoint_id: chosen.id, unit: chosen.unit, requested_kind: kind,
        ...(FORWARD.has(kind) ? { horizon_days: Number(horizon) } : {}) };
      setResult(await universalJson<Supervision>(`/cases/${caseId}/forecast-supervision`, { method: "POST", body: JSON.stringify(body) }));
    } catch (err) {
      setResult(null); setError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  }

  return (
    <Card title="Forecast supervision" eyebrow="Research · nothing stored">
      <p className="text-xs leading-5 text-ink-2">Observed values and descriptive trends come from this case's documented laboratory results. Forward-looking requests are answered only by a registered model with a chronological held-out evaluation; none is registered, so they abstain with reasons.</p>
      <div className="mt-3 grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_8rem_auto]">
        <Field label="Endpoint"><SelectInput aria-label="Forecast endpoint" value={endpoint} onChange={(event) => setEndpoint(event.target.value)}>{ENDPOINTS.map((item) => <option key={item.id} value={item.id}>{item.label}, {item.unit}</option>)}</SelectInput></Field>
        <Field label="Requested output"><SelectInput aria-label="Requested output" value={kind} onChange={(event) => setKind(event.target.value)}>{KINDS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</SelectInput></Field>
        <Field label="Horizon (days)"><TextInput aria-label="Horizon in days" type="number" min={1} max={3650} value={horizon} disabled={!FORWARD.has(kind)} onChange={(event) => setHorizon(event.target.value)} /></Field>
        <Button variant="primary" loading={busy} disabled={FORWARD.has(kind) && !(Number(horizon) >= 1 && Number(horizon) <= 3650)} onClick={() => void run()}>Check request</Button>
      </div>
      {error && <div className="mt-3"><ErrorBlock message={error} /></div>}
      {result && (
        <div className="mt-4 space-y-3" aria-live="polite">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={result.output_kind} label={result.display_label} />
            <span className="text-xs text-ink-2">Requested: {humanize(result.requested_kind)} · index date {result.index_date ? formatDate(result.index_date, true) : "—"}{result.horizon_days ? ` · horizon ${result.horizon_days} days` : ""} · {result.stored ? "stored" : "not stored"}</span>
          </div>
          {result.output_kind === "UNAVAILABLE" && <Unavailable code={result.reasons[0] ?? "UNAVAILABLE"} reason={result.reasons.length ? `Abstained: ${result.reasons.map(humanize).join("; ")}.` : "Abstained."} />}
          <KeyValue columns={3} items={[
            { label: "Usable observations", value: result.checks.usable_observations ?? "—" },
            { label: "Distinct dates", value: result.checks.distinct_dates ?? "—" },
            { label: "Minimum required", value: result.checks.minimum_observations ?? "—" },
            { label: "Excluded after index date", value: result.checks.excluded_after_index ?? 0 },
            { label: "Identical duplicates collapsed", value: result.checks.identical_duplicates_collapsed ?? 0 },
            { label: "Unit", value: result.unit },
          ]} />
          {result.trend && (
            <div className="rounded-lg border border-line p-3">
              <p className="text-xs font-medium text-ink">Measured trend (descriptive, not a prediction)</p>
              <p className="tabular mt-1 text-sm text-ink">{formatNumber(result.trend.first_value, 2)} → {formatNumber(result.trend.last_value, 2)} {result.unit} over {formatNumber(result.trend.span_days, 0)} days ({result.trend.observations} observations){result.trend.change_per_365_days !== null ? `; ${formatNumber(result.trend.change_per_365_days, 2)} ${result.unit} per 365 days` : ""}</p>
              <p className="mt-1 text-xs text-ink-3">{result.trend.notice}</p>
            </div>
          )}
          {result.prediction && <pre className="overflow-x-auto rounded-lg border border-line bg-surface-2 p-3 text-xs">{JSON.stringify(result.prediction, null, 2)}</pre>}
          {result.observed_history.length > 0 && (
            <Table dense headers={["Observed", "Value", "Unit", "Source"]}>
              {result.observed_history.map((row) => <tr key={`${row.source_id}-${row.observed_at}`}><td>{formatDate(row.observed_at, true)}</td><td className="tabular">{formatNumber(row.value, 2)}</td><td>{row.unit}</td><td className="text-xs text-ink-2">{humanize(row.source_kind)} · {row.source_id}</td></tr>)}
            </Table>
          )}
        </div>
      )}
    </Card>
  );
}
