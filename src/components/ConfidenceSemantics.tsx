import { StatusBadge } from "./ui";
import { humanize } from "../lib/format";
import { scoreMeaning, type ConfidenceView } from "../lib/confidenceSemantics";

/** Shows what a model's number means; see lib/confidenceSemantics for how a view is built. */
export default function ConfidenceSemantics({ view, compact = false }: { view: ConfidenceView; compact?: boolean }) {
  const meaning = scoreMeaning(view);
  const showScore = view.score !== null && view.kind !== "NONE";
  return (
    <div className="min-w-0 text-xs text-ink-2" data-testid="confidence-semantics">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-medium text-ink">{meaning.label}{showScore && <span className="tabular ml-1">{view.score!.toFixed(3)}</span>}</span>
        {view.kind === "NONE"
          ? <StatusBadge status="NOT_APPLICABLE" label="Calibration not applicable" />
          : <StatusBadge status={view.calibration.status === "APPLIED" ? "CALIBRATED" : "UNCALIBRATED"} label={view.calibration.status === "APPLIED" ? "Calibration applied" : "Calibration unavailable"} />}
      </div>
      {!compact && <p className="mt-1 leading-5">{meaning.text}</p>}
      {view.calibration.status === "APPLIED" && view.calibration.calibrated != null && (
        <p className="tabular mt-1">Calibrated probability {view.calibration.calibrated.toFixed(3)}{view.calibration.label ? ` for ${view.calibration.label}` : ""}{view.calibration.version ? ` · artifact ${view.calibration.version}` : ""} (shown beside the stored score, which is unchanged)</p>
      )}
      {!compact && view.calibration.status !== "APPLIED" && view.calibration.reason && <p className="mt-1">Calibration: {humanize(view.calibration.reason)}</p>}
      {!compact && view.abstention && (view.abstention.decision || view.abstention.reason) && (
        <p className="mt-1">Selective prediction: {humanize(view.abstention.decision ?? view.abstention.status)}{view.abstention.reason ? ` (${humanize(view.abstention.reason)})` : ""}</p>
      )}
      {!compact && (view.modelId || view.checkpoint || view.evaluation) && (
        <p className="mt-1 text-ink-3">{[view.modelId, view.checkpoint ? `checkpoint ${view.checkpoint.slice(0, 12)}…` : null, view.evaluation ? humanize(view.evaluation) : null].filter(Boolean).join(" · ")}</p>
      )}
    </div>
  );
}
