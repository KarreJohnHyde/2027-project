import { useState } from "react";
import { Download, Network } from "lucide-react";
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Metric, PageHeader, SelectInput, StatusBadge, Table, TextInput } from "../components/ui";
import { datasetName, licenceStatusLabel } from "../lib/displayNames";
import { humanize, shortHash } from "../lib/format";
import { Link, useLocation } from "../lib/router";
import { useAsync } from "../lib/useAsync";
import { universalJson } from "../services/universal";
import { downloadJson } from "../lib/downloadJson";
import OrganCaseEvidence from "../components/OrganCaseEvidence";
import { useSelectedCase } from "../state/workspace";
import { ancestry, assetUrl, atlasLookup, chooseTier, loadAtlasIndex, loadManifest, probeAsset } from "../anatomy/data";
import type { AnatomyVariant } from "../anatomy/types";
import { usePreferences } from "../lib/preferences";

type Organ = {
  id: string;
  parent_id?: string | null;
  label: string;
  system_ids: string[];
  synonyms: string[];
  laterality: string | null;
  modalities: string[];
  research_tasks: string[];
  task_coverage: { label: string; state: string; model_ids: string[] }[];
  models: {
    model_id: string; label: string; task: string; targets: string[]; modalities: string[];
    status: string; checkpoint_sha256: string | null; dataset_version: string | null;
    matched_dataset_task_ids: string[]; preprocessing_version: string | null;
  }[];
  datasets: {
    dataset_id: string; task_id: string; title: string; target: string | null; modality: string | null; training_eligible: boolean; license_status: string | null;
  }[];
  references: { structure_id: string; label: string; asset_ids: string[] }[];
  forecast: { prognosis_id: string | null; status: string; candidate_endpoints: string[]; horizon: string | null };
  gaps: string[];
};

type Coverage = {
  schema_version: string;
  systems: { id: string; label: string }[];
  summary: {
    structures: number; with_model: number | null; with_dataset: number | null; with_reference: number | null;
    without_model: number | null; atlas_terms: number | null; atlas_terms_without_profile: number | null;
  };
  items: Organ[];
  source_gaps: string[];
  unmapped: { model_ids: string[]; dataset_task_ids: string[]; dataset_ids: string[] };
};

function ReferenceViewerLink({ reference }: { reference: Organ["references"][number] }) {
  const detail = usePreferences(state => state.detail);
  const link = useAsync(async () => {
    if (!reference.asset_ids.length) return null;
    const manifest = await loadManifest();
    const params = new URLSearchParams({ layer: "reference" });
    let paths: string[];
    let variant: AnatomyVariant | undefined;
    if (reference.structure_id.startsWith("asset:") && reference.asset_ids.includes(reference.structure_id)) {
      variant = manifest.variants[reference.structure_id.slice(6)];
      if (!variant?.available || variant.kind !== "STANDALONE_ASSET") return null;
      const tier = chooseTier(variant, detail);
      const path = variant.tiers?.[tier]?.url;
      if (!path) return null;
      paths = [path];
      params.set("tier", tier);
    } else if (reference.structure_id.startsWith("atlas:")) {
      const atlas = await loadAtlasIndex();
      const lookup = atlasLookup(atlas);
      const node = lookup.byId.get(reference.structure_id.slice(6));
      if (node?.kind !== "structure" || !node.meshes.length) return null;
      const chain = new Set(ancestry(lookup, node).map(item => item.id));
      variant = Object.values(manifest.variants).find(item => item.available && item.kind === "ATLAS_REFERENCE"
        && item.atlas?.groups.some(id => chain.has(id))
        && item.atlas.chunks.some(id => reference.asset_ids.includes(`chunk:${id}`)));
      if (!variant?.atlas) return null;
      const expectedChunks = variant.atlas.chunks;
      const chunks = atlas.chunks.filter(chunk => expectedChunks.includes(chunk.id));
      if (chunks.length !== expectedChunks.length) return null;
      paths = chunks.map(chunk => chunk[detail === "preview" ? "economy" : "standard"].url);
      params.set("structure", node.id);
    } else {
      return null;
    }
    const { system_id: systemId, id: variantId } = variant;
    if (!manifest.systems.some(system => !system.hybrid && system.id === systemId && system.variants.includes(variantId))) return null;
    const urls = paths.map(path => new URL(assetUrl(path), window.location.href));
    if (!urls.length || urls.some(url => url.origin !== window.location.origin)) return null;
    if (!(await Promise.all(urls.map(url => probeAsset(url.href)))).every(Boolean)) return null;
    params.set("system", systemId);
    params.set("variant", variantId);
    return `/anatomy-studio?${params}`;
  }, [reference, detail]);
  return link.data ? <Link className="inline-block text-accent-text underline" to={link.data}
    aria-label={`Open ${reference.label} in Anatomy Studio`}>Open in Anatomy Studio</Link> : null;
}

