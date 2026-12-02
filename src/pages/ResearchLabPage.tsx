import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { BrainCircuit, Download, RefreshCw } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../services/api";
import { LAB_WORKFLOWS, type LabField, type LabOperation } from "../data/researchLabWorkflows";
import { useAsync } from "../lib/useAsync";
import { errorMessage, formatDate, formatNumber, formatUnitScale, humanize } from "../lib/format";
import { Link, useLocation, navigate } from "../lib/router";
import { useSelectedCase, useWorkspace } from "../state/workspace";
import type { JsonValue, ResearchRecord, ResearchWorkspace } from "../types/researchLab";
import ResearchImpactPreview from "../components/ResearchImpactPreview";
import ResearchAnnotationWorkbench from "../components/ResearchAnnotationWorkbench";
import ResearchTableEditor from "../components/ResearchTableEditor";
import SavedResearchContours from "../components/SavedResearchContours";
import BiomedBertExperimentalPanel from "../components/BiomedBertExperimentalPanel";
import { Badge, Button, Card, EmptyState, ErrorBlock, Field, FileInput, LoadingBlock, Metric, PageHeader, SelectInput, StatusBadge, Table, TextArea, TextInput } from "../components/ui";

function download(value: unknown, filename: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ResearchField({ label, hint, htmlFor, children }: { label: string; hint?: ReactNode; htmlFor: string; children: ReactNode }) {
  return <div className="min-w-0"><label htmlFor={htmlFor} className="text-xs font-medium text-ink-2">{label}</label><div className="mt-1">{children}</div>{hint && <p id={`${htmlFor}-hint`} className="mt-1 text-2xs leading-4 text-ink-3">{hint}</p>}</div>;
}

// Risks, risk differences, proportions and standardized mean differences are shown at fixed precision (formatUnitScale),
// so cancellation residue such as -1.11e-16 reads as 0; every other number keeps formatNumber.
const UNIT_SCALE = /(^|_)(risk|smd|proportion)(_|$)/;

function primitive(value: JsonValue | undefined, name?: string): string {
  if (value === null || value === undefined) return "Not available";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return name && UNIT_SCALE.test(name) ? formatUnitScale(value) : formatNumber(value, 5);
  if (typeof value === "string") return value.includes("_") && /^[A-Z0-9_]+$/.test(value) ? humanize(value) : value;
  return "";
}

function rows(value: JsonValue | undefined): Record<string, JsonValue>[] {
  return Array.isArray(value) ? value.filter((x): x is Record<string, JsonValue> => x !== null && typeof x === "object" && !Array.isArray(x)) : [];
}

function Values({ value, depth = 0, name }: { value: JsonValue; depth?: number; name?: string }) {
  // The exact stored number stays available on hover and in the exported record.
  if (value === null || typeof value !== "object") return <span className="break-words" title={typeof value === "number" ? String(value) : undefined}>{primitive(value, name)}</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-ink-3">None recorded</span>;
    if (value.every(x => x === null || typeof x !== "object")) return <ul className="list-inside list-disc space-y-1">{value.map((x, i) => <li key={i}>{primitive(x)}</li>)}</ul>;
    const objects = rows(value);
    const columns = [...new Set(objects.flatMap(Object.keys))].filter(k => objects.every(r => r[k] === undefined || r[k] === null || typeof r[k] !== "object")).slice(0, 8);
    return <div className="max-h-96 overflow-auto"><Table headers={columns.map(humanize)} dense>{objects.slice(0, 200).map((row, i) => <tr key={i}>{columns.map(k => <td key={k}>{primitive(row[k], k)}</td>)}</tr>)}</Table>{objects.length > 200 && <p>Showing the first 200 rows. Export includes every row.</p>}</div>;
  }
  return <dl className={`grid gap-2 ${depth ? "" : "sm:grid-cols-2"}`}>{Object.entries(value).map(([key, item]) => <div key={key} className="min-w-0 rounded-md border border-line p-2.5">
    <dt className="mb-1 text-2xs font-medium text-ink-3">{humanize(key)}</dt><dd className="text-xs text-ink-2"><Values value={item} depth={depth + 1} name={key} /></dd>
  </div>)}</dl>;
}

