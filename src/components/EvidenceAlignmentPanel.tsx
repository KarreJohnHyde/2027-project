import { Card, EmptyState, ErrorBlock, LoadingBlock, StatusBadge } from "./ui";
import ConfidenceSemantics from "./ConfidenceSemantics";
import { confidenceFromAlignmentItem } from "../lib/confidenceSemantics";
import { universalJson } from "../services/universal";
import { humanize } from "../lib/format";
import { useAsync } from "../lib/useAsync";

/** META-05 deterministic evidence alignment (GET /cases/{id}/evidence-alignment): per finding, which independent
 * lineages agree or conflict, what was excluded and why. It never combines scores; learned fusion is declined until a
 * matched-patient fusion model has an independent evaluation. */
type Item = { source_id: string; modality: string; output_type: string; model_id: string | null; checkpoint: string | null;
  confidence: number | null; confidence_semantics: string; calibration_version: string | null; evaluation_status: string };
type Alignment = {
  status: string; reasons: string[]; modalities_present?: string[]; independent_lineages?: number;
  lineages?: Array<{ root_source_id: string; assertion: string; items: Item[] }>;
  conflicts?: { present_lineages: string[]; absent_lineages: string[] } | null;
  excluded?: Array<{ source_id: string; reasons: string[] }>; uncalibrated_confidences?: number;
  combined_probability: null; notice?: string; learned_fusion?: { status: string; reasons: string[] };
};
type Response = { case_id: number; method: string; alignments: Record<string, Alignment>; stored: boolean };

export default function EvidenceAlignmentPanel({ caseId, caseModalities, version }: { caseId: number; caseModalities: string[]; version: number }) {
  const result = useAsync(() => universalJson<Response>(`/cases/${caseId}/evidence-alignment`), [caseId, version]);
  // A response for a previously selected case is never shown after a switch.
  const data = result.data?.case_id === caseId ? result.data : null;
  const labels = data ? Object.keys(data.alignments).sort() : [];
  return (
    <Card title="Evidence alignment across modalities" eyebrow="Deterministic alignment · not learned fusion · nothing stored">
      <p className="text-xs leading-5 text-ink-2">For each finding, sources that derive from one another count as one lineage. Agreement between lineages is reported, never averaged into a combined probability. Learned multimodal fusion stays declined until a matched-patient fusion model has an independent evaluation.</p>
      <div className="mt-3 space-y-3">
        {result.error && <ErrorBlock message="Evidence alignment could not be loaded." onRetry={result.reload} />}
        {!data && !result.error && <LoadingBlock label="Aligning case evidence" />}
        {data && labels.length === 0 && <EmptyState title="No findings to align" detail="Process an upload or a report to create findings; each one is then aligned across its sources." />}
        {data && labels.map((label) => {
          const alignment = data.alignments[label];
          const present = alignment.modalities_present ?? [];
          const missing = caseModalities.filter((modality) => !present.includes(modality));
          return (
            <section key={label} aria-label={`Alignment for ${label}`} className="rounded-lg border border-line p-3" data-testid="alignment">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">{label}</h3>
                <StatusBadge status={alignment.status} />
              </div>
              <p className="mt-1 text-xs text-ink-2">
                {alignment.independent_lineages ?? 0} independent lineage(s) · present in {present.length ? present.map(humanize).join(", ") : "no modality"}
                {missing.length > 0 && <> · no eligible evidence from {missing.map(humanize).join(", ")}</>}
                {" · "}combined probability: none computed
              </p>
              {alignment.reasons.length > 0 && <p className="mt-1 text-xs text-ink-2">Refused: {alignment.reasons.map(humanize).join("; ")}</p>}
              {alignment.conflicts && <p className="mt-1 text-xs text-critical-text">Conflict: {alignment.conflicts.present_lineages.length} lineage(s) state present, {alignment.conflicts.absent_lineages.length} state absent.</p>}
              {(alignment.lineages ?? []).map((lineage) => (
                <div key={lineage.root_source_id} className="mt-2 border-t border-line pt-2">
                  <p className="text-2xs text-ink-3">Lineage {lineage.root_source_id} · states {humanize(lineage.assertion)}</p>
                  {lineage.items.map((item) => (
                    <div key={item.source_id} className="mt-1.5 grid gap-1 sm:grid-cols-[12rem_minmax(0,1fr)]">
                      <p className="text-xs text-ink">{humanize(item.modality)} · {humanize(item.output_type)}<span className="block text-2xs text-ink-3">{item.source_id}</span></p>
                      <ConfidenceSemantics view={confidenceFromAlignmentItem(item)} />
                    </div>
                  ))}
                </div>
              ))}
              {(alignment.excluded ?? []).length > 0 && (
                <ul className="mt-2 space-y-0.5 border-t border-line pt-2 text-xs text-ink-2">
                  {(alignment.excluded ?? []).map((entry, index) => <li key={`${entry.source_id}-${index}`}>Excluded {entry.source_id}: {entry.reasons.map(humanize).join("; ")}</li>)}
                </ul>
              )}
              {alignment.learned_fusion && <p className="mt-2 text-2xs text-ink-3">Learned fusion: {humanize(alignment.learned_fusion.status)}{alignment.learned_fusion.reasons.length ? ` (${alignment.learned_fusion.reasons.map(humanize).join("; ")})` : ""}</p>}
            </section>
          );
        })}
      </div>
    </Card>
  );
}