function OrganDetail({ organ, profiles }: { organ: Organ; profiles: Organ[] }) {
  const selectedCase = useSelectedCase();
  const parent = profiles.find(profile => profile.id === organ.parent_id);
  const children = profiles.filter(profile => profile.parent_id === organ.id);
  const modelsMissing = organ.gaps.includes("MODEL_REGISTRY_UNAVAILABLE");
  const dataMissing = organ.gaps.includes("DATASET_TASK_AUDIT_UNAVAILABLE");
  const atlasMissing = ["STRUCTURE_HIERARCHY_UNAVAILABLE", "ATLAS_TERMINOLOGY_UNAVAILABLE", "REFERENCE_ASSET_MANIFEST_UNAVAILABLE"].some(gap => organ.gaps.includes(gap));
  return <div className="min-w-0 space-y-4">
    <Card title={organ.label} eyebrow="Structure detail" actions={organ.laterality && <Badge>{humanize(organ.laterality)}</Badge>}>
      {parent && <p className="mb-2 text-xs text-ink-2">Parent structure · <Link className="text-accent-text underline" to={`/research/organ-coverage?organ=${encodeURIComponent(parent.id)}`}>{parent.label}</Link></p>}
      {children.length > 0 && <details className="mb-3 text-xs"><summary className="cursor-pointer">Substructure profiles ({children.length})</summary>
        <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1">{children.map(child => <li key={child.id}>
          <Link className="text-accent-text underline" to={`/research/organ-coverage?organ=${encodeURIComponent(child.id)}`}>{child.label}</Link>
        </li>)}</ul></details>}
      {organ.task_coverage.length ? <Table dense headers={["Research task", "Model linkage"]}>
        {organ.task_coverage.map(task => <tr key={task.label}><td>{task.label}</td>
          <td>{modelsMissing ? "Registry unavailable" : task.state === "MODEL_TARGET_LINKED" ? task.model_ids.join(", ") : humanize(task.state)}</td></tr>)}
      </Table> : <p className="text-sm">Research task awaiting definition.</p>}
      <p className="mt-2 text-xs text-ink-2">Candidate inputs · {organ.modalities.join(", ") || "Awaiting specification"}</p>
      {organ.gaps.length > 0 && <div className="mt-3 border-t border-line pt-3">
        <h3 className="text-xs font-medium">Open evidence gaps</h3>
        <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-ink-2">{organ.gaps.map(gap => <li key={gap}>{humanize(gap)}</li>)}</ul>
      </div>}
    </Card>
    {selectedCase && <OrganCaseEvidence key={`${selectedCase.id}/${organ.id}`} organId={organ.id} caseId={selectedCase.id} caseLabel={selectedCase.pseudonymous_id} />}
    <Card title={`Registered models (${modelsMissing ? "unknown" : organ.models.length})`}>
      {organ.models.length ? <ul className="divide-y divide-line">{organ.models.map(model =>
        <li key={model.model_id} className="space-y-1 py-2 first:pt-0 last:pb-0">
          <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-sm font-medium">{model.label}</span><StatusBadge status={model.status} /></div>
          <p className="text-xs text-ink-2">{humanize(model.task)} · {model.modalities.join(", ") || "Input unspecified"}</p>
          {model.targets.length > 0 && <p className="text-xs text-ink-2">Mapped targets · {model.targets.join(", ")}</p>}
          <p className="break-words text-xs text-ink-3">Dataset version · {model.dataset_version || "Unrecorded"} · Checkpoint · <code title={model.checkpoint_sha256 ?? undefined}>{shortHash(model.checkpoint_sha256)}</code></p>
          <p className="text-xs text-ink-2">Matching dataset tasks · {dataMissing ? "Dataset audit unavailable" : model.matched_dataset_task_ids.join(", ") || "No verified version match"}</p>
          <Link to={`/validation?view=targets&model=${encodeURIComponent(model.model_id)}`} className="text-xs text-accent-text underline">View evaluation evidence</Link>
        </li>)}</ul> : <p className="text-xs text-ink-2">{modelsMissing ? "Model registry unavailable." : "No specialist model is linked to this structure."}</p>}
    </Card>
    <Card title={`Dataset tasks (${dataMissing ? "unknown" : organ.datasets.length})`}>
      {organ.datasets.length ? <Table dense headers={["Dataset and task", "Input", "Licence", "Registry training eligibility"]}>
        {organ.datasets.map(dataset => <tr key={`${dataset.dataset_id}/${dataset.task_id}`}>
          <td><Link to={`/datasets?${new URLSearchParams({ dataset: dataset.dataset_id, task: dataset.task_id })}`} className="text-accent-text underline">{dataset.title || datasetName(dataset.dataset_id)}</Link>
            <span className="block text-xs text-ink-2">{dataset.target || dataset.task_id}</span></td>
          <td>{dataset.modality || "Unspecified"}</td><td>{licenceStatusLabel(dataset.license_status)}</td><td>{dataset.training_eligible ? "Eligible in task audit" : "Ineligible in task audit"}</td>
        </tr>)}
      </Table> : <p className="text-xs text-ink-2">{dataMissing ? "Dataset audit unavailable." : "No audited dataset task is linked."}</p>}
    </Card>
    <Card title="Forecast eligibility" actions={<StatusBadge status={organ.forecast.status} />}>
      <p className="text-xs text-ink-2">{organ.forecast.candidate_endpoints.length ? `Candidate outcomes · ${organ.forecast.candidate_endpoints.join(", ")}` : "No prospective endpoint is registered for this structure."}</p>
      {organ.forecast.horizon && <p className="mt-1 text-xs">Horizon · {organ.forecast.horizon}</p>}
      {organ.forecast.prognosis_id && <Link to={`/prognosis-studio?organ=${encodeURIComponent(organ.forecast.prognosis_id)}`} className="mt-2 inline-block text-xs text-accent-text underline">Open Prognosis Studio</Link>}
    </Card>
    <Card title={`Reference anatomy (${atlasMissing ? "unknown" : organ.references.length})`}>
      {organ.references.length ? <ul className="space-y-2 text-xs">{organ.references.map(ref => <li key={ref.structure_id}>
        <strong>{ref.label}</strong><span className="block break-words text-ink-2">{ref.structure_id} · {ref.asset_ids.length} linked assets</span>
        <ReferenceViewerLink reference={ref} />
      </li>)}</ul> : <p className="text-xs text-ink-2">{atlasMissing ? "Reference hierarchy unavailable." : "No reference structure or asset is linked."}</p>}
    </Card>
  </div>;
}