function SourceComparison({ sourceId, date }: { sourceId: number; date: string }) {
  const [state, setState] = useState<{ url?: string; error?: string }>({});
  useEffect(() => {
    let cancelled = false; let url: string | undefined;
    api.renderImagingSlice(sourceId, { axis: "axial" }).then(result => {
      url = result.url;
      if (cancelled) URL.revokeObjectURL(url); else setState({ url });
    }, error => { if (!cancelled) setState({ error: errorMessage(error) }); });
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [sourceId]);
  return <figure className="min-w-0 rounded-lg border border-line p-3">
    <figcaption className="mb-2 text-xs font-medium">{date} · source #{sourceId}</figcaption>
    {state.url ? <img className="h-60 w-full rounded bg-black object-contain" src={state.url} alt={`Unregistered source preview for ${date}`} /> : state.error ? <p className="text-xs text-ink-2">{state.error}</p> : <LoadingBlock label="Rendering source preview" />}
    <Link to={`/imaging?upload=${sourceId}`} className="mt-2 block text-xs text-accent-text underline">Inspect full imaging source</Link>
  </figure>;
}

const BALANCE_STATES: Record<string, { label: string; tone: "good" | "warning" | "neutral" }> = {
  BALANCE_DEMONSTRATED_UNDER_DIAGNOSTICS: { label: "Balanced under these diagnostics", tone: "good" },
  RESIDUAL_IMBALANCE: { label: "Residual imbalance", tone: "warning" },
  INSUFFICIENT_EVIDENCE: { label: "Insufficient evidence", tone: "warning" },
  NOT_SUPPLIED: { label: "Diagnostics unavailable: no covariates supplied", tone: "neutral" },
};

function asObject(value: JsonValue | undefined): Record<string, JsonValue> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value : null;
}

/** META-11: absolute standardized mean differences before and after the analysis's own weights. An undefined SMD is
 * shown as undefined, never as zero; an improvement is not shown as balance. Invalid covariates are refused (422) by the
 * API and never reach this table. */
function CovariateBalance({ value }: { value: JsonValue | undefined }) {
  const balance = asObject(value);
  if (!balance) return null;
  const state = BALANCE_STATES[String(balance.state)] ?? { label: humanize(String(balance.state)), tone: "neutral" as const };
  const covariates = Object.entries(asObject(balance.covariates) ?? {});
  const reasons = Array.isArray(balance.reasons) ? balance.reasons.map(String) : [];
  const smd = (x: JsonValue | undefined) => (typeof x === "number" ? formatUnitScale(Math.abs(x), 2) : "Undefined");
  return <section aria-label="Covariate balance" className="mt-3 space-y-2">
    <div className="flex flex-wrap items-center gap-2"><h4 className="text-sm font-medium text-ink">Covariate balance</h4><Badge tone={state.tone}>{state.label}</Badge></div>
    <p className="text-xs text-ink-3">Absolute standardized mean difference (SMD); a covariate counts as balanced below {String(balance.threshold_abs_smd ?? 0.1)} after weighting. Weights: {humanize(String(balance.method ?? "")).toLowerCase()}.</p>
    {covariates.length > 0 && (() => {
      const items = covariates.map(([name, raw]) => {
        const item = asObject(raw) ?? {};
        const balanced = item.balanced === true;
        const verdict = balanced ? "Balanced" : typeof item.smd_adjusted !== "number" ? "Undefined (arms separated)" : "Imbalanced";
        return { name, type: String(item.type ?? ""), before: smd(item.smd_unadjusted), after: smd(item.smd_adjusted), balanced, verdict,
                 change: item.change ? humanize(String(item.change)) : "Not assessable" };
      });
      return <>
        {/* Phones: one block per covariate, so the after-weighting value and verdict are never scrolled out of view. */}
        <ul className="space-y-2 sm:hidden">{items.map(i => <li key={i.name} className="rounded-lg bg-surface-2 p-2 text-xs">
          <p className="font-medium text-ink">{i.name} <span className="text-2xs text-ink-3">{i.type}</span></p>
          <p className="tabular mt-1 text-ink-2">|SMD| before {i.before} · after {i.after} · {i.change}</p>
          <div className="mt-1"><Badge tone={i.balanced ? "good" : "warning"}>{i.verdict}</Badge></div>
        </li>)}</ul>
        <div className="hidden overflow-x-auto sm:block"><Table headers={["Covariate", "|SMD| before", "|SMD| after", "Balance", "Change"]} dense>
          {items.map(i => <tr key={i.name}>
            <td className="font-medium">{i.name}<span className="ml-1 text-2xs text-ink-3">{i.type}</span></td>
            <td className="tabular">{i.before}</td>
            <td className="tabular">{i.after}</td>
            <td><Badge tone={i.balanced ? "good" : "warning"}>{i.verdict}</Badge></td>
            <td>{i.change}</td>
          </tr>)}
        </Table></div>
      </>;
    })()}
    {reasons.length > 0 && <p className="text-xs text-ink-2">Reasons: {reasons.map(humanize).join("; ")}.</p>}
    <p className="text-xs text-ink-2">Exploratory association only. {String(balance.notice ?? "")}</p>
  </section>;
}

