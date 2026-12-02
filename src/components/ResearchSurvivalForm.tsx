import { useState } from "react";
import { api, type SurvivalContract, type SurvivalResult } from "../services/api";
import { errorMessage, humanize } from "../lib/format";
import { Button, ErrorBlock, SelectInput, Table, TextInput } from "./ui";

export default function ResearchSurvivalForm({ modelId }: { modelId: string }) {
  const [contract, setContract] = useState<SurvivalContract | null>(null);
  const [result, setResult] = useState<SurvivalResult | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [confirmed, setConfirmed] = useState(false), [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function open() {
    setBusy(true); setError(null); setResult(null);
    try { setContract(await api.getSurvivalContract(modelId)); } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  async function run() {
    setBusy(true); setError(null); setResult(null);
    try {
      if (!contract || contract.fields.some(f => values[f.name] === undefined || values[f.name].trim() === "")) throw new Error("Enter every required source-cohort value.");
      setResult(await api.runSurvivalModel(modelId, Object.fromEntries(Object.entries(values).map(([key, v]) => [key, Number(v)])), confirmed));
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  return <div className="mt-3 rounded-lg border border-line p-3 text-xs"><Button size="sm" loading={busy} onClick={() => void open()}>Open survival research inputs</Button>
    {contract && <div className="mt-3 space-y-3"><p className="font-medium">{contract.display_name}</p><p className="text-ink-2">Source population: {contract.population}</p><p className="text-ink-3">{contract.source_units} <a href={contract.source} target="_blank" rel="noreferrer" className="underline">Source data dictionary</a></p>
    {!contract.runnable ? <p role="status" className="text-warning-text">This model did not outperform its population baseline on the declared held-out Brier metric. New-value prediction remains blocked.</p> : <>
      <div className="grid gap-3 sm:grid-cols-2">{contract.fields.map(f => <label key={f.name} className="text-ink-2">{humanize(f.name)}{f.allowed_values ? <SelectInput aria-label={`Survival ${f.name}`} disabled={busy} value={values[f.name] ?? ""} onChange={e => { setResult(null); setValues(v => ({ ...v, [f.name]: e.target.value })); }}><option value="">Choose source code</option>{f.allowed_values.map(n => <option key={n}>{n}</option>)}</SelectInput> : <TextInput aria-label={`Survival ${f.name}`} disabled={busy} type="number" step="any" min={f.minimum} max={f.maximum} placeholder={`${f.minimum.toPrecision(4)} to ${f.maximum.toPrecision(4)}`} value={values[f.name] ?? ""} onChange={e => { setResult(null); setValues(v => ({ ...v, [f.name]: e.target.value })); }} />}</label>)}</div>
      <label className="flex gap-2"><input type="checkbox" disabled={busy} checked={confirmed} onChange={e => { setConfirmed(e.target.checked); setResult(null); }} />I reviewed the source population and units for this research input.</label>
      <Button size="sm" loading={busy} disabled={!confirmed} onClick={() => void run()}>Compute frozen research survival estimates</Button>
    </>}
    {result && <div role="region" aria-label="Research survival estimates"><Table headers={["Horizon", "Survival estimate", "Event estimate"]} dense>{result.estimates.map(r => <tr key={r.horizon_days}><td>{r.horizon_days} days</td><td>{(r.survival_probability * 100).toFixed(2)}%</td><td>{(r.event_probability * 100).toFixed(2)}%</td></tr>)}</Table><p className="mt-2 text-ink-3">{result.notice} Individual uncertainty intervals are unavailable. These values are not stored as patient evidence.</p></div>}
    <p className="text-ink-3">Research only. This does not predict future images, anatomy or treatment effects.</p></div>}
    {error && <div className="mt-2"><ErrorBlock message={error} /></div>}
  </div>;
}