export default function OrganCoveragePage() {
  const { search } = useLocation();
  return <CoverageBrowser key={search.toString()} initialSystem={search.get("system") ?? ""} initialOrgan={search.get("organ") ?? ""} />;
}

function CoverageBrowser({ initialSystem, initialOrgan }: { initialSystem: string; initialOrgan: string }) {
  const [query, setQuery] = useState("");
  const [system, setSystem] = useState(initialSystem);
  const [filter, setFilter] = useState("");
  const [selectedId, setSelectedId] = useState(initialOrgan);
  const coverage = useAsync(signal => universalJson<Coverage>("/universal/structures/coverage", { signal }), []);
  const data = coverage.data;
  const modelsMissing = data?.source_gaps.includes("MODEL_REGISTRY_UNAVAILABLE");
  const dataMissing = data?.source_gaps.includes("DATASET_TASK_AUDIT_UNAVAILABLE");
  const activeFilter = (filter === "missingData" ? dataMissing : modelsMissing) ? "" : filter;
  const needle = query.trim().toLowerCase();
  const visible = data?.items.filter(organ =>
    (!system || organ.system_ids.includes(system)) &&
    (!activeFilter || (activeFilter === "model" ? organ.models.length > 0 : activeFilter === "missingModel" ? !organ.models.length : !organ.datasets.length)) &&
    (!needle || [organ.label, organ.id, ...organ.synonyms, ...organ.research_tasks, ...organ.modalities,
      ...organ.models.map(model => model.model_id), ...organ.datasets.flatMap(dataset => [dataset.dataset_id, dataset.task_id]),
      ...organ.references.map(reference => reference.structure_id)].some(value => value.toLowerCase().includes(needle))),
  ) ?? [];
  const selected = selectedId ? visible.find(item => item.id === selectedId) : visible[0];

  return <>
    <PageHeader eyebrow="Research registry" title="Organ coverage"
      description="Trace each anatomical structure to its registered models, dataset tasks, reference geometry and missing evidence."
      actions={<Button icon={Download} disabled={!data} onClick={() => data && downloadJson(data, "medtwin-organ-coverage.json")}>Export full catalogue</Button>} />
    {coverage.error && <ErrorBlock message={coverage.error} onRetry={coverage.reload} />}
    {coverage.loading && <LoadingBlock label="Loading organ coverage" />}
    {data && <div className="space-y-4">
      {data.source_gaps.length > 0 && <ErrorBlock message={`Some coverage sources are unavailable. ${data.source_gaps.map(humanize).join(" · ")}`} onRetry={coverage.reload} />}
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Metric label="Curated structure profiles" value={data.summary.structures} />
        <Metric label="With a registered model" value={data.summary.with_model ?? "Unknown"} />
        <Metric label="With a dataset task" value={data.summary.with_dataset ?? "Unknown"} />
        <Metric label="Without a linked model" value={data.summary.without_model ?? "Unknown"} />
      </div>
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(16rem,1fr)_minmax(0,2fr)]">
        <Card title="Find a structure">
          <div className="space-y-2">
            <TextInput type="search" aria-label="Search coverage" placeholder="Organ, task, input or registry ID" value={query} onChange={event => { setSelectedId(""); setQuery(event.target.value); }} />
            <SelectInput aria-label="Body system" value={system} onChange={event => { setSelectedId(""); setSystem(event.target.value); }}>
              <option value="">All body systems</option>{data.systems.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
            </SelectInput>
            <SelectInput aria-label="Coverage filter" value={activeFilter} onChange={event => { setSelectedId(""); setFilter(event.target.value); }}>
              <option value="">All coverage states</option><option value="model" disabled={modelsMissing}>With a registered model</option><option value="missingModel" disabled={modelsMissing}>Missing model link</option><option value="missingData" disabled={dataMissing}>Missing dataset link</option>
            </SelectInput>
          </div>
          <p className="mb-1 mt-3 text-xs text-ink-3" aria-live="polite">{visible.length} of {data.summary.structures} structures</p>
          <div className="max-h-96 overflow-y-auto">
            {visible.map(item => <button key={item.id} type="button" aria-pressed={selected?.id === item.id} onClick={() => setSelectedId(item.id)}
              className={`block w-full border-b border-line px-2 py-2 text-left text-sm ${selected?.id === item.id ? "bg-accent-soft font-medium text-accent-text" : "hover:bg-surface-2"}`}>
              {item.label}<span className="block text-xs font-normal text-ink-2">{modelsMissing ? "Models unknown" : `${item.models.length} models`} · {dataMissing ? "Datasets unknown" : `${item.datasets.length} dataset tasks`}</span>
            </button>)}
          </div>
        </Card>
        {selected ? <OrganDetail organ={selected} profiles={data.items} /> : <EmptyState icon={Network} title={selectedId ? "Requested profile unavailable" : "No matching structures"} detail="Choose a listed profile or change a search filter." />}
      </div>
      {Object.values(data.unmapped).some(ids => ids.length > 0) && <details className="rounded-xl border border-line bg-surface p-4 text-sm">
        <summary className="font-medium">Registry records without a structure link</summary>
        {!modelsMissing && <p className="mt-3 text-xs text-ink-2">Models ({data.unmapped.model_ids.length}) · {data.unmapped.model_ids.join(", ") || "None"}</p>}
        {!dataMissing && <><p className="mt-2 text-xs text-ink-2">Dataset tasks ({data.unmapped.dataset_task_ids.length}) · {data.unmapped.dataset_task_ids.join(", ") || "None"}</p>
        <div className="mt-2 text-xs text-ink-2">Datasets ({data.unmapped.dataset_ids.length})
          <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1">{data.unmapped.dataset_ids.map(id => <li key={id}>
            <Link className="text-accent-text underline" to={`/datasets?${new URLSearchParams({ dataset: id })}`}>{id}</Link>
          </li>)}</ul></div></>}
        {data.summary.atlas_terms != null && <p className="mt-2 text-xs text-ink-2">{data.summary.atlas_terms_without_profile} of {data.summary.atlas_terms} atlas terms have no curated profile. The full catalogue export lists their identifiers.</p>}
      </details>}
    </div>}
  </>;
}