function AnalysisVisual({ record, caseId }: { record: ResearchRecord; caseId: number }) {
  if (record.kind === "region_annotation") return <div className="my-4"><SavedResearchContours caseId={caseId} records={[record]} /></div>;
  if (record.kind === "lesion_track") {
    const observations = rows(record.result.observations);
    const endpoints = observations.length > 1 ? [observations[0], observations[observations.length - 1]] : observations;
    return <div className="my-4 space-y-2"><p className="text-xs text-ink-2">Source previews use independent source planes. They are not spatially aligned and do not localize the tracked lesion.</p><div className="grid gap-3 md:grid-cols-2">{endpoints.map(p => <SourceComparison key={Number(p.source_id)} sourceId={Number(p.source_id)} date={String(p.date)} />)}</div></div>;
  }
  if (record.kind !== "dynamic_twin") return null;
  const data = [...rows(record.result.calibration_points).map(p => ({ date: String(p.date), observed: Number(p.value) })),
    ...rows(record.result.chronological_holdout).map(p => ({ date: String(p.date), observed: Number(p.value), candidate: Number(p.predicted_ml), persistence: Number(p.persistence_ml) }))];
  return <div className="my-4" role="img" aria-label="Observed kidney volumes and chronological held-out model predictions in millilitres">
    <div className="h-72"><ResponsiveContainer width="100%" height="100%"><LineChart data={data} margin={{ top: 12, right: 24, bottom: 8, left: 0 }}>
      <CartesianGrid stroke="var(--mt-line)" /><XAxis dataKey="date" tick={{ fontSize: 10, fill: "var(--mt-ink-2)" }} /><YAxis unit=" ml" tick={{ fontSize: 10, fill: "var(--mt-ink-2)" }} />
      <Tooltip contentStyle={{ background: "var(--mt-surface)", borderColor: "var(--mt-line)", color: "var(--mt-ink)" }} /><Legend />
      <Line dataKey="observed" name="Observed" stroke="var(--mt-series-1)" strokeWidth={2} dot />
      <Line dataKey="candidate" name="Candidate holdout" stroke="var(--mt-series-2)" strokeWidth={2} strokeDasharray="5 3" dot />
      <Line dataKey="persistence" name="Persistence holdout" stroke="var(--mt-ink-3)" strokeDasharray="2 4" dot />
    </LineChart></ResponsiveContainer></div>
  </div>;
}

