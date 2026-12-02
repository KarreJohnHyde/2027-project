import { useState } from "react";
import { api, type CompatibilityContract, type ResearchRun, type UploadedFile } from "../services/api";
import { useSelectedCase } from "../state/workspace";
import { errorMessage, humanize } from "../lib/format";
import { Button, ErrorBlock, SelectInput } from "./ui";
import { ResultView } from "./ResearchModelPanel";

function Form({ adapterId, caseId }: { adapterId: string; caseId?: string | number }) {
  const [contract, setContract] = useState<CompatibilityContract | null>(null);
  const [uploads, setUploads] = useState<UploadedFile[]>([]);
  const [routeIndex, setRouteIndex] = useState(""), [uploadId, setUploadId] = useState("");
  const [attested, setAttested] = useState(false), [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null), [result, setResult] = useState<ResearchRun | null>(null);
  async function open() {
    setBusy(true); setError(null);
    try {
      const [spec, files] = await Promise.all([api.getCompatibilityContract(adapterId), caseId ? api.getCaseUploads(caseId) : Promise.resolve([])]);
      setContract(spec); setUploads(files.filter(f => f.modality === "IMAGE" && f.is_associated && !f.withdrawn_at && !f.superseded_by_file_id));
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  async function run() {
    const route = contract?.routes[Number(routeIndex)];
    if (!route || !uploadId || !attested) return;
    setBusy(true); setError(null); setResult(null);
    try { setResult(await api.runCompatibilityModel(uploadId, { model_id: adapterId, provider_id: route.provider_id, declared_input_type: route.declared_input_type, task: route.task, attest_source_input: true })); }
    catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  const route = routeIndex !== "" ? contract?.routes[Number(routeIndex)] : undefined;
  return <div className="mt-3 rounded-lg border border-line p-3 text-xs">
    <Button size="sm" loading={busy} onClick={() => void open()}>Open specialist dispatcher</Button>
    {contract && <div className="mt-3 space-y-3"><p>{contract.notice}</p>
      <label className="block">Source contract and task<SelectInput aria-label="Compatibility source contract and task" disabled={busy} value={routeIndex} onChange={e => { setRouteIndex(e.target.value); setAttested(false); setResult(null); }}><option value="">Choose the source and provider</option>{contract.routes.map((r, i) => <option key={r.provider_id} value={i}>{humanize(r.declared_input_type)} / {humanize(r.task)} / {r.display_name}</option>)}</SelectInput></label>
      {route && <><p>Actual provider: <strong>{route.display_name}</strong>. Its full modality, geometry and applicability checks remain required.</p><p>Required source: {route.input_contract}.</p></>}
      {caseId ? <label className="block">Active source upload<SelectInput aria-label="Compatibility source upload" disabled={busy} value={uploadId} onChange={e => { setUploadId(e.target.value); setAttested(false); setResult(null); }}><option value="">Choose a source in the selected case</option>{uploads.map(f => <option key={f.id} value={f.id}>{f.filename}</option>)}</SelectInput></label> : <p>Select a case to run a source through this dispatcher.</p>}
      <label className="flex gap-2"><input type="checkbox" disabled={busy || !route || !uploadId} checked={attested} onChange={e => { setAttested(e.target.checked); setResult(null); }} />I checked the source against the selected provider's complete input contract.</label>
      <Button size="sm" disabled={busy || !route || !uploadId || !attested} onClick={() => void run()}>Run selected specialist</Button>
      {result && <ResultView run={result} />}</div>}
    {error && <ErrorBlock message={error} />}
  </div>;
}

export default function ModelCompatibilityForm({ adapterId }: { adapterId: string }) {
  const selected = useSelectedCase();
  return <Form key={`${adapterId}-${selected?.id}`} adapterId={adapterId} caseId={selected?.id} />;
}
