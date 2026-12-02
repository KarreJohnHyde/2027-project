import { RefreshCw } from "lucide-react";
import { api, type FusionPilotArm, type FusionPilotComparison } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { formatNumber } from "../lib/format";
import { Badge, Button, Card, ErrorBlock, KeyValue, LoadingBlock, StatusBadge, Table, Unavailable } from "./ui";

const ARM_LABELS: Array<[string, string, string]> = [
  ["A_image_only", "Arm A · Image only", "ResNet feature probe on lesion image"],
  ["B_metadata_only", "Arm B · Metadata only", "Clinical demographics & lesion metadata"],
  ["C_early_concat", "Arm C · Early concat", "Joint image + metadata concatenation"],
  ["D_late_weighted", "Arm D · Late weighted", "Validation-weighted probability blend"],
  ["E_stacked", "Arm E · Stacked meta", "Calibrated out-of-fold meta-learner"],
  ["F_masked_gated", "Arm F · Masked gated", "Modality-dropout gated image + lab fusion"],
];

const KEY_COMPARISONS: Array<[string, string]> = [
  ["C_early_concat_minus_A_image_only", "Early concat vs Image only"],
  ["D_late_weighted_minus_A_image_only", "Late weighted vs Image only"],
  ["E_stacked_minus_A_image_only", "Stacked meta vs Image only"],
  ["F_masked_gated_minus_A_image_only", "Masked gated vs Image only"],
];

function formatCi(comparison: FusionPilotComparison): string {
  const [low, high] = comparison.ci95;
  return `${comparison.delta_macro_f1 >= 0 ? "+" : ""}${formatNumber(comparison.delta_macro_f1, 3)} [${formatNumber(low, 3)}, ${formatNumber(high, 3)}]`;
}

export default function FusionStackingPilotPanel() {
  const pilot = useAsync(() => api.getFusionPilot(), []);
  const data = pilot.data;

  const armRows = ARM_LABELS.flatMap(([key, label, note]) => {
    const arm: FusionPilotArm | undefined = data?.arms?.[key];
    return arm ? [{ key, label, note, arm }] : [];
  });

  const comparisonRows = KEY_COMPARISONS.flatMap(([key, label]) => {
    const comparison = data?.paired?.[key];
    return comparison ? [{ key, label, comparison }] : [];
  });

  return (
    <Card
      title="Paired fusion & stacking pilot (PAD-UFES-20 · META-02)"
      eyebrow="6-arm dermatology image + metadata benchmark · Internal holdout"
      actions={
        <>
          {data && <StatusBadge status={data.status} wrap />}
          {data && (
            <Badge tone={data.protocol_verified ? "good" : "warning"}>
              {data.protocol_verified ? "Protocol SHA-256 verified" : "Protocol check failed"}
            </Badge>
          )}
          <Button size="sm" icon={RefreshCw} loading={pilot.loading} onClick={pilot.reload}>
            Refresh pilot
          </Button>
        </>
      }
    >
      {pilot.loading && !data ? (
        <LoadingBlock label="Loading paired fusion and stacking benchmark" />
      ) : pilot.error ? (
        <ErrorBlock message={pilot.error} onRetry={pilot.reload} />
      ) : !data ? null : data.status !== "AVAILABLE" ? (
        <Unavailable
          compact
          code={data.status}
          reason={data.reason ?? "Paired fusion pilot result is unavailable or failed integrity verification."}
        />
      ) : (
        <div className="space-y-4">
          <KeyValue
            columns={2}
            items={[
              { label: "Protocol ID", value: <code>{data.protocol_id ?? "padufes-fusion-pilot-v1"}</code> },
              {
                label: "Split counts (train / cal / val / test)",
                value: data.split_counts
                  ? `${data.split_counts.train ?? "?"} / ${data.split_counts.cal ?? "?"} / ${data.split_counts.val ?? "?"} / ${data.split_counts.test ?? "?"}`
                  : "Not recorded",
              },
              { label: "Held-out test patients", value: data.test_patients ?? "—" },
              {
                label: "Scope & promotion",
                value: data.scope ?? "EXPLORATORY_INTERNAL_HOLDOUT_NOT_CLINICAL_VALIDATION",
              },
            ]}
          />

          <div className="overflow-x-auto">
            <Table headers={["Fusion arm", "Macro-F1", "Macro-AUROC", "ECE", "LAC coverage / set size", "No-metadata fallback"]} dense>
              {armRows.map(({ key, label, note, arm }) => (
                <tr key={key}>
                  <td>
                    <span className="font-medium text-ink">{label}</span>
                    <span className="mt-0.5 block text-2xs text-ink-3">{note}</span>
                  </td>
                  <td className="tabular font-medium text-ink">{formatNumber(arm.test.macro_f1, 4)}</td>
                  <td className="tabular text-ink-2">{formatNumber(arm.test.macro_auroc_ovr, 4)}</td>
                  <td className="tabular text-ink-2">{formatNumber(arm.test.ece, 4)}</td>
                  <td className="tabular text-xs text-ink-2">
                    {arm.conformal_lac
                      ? `${formatNumber(arm.conformal_lac.test_marginal_coverage * 100, 1)}% (${formatNumber(arm.conformal_lac.mean_set_size, 2)} cls)`
                      : "—"}
                  </td>
                  <td className="tabular text-xs text-ink-2">
                    {arm.test_metadata_missing
                      ? `F1 ${formatNumber(arm.test_metadata_missing.macro_f1, 4)}`
                      : "N/A"}
                  </td>
                </tr>
              ))}
            </Table>
          </div>

          {comparisonRows.length > 0 && (
            <div className="rounded-lg border border-line bg-surface-2 p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-medium text-ink">Paired patient-bootstrap 95% CI vs image-only baseline (2,000 resamples)</p>
                <Badge tone="neutral">No CI excludes zero — difference not statistically established</Badge>
              </div>
              <div className="grid gap-2 md:grid-cols-2">
                {comparisonRows.map(({ key, label, comparison }) => (
                  <div key={key} className="flex items-center justify-between rounded-md border border-line bg-surface px-3 py-2 text-xs">
                    <span className="text-ink-2">{label}</span>
                    <span className="tabular font-medium text-ink">{formatCi(comparison)}</span>
                  </div>
                ))}
              </div>
              {data.F_seed_stability && (
                <p className="mt-2 text-2xs text-ink-3">
                  Arm F 5-seed test macro-F1 range: {formatNumber(data.F_seed_stability.test_macro_f1_min, 4)} to{" "}
                  {formatNumber(data.F_seed_stability.test_macro_f1_max, 4)}. Exploratory internal holdout only; not externally or clinically validated.
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