function RecordCard({ record, caseId, onChanged, canWrite }: { record: ResearchRecord; caseId: number; onChanged: () => void; canWrite: boolean }) {
  const [showContour, setShowContour] = useState(false);
  const userId = useWorkspace(s => s.user?.id);
  const [rationale, setRationale] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function action(run: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await run(); onChanged(); } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  async function exportRecord() {
    const current = await api.getResearchRecord(caseId, record.id);
    download(current, `medtwin-${record.kind}-${record.id}.json`);
  }
  const expandable = ["observations", "examples", "chronological_holdout", "calibration_points", "nodes", "subgroups", "arms"];
  const headline = Object.fromEntries(Object.entries(record.result).filter(([key, value]) => !expandable.includes(key) && (value === null || typeof value !== "object")));
  return <Card title={record.title} eyebrow={`${humanize(record.kind)} · ${formatDate(record.created_at, true)}`} actions={<><StatusBadge status={record.freshness} /><StatusBadge status={record.review?.decision ?? "PENDING_REVIEW"} /><Button size="sm" icon={Download} loading={busy} onClick={() => void action(exportRecord)}>Export record</Button></>}>
    {record.freshness === "STALE" && <div role="alert" className="mb-3 rounded-lg border border-warning p-3 text-xs text-warning-text">Source evidence or a parent decision changed. Preserve this historical result and create a new version before reuse.</div>}
    <Values value={headline} />
    {record.kind === "trial_analysis" && <CovariateBalance value={record.result.covariate_balance} />}
    {record.kind === "region_annotation" ? <details className="mt-3" onToggle={event => setShowContour(event.currentTarget.open)}><summary className="cursor-pointer text-xs font-medium">Inspect saved reference contour</summary>{showContour && <AnalysisVisual record={record} caseId={caseId} />}</details> : <AnalysisVisual record={record} caseId={caseId} />}
    {Object.entries(record.result).filter(([, value]) => value !== null && typeof value === "object").map(([key, value]) => <details key={key} className="mt-3 rounded-lg border border-line p-3"><summary className="text-xs font-medium">{humanize(key)}</summary><div className="mt-3"><Values value={value} /></div></details>)}
    <details className="mt-3 text-xs text-ink-2"><summary>Provenance and frozen inputs</summary><p className="mt-2 break-all font-mono">Record SHA-256: {record.digest}</p><p className="mt-1">{Object.keys(record.source_versions).length} source versions · {record.parent_ids.length} parent records</p><div className="mt-2"><Values value={record.payload} /></div></details>
    {record.review ? <p className="mt-3 text-xs text-ink-2">Reviewer #{record.review.decided_by_id}: {record.review.rationale}. This decision does not activate a clinical model.</p> : canWrite && userId !== record.created_by_id && record.freshness === "CURRENT" ? <div className="mt-4 space-y-2 border-t border-line pt-3">
      <Field label="Independent review rationale" htmlFor={`rationale-${record.id}`}><TextInput id={`rationale-${record.id}`} value={rationale} maxLength={2000} onChange={e => setRationale(e.target.value)} /></Field>
      <div className="flex flex-wrap gap-2"><Button size="sm" disabled={busy || rationale.trim().length < 3} onClick={() => void action(() => api.decideResearchRecord(caseId, record.id, "APPROVED", rationale))}>Approve research record</Button><Button size="sm" disabled={busy || rationale.trim().length < 3} onClick={() => void action(() => api.decideResearchRecord(caseId, record.id, "REJECTED", rationale))}>Reject research record</Button></div>
    </div> : !record.review && <p className="mt-3 text-xs text-ink-3">A different verified researcher or clinician must review this record.</p>}
    {record.kind === "network_protocol" && canWrite && <div className="mt-3"><Button size="sm" loading={busy} onClick={() => void action(async () => { const result = await api.getResearchNetworkPackage(caseId, record.id); download(result, `evaluation-package-${record.id}.json`); })}>Export signed evaluation package</Button></div>}
    {record.kind === "study_package" && canWrite && <div className="mt-3"><Button size="sm" loading={busy} onClick={() => void action(async () => {
      const blob = await api.downloadResearchStudyPackage(caseId, record.id);
      const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = `study-evidence-${record.id}.zip`; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    })}>Download sealed study package</Button></div>}
    {error && <div className="mt-3"><ErrorBlock message={error} /></div>}
  </Card>;
}

function WorkForm({ operation, workspace, onSaved, canWrite }: { operation: LabOperation; workspace: ResearchWorkspace; onSaved: () => void; canWrite: boolean }) {
  const prefix = useId();
  const [values, setValues] = useState<Record<string, JsonValue>>({});
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const set = (key: string, value: JsonValue) => {
    const cohort = operation.kind === "experiment_protocol" && key === "cohort_id" ? workspace.records.find(r => r.id === value) : null;
    setValues(v => ({ ...v, [key]: value, ...(cohort ? { dataset_manifest_sha256: cohort.result.manifest_sha256, split_manifest_sha256: cohort.result.split_manifest_sha256 } : {}) })); setSuccess(false);
  };

  function selected(key: string) { const v = values[key]; return Array.isArray(v) ? v.map(String) : []; }
  function toggle(key: string, value: string, numeric: boolean) {
    const next = selected(key).includes(value) ? selected(key).filter(x => x !== value) : [...selected(key), value];
    set(key, numeric ? next.map(Number) : next);
  }
  async function importJson(field: LabField, file?: File) {
    if (!file) return;
    setError(null);
    try {
      if (file.size > 512 * 1024) throw new Error("Research input files are limited to 512 KB.");
      const parsed: unknown = JSON.parse(await file.text());
      if (parsed === null || typeof parsed !== "object") throw new Error("Choose a JSON array or object matching the example.");
      set(field.key, parsed as JsonValue);
    } catch (err) { setError(errorMessage(err)); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(null); setSuccess(false); setBusy(true);
    try {
      const payload: Record<string, JsonValue> = { kind: operation.kind, title, ...values };
      for (const f of operation.fields) {
        if (f.type === "check" && !(f.key in payload)) payload[f.key] = false;
        if (f.options && !(f.key in payload)) payload[f.key] = f.options[0];
        if (f.optional && (payload[f.key] === "" || !(f.key in payload))) {
          if (["cohort_definition", "drift_evaluation"].includes(operation.kind)) delete payload[f.key];
          else payload[f.key] = null;
        }
        if (f.type === "tokens") payload[f.key] = String(values[f.key] ?? "").split(",").map(s => s.trim()).filter(Boolean);
      }
      if (operation.kind === "trial_protocol") payload.confounders = String(values.confounders ?? "").split(",").map(s => s.trim()).filter(Boolean);
      if (operation.kind === "lesion_track" && !payload.observations) throw new Error("Select at least two dated volume observations.");
      await api.createResearchRecord(workspace.case_id, payload);
      setSuccess(true); setTitle(""); setValues({}); onSaved();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  function renderField(field: LabField) {
    const id = `${prefix}-${field.key}`;
    if (field.type === "check") return <label className="flex items-start gap-2 text-xs leading-5"><input type="checkbox" checked={values[field.key] === true} onChange={e => set(field.key, e.target.checked)} className="mt-1 accent-[var(--mt-accent)]" />{field.label}</label>;
    let choices: { value: string; label: string }[] | null = null;
    if (field.type === "sources") choices = workspace.sources.filter(s => s.active).map(s => ({ value: String(s.id), label: `#${s.id} · ${s.filename} · ${s.modality}` }));
    if (field.type === "measurements") choices = workspace.measurements.filter(m => /kidney|renal/i.test(m.name) && /volume/i.test(m.name) && m.date).map(m => ({ value: String(m.id), label: `${m.date} · ${m.display_name} · ${m.value} ${m.unit}` }));
    if (field.type === "all_measurements") choices = workspace.measurements.map(m => ({ value: String(m.id), label: `#${m.id} / ${m.display_name} / ${m.value} ${m.unit}` }));
    if (field.type === "nodes") choices = workspace.nodes.filter(n => n.details.active_evidence).map(n => ({ value: n.id, label: `${n.id} · ${n.label}` }));
    if (field.type === "findings") choices = workspace.learning_queue.items.map(f => ({ value: String(f.finding_id), label: `#${f.finding_id} · ${f.label}` }));
    if (field.type === "records") choices = workspace.records.filter(r => (field.recordKind ? (Array.isArray(field.recordKind) ? field.recordKind.includes(r.kind) : r.kind === field.recordKind) : r.kind !== "study_package") && r.freshness === "CURRENT" && r.review?.decision !== "REJECTED").map(r => ({ value: r.id, label: `${r.title} · ${r.review?.decision ?? "Pending review"}` }));
    const multiple = ["source_ids", "measurement_ids", "node_ids", "label_ids", "parent_ids", "annotation_ids", "record_ids"].includes(field.key);
    if (choices && multiple) return <fieldset className="min-w-0"><legend className="mb-1.5 text-xs font-medium">{field.label}</legend><div className="max-h-48 space-y-1 overflow-y-auto rounded-lg border border-line p-2">{choices.length ? choices.map(c => <label key={c.value} className="flex gap-2 rounded p-1.5 text-xs hover:bg-surface-2"><input type="checkbox" checked={selected(field.key).includes(c.value)} onChange={() => toggle(field.key, c.value, field.type === "sources" || field.type === "measurements" || field.type === "all_measurements")} className="accent-[var(--mt-accent)]" /><span className="break-words">{c.label}</span></label>) : <p className="p-2 text-xs text-ink-3">No eligible records yet. Add and review source evidence first.</p>}</div></fieldset>;
    if (field.type === "observations") {
      const observations = rows(values.observations);
      const candidates = workspace.measurements.filter(m => /volume/i.test(m.name) && /kidney|renal/i.test(m.name) && m.date);
      return <fieldset><legend className="mb-2 text-xs font-medium">{field.label}</legend><div className="max-h-64 space-y-2 overflow-y-auto">{candidates.length ? candidates.map(m => {
        const existing = observations.find(o => o.measurement_id === m.id);
        return <div key={m.id} className="rounded-lg border border-line p-2 text-xs"><label className="flex gap-2"><input type="checkbox" checked={Boolean(existing)} onChange={e => set("observations", e.target.checked ? [...observations, { measurement_id: m.id, uncertainty_ml: 0 }] : observations.filter(o => o.measurement_id !== m.id))} />{m.date} · {m.value} {m.unit} · #{m.id}</label>{existing && <label className="mt-2 block">Reviewer measurement bound in ml<TextInput aria-label={`Uncertainty for measurement ${m.id}`} type="number" min="0" step="any" value={Number(existing.uncertainty_ml)} onChange={e => set("observations", observations.map(o => o.measurement_id === m.id ? { ...o, uncertainty_ml: Number(e.target.value) } : o))} /></label>}</div>;
      }) : <p className="text-xs text-ink-3">This case needs at least two dated kidney volume measurements linked to imaging sources.</p>}</div></fieldset>;
    }
    if (field.type === "json") return <ResearchField label={field.label} hint={field.hint} htmlFor={id}><div className="space-y-2"><ResearchTableEditor value={values[field.key]} template={field.template} onChange={v => set(field.key, v)} /><details><summary className="text-xs">Import a prepared research file</summary><FileInput id={id} aria-describedby={field.hint ? `${id}-hint` : undefined} accept=".json,application/json" onChange={e => void importJson(field, e.target.files?.[0])} className="mt-2" /><Button size="sm" onClick={() => download(field.template, `${field.key}-example.json`)}>Download format example</Button></details>{values[field.key] && <p role="status" className="text-xs text-accent-text">Loaded {Array.isArray(values[field.key]) ? `${(values[field.key] as JsonValue[]).length} rows` : "an object"}. The server checks the full input before saving.</p>}</div></ResearchField>;
    if (choices || field.options) return <ResearchField label={field.label} hint={field.hint} htmlFor={id}><SelectInput id={id} aria-describedby={field.hint ? `${id}-hint` : undefined} value={String(values[field.key] ?? (field.options?.[0] ?? ""))} onChange={e => set(field.key, field.type === "findings" || field.type === "sources" ? Number(e.target.value) : e.target.value)} required={!field.optional && field.type !== "tokens"}><option value="" disabled>Select {field.label.toLowerCase()}</option>{(choices ?? field.options?.map(s => ({ value: s, label: humanize(s) })) ?? []).map(c => <option key={c.value} value={c.value}>{c.label}</option>)}</SelectInput></ResearchField>;
    return <ResearchField label={field.label} hint={field.hint} htmlFor={id}>{field.type === "textarea" ? <TextArea id={id} aria-describedby={field.hint ? `${id}-hint` : undefined} rows={field.key === "message" ? 10 : 3} maxLength={field.key === "message" ? 131072 : 2000} value={String(values[field.key] ?? "")} onChange={e => set(field.key, e.target.value)} required={!field.optional} /> : <TextInput id={id} aria-describedby={field.hint ? `${id}-hint` : undefined} type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"} step={field.type === "number" ? "any" : undefined} maxLength={500} value={String(values[field.key] ?? "")} onChange={e => set(field.key, field.type === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value)} required={!field.optional && field.type !== "tokens"} />}</ResearchField>;
  }
  return <Card title={operation.label}><form onSubmit={event => void submit(event)} className="space-y-4">
    <Field label="Record title" htmlFor={`${prefix}-title`}><TextInput id={`${prefix}-title`} minLength={3} maxLength={160} value={title} onChange={e => setTitle(e.target.value)} required /></Field>
    {operation.fields.map(field => <div key={field.key}>{renderField(field)}</div>)}
    {operation.kind === "annotation_adjudication" && <SavedResearchContours caseId={workspace.case_id} records={workspace.records.filter(r => selected("annotation_ids").includes(r.id))} />}
    {!canWrite && <p className="text-xs text-warning-text">Saving research records requires a verified researcher, clinician, or administrator account with case write access.</p>}
    {error && <ErrorBlock message={error} />}{success && <p role="status" className="text-xs text-good-text">Saved. The immutable record appears in the history below.</p>}
    <Button type="submit" variant="primary" loading={busy} disabled={!canWrite}>{operation.action}</Button>
  </form></Card>;
}

function LabWorkspace({ caseId }: { caseId: number }) {
  const { search } = useLocation();
  const workflow = LAB_WORKFLOWS.find(w => w.id === search.get("workstream")) ?? LAB_WORKFLOWS[0];
  const [chosenOperation, setOperation] = useState<string | null>(null);
  const operation = workflow.operations.find(o => o.kind === chosenOperation) ?? workflow.operations[0];
  const evidenceVersion = useWorkspace(s => s.evidenceVersion);
  const user = useWorkspace(s => s.user);
  const canWrite = Boolean(user && ["admin", "researcher", "clinician"].includes(user.role) && user.verification_status === "VERIFIED");
  const workspace = useAsync(() => api.getResearchWorkspace(caseId), [caseId]);
  const reloadResearch = workspace.reload;
  // Refresh evidence within this case without remounting an in-progress form.
  // A different case still receives a new LabWorkspace and a fresh draft.
  useEffect(() => { reloadResearch(); }, [evidenceVersion, reloadResearch]);
  const [sourceId, setSourceId] = useState("");
  const [biomedToggle, setBiomedToggle] = useState<{ workstream: string; open: boolean } | null>(null);
  const showBiomed = biomedToggle?.workstream === workflow.id ? biomedToggle.open : workflow.id === "experiments";
  useEffect(() => {
    const onFocus = () => reloadResearch();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [reloadResearch]);
  const data = workspace.data;
  const activeJobs = data?.jobs.some(j => ["QUEUED", "RUNNING"].includes(j.status)) ?? false;
  useEffect(() => {
    if (!activeJobs) return;
    const timer = window.setInterval(reloadResearch, 5000);
    return () => window.clearInterval(timer);
  }, [activeJobs, reloadResearch]);
  const scoped = data?.records.filter(r => workflow.operations.some(o => o.kind === r.kind)) ?? [];
  return <>
    <PageHeader eyebrow="Controlled research" title="Research Lab" description="Connected research workstreams with source annotation, cohort checks, immutable inputs and independent review." actions={<Button icon={RefreshCw} loading={workspace.loading} onClick={workspace.reload}>Refresh research</Button>} />
    <nav aria-label="Research workstreams" className="mb-5 grid gap-2 sm:grid-cols-3 xl:grid-cols-5">{LAB_WORKFLOWS.map((w, i) => <button type="button" key={w.id} aria-current={workflow.id === w.id ? "page" : undefined} onClick={() => { setOperation(null); navigate(`/research/lab?workstream=${w.id}`); }} className={`rounded-lg border p-3 text-left text-xs transition ${workflow.id === w.id ? "border-accent bg-accent-soft text-accent-text" : "border-line bg-surface text-ink-2 hover:bg-surface-2"}`}><span className="mr-2 font-mono text-ink-3">{String(i + 1).padStart(2, "0")}</span>{w.title}</button>)}</nav>
    {workspace.error && <ErrorBlock message={workspace.error} onRetry={workspace.reload} />}
    {!data ? !workspace.error && <LoadingBlock label="Loading case research evidence" /> : <>
      <div className="mb-5 grid gap-3 sm:grid-cols-3"><Metric label="Saved research records" value={data.records.length} /><Metric label="Stale source dependencies" value={data.records.filter(r => r.freshness === "STALE").length} note="Create a new version before reuse" /><Metric label="Awaiting independent review" value={data.records.filter(r => !r.review).length} /></div>
      <details className="mb-5 rounded-lg border border-line bg-surface p-4"><summary className="cursor-pointer text-sm font-medium">Renal study pathway and release gates</summary><ol className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{[
        ["1. Source and review", `${data.sources.filter(s => s.active).length} active sources; ${data.measurements.filter(m => /kidney|renal|creatinine|egfr/i.test(m.name)).length} renal measurements`, "/documents/verify", "Review source dates, units, certainty and corrections."],
        ["2. Independent annotation", `${data.records.filter(r => r.kind === "annotation_adjudication" && r.freshness === "CURRENT").length} current adjudications`, "/research/lab?workstream=annotations", "Two annotators and an independent adjudicator are required."],
        ["3. Freeze the cohort", `${data.records.filter(r => r.kind === "cohort_definition" && r.result.evaluation_eligible === true && r.freshness === "CURRENT").length} eligible cohort manifests`, "/research/lab?workstream=cohorts", "Resolve leakage, missing labels and duplicate sources."],
        ["4. Track and experiment", `${data.records.filter(r => ["lesion_track", "experiment_run"].includes(r.kind) && r.freshness === "CURRENT").length} current tracking or run receipts`, "/research/lab?workstream=experiments", "Kidney training requires documented rights and training authorization. Review failure receipts."],
        ["5. Independent validation", `${data.records.filter(r => r.kind === "network_result" && r.freshness === "CURRENT").length} verified signed site results`, "/research/lab?workstream=network", "Participating sites and independently obtained outcomes remain external requirements."],
        ["6. Seal the research release", `${data.records.filter(r => r.kind === "study_package" && r.freshness === "CURRENT").length} evidence packages`, "/research/lab?workstream=packages", "Hosted CI, key custody, access review and off-host recovery need operational evidence."],
      ].map(([title, status, href, detail]) => <li key={title} className="rounded border border-line p-3 text-xs"><Link to={href} className="font-medium text-accent-text underline">{title}</Link><p className="mt-2">{status}</p><p className="mt-1 text-ink-3">{detail}</p></li>)}</ol><p className="mt-3 text-xs text-ink-3">Counts show recorded work, not clinical validation or release approval.</p></details>
      {data.truncated && <p role="alert" className="mb-4 text-xs text-warning-text">The source picker reached its display limit. Hidden records are not represented as a complete inventory.</p>}
      <div className="mb-4"><h2 className="text-lg font-semibold">{workflow.title}</h2><p className="mt-1 text-sm leading-6 text-ink-2">{workflow.description}</p><p className="mt-2 text-xs leading-5 text-ink-3">{workflow.boundary}</p></div>
      {workflow.id === "impact" && <div className="mb-4"><Card title="Preview a source change"><div className="space-y-3"><ResearchField label="Source to change or withdraw" htmlFor="impact-source"><SelectInput id="impact-source" value={sourceId} onChange={e => setSourceId(e.target.value)}><option value="">Select a source</option>{data.sources.map(s => <option value={s.id} key={s.id}>#{s.id} · {s.filename}</option>)}</SelectInput></ResearchField>{sourceId && <ResearchImpactPreview key={sourceId} caseId={caseId} sourceId={Number(sourceId)} />}<p className="text-xs text-ink-3">Correction proposals also expose this preview beside their approval controls.</p></div></Card></div>}
      {workflow.id === "learning" && <div className="mb-4"><Card title="Hard-case annotation queue" padded={false}>{data.learning_queue.items.length ? <Table headers={["Finding", "Review priority", "Reason"]} dense>{data.learning_queue.items.slice(0, 30).map(f => <tr key={f.finding_id}><td>#{f.finding_id} · {f.label}</td><td>{f.priority}</td><td>{f.reasons.map(humanize).join(", ")}</td></tr>)}</Table> : <p className="p-4 text-xs text-ink-3">No active findings need annotation yet.</p>}<p className="border-t border-line p-3 text-xs text-ink-3">{data.learning_queue.priority_semantics}</p></Card></div>}
      {workflow.id === "shadow" && data.shadow_studies.length > 0 && <div className="mb-4"><Card title="Cumulative shadow study results"><p className="mb-3 text-xs text-ink-2">Current, unrejected batches and appended independent outcomes. Stale inputs are excluded.</p>{data.shadow_studies.map((study, i) => <div key={i} className="mb-3"><Values value={study} /></div>)}</Card></div>}
      {workflow.id === "shadow" && data.jobs.length > 0 && <div className="mb-4"><Card title="Isolated prediction jobs" padded={false}><Table headers={["Job", "Status", "Progress"]} dense>{data.jobs.map(j => <tr key={j.id}><td>#{j.id}</td><td><StatusBadge status={j.status} /></td><td>{j.progress}%</td></tr>)}</Table><Link to="/processing" className="block p-3 text-xs text-accent-text underline">Inspect job diagnostics and cancellation</Link></Card></div>}
      {workflow.id === "network" && data.networks.length > 0 && <div className="mb-4"><Card title="Verified site participation"><p className="mb-3 text-xs text-ink-2">Pooled confusion counts retain the same frozen checkpoint and protocol. Site heterogeneity needs separate evaluation.</p>{data.networks.map((n, i) => <div key={i} className="mb-3"><Values value={n} /></div>)}</Card></div>}
      {workflow.operations.length > 1 && <div className="mb-4"><ResearchField label="Research action" htmlFor="lab-operation"><SelectInput id="lab-operation" value={operation.kind} onChange={e => setOperation(e.target.value)}>{workflow.operations.map(o => <option key={o.kind} value={o.kind}>{o.label}</option>)}</SelectInput></ResearchField></div>}
      {operation.kind === "region_annotation" ? <ResearchAnnotationWorkbench workspace={data} onSaved={workspace.reload} canWrite={canWrite} /> : <WorkForm key={`${caseId}-${operation.kind}`} operation={operation} workspace={data} onSaved={workspace.reload} canWrite={canWrite} />}
      <div className="mt-6 space-y-4"><h2 className="text-sm font-semibold">{workflow.title} history</h2>{scoped.length ? scoped.map(r => <RecordCard key={r.id} caseId={caseId} record={r} onChanged={workspace.reload} canWrite={canWrite} />) : <EmptyState icon={BrainCircuit} title="No saved records in this workstream" detail="Complete the form to create a source-bound research record. Each version retains its original inputs and result." />}</div>
      <details className="mt-6 rounded-xl border border-line bg-surface p-4" open={showBiomed} onToggle={(event) => setBiomedToggle({ workstream: workflow.id, open: event.currentTarget.open })}>
        <summary className="cursor-pointer text-sm font-medium text-ink">Experimental BiomedBERT Phase 1 literature probes (META-08)</summary>
        {showBiomed && <div className="mt-4"><BiomedBertExperimentalPanel /></div>}
      </details>
      <p className="mt-5 flex items-center gap-2 text-xs text-ink-3"><Badge tone="warning">Research only</Badge> Approval records a research review. Clinical activation remains unavailable.</p>
    </>}
  </>;
}

export default function ResearchLabPage() {
  const selected = useSelectedCase()!;
  return <LabWorkspace key={selected.id} caseId={selected.id} />;
}
