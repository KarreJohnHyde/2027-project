export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };
export type ResearchKind = "region_annotation" | "annotation_adjudication" | "cohort_definition" | "drift_evaluation" | "experiment_comparison" | "hospital_sandbox" | "hospital_return" | "study_package" | "evidence_snapshot" | "learning_label" | "learning_dataset" | "lesion_track" | "shadow_study" | "shadow_batch" | "shadow_prediction" | "shadow_outcomes" | "disagreement" | "experiment_protocol" | "experiment_run" | "network_protocol" | "network_result" | "dynamic_twin" | "trial_protocol" | "trial_analysis";
export type ResearchRecord = {
  id: string; kind: ResearchKind; title: string; created_by_id: number | null; created_at: string;
  digest: string; parent_ids: string[]; source_versions: Record<string, string>;
  payload: Record<string, JsonValue>; result: Record<string, JsonValue>;
  freshness: "CURRENT" | "STALE"; stale_reasons: string[];
  review: { decision: "APPROVED" | "REJECTED"; decided_by_id: number | null; rationale: string } | null;
  clinical_activation: false;
};
export type ResearchWorkspace = {
  case_id: number;
  sources: { id: number; filename: string; modality: string; active: boolean; sha256: string }[];
  measurements: { id: number; name: string; display_name: string; value: number; unit: string; date: string | null; source_id: number }[];
  corrections: { id: number; finding_id: number; decision: string | null }[];
  nodes: { id: string; kind: string; label: string; source_file_id?: number; details: Record<string, JsonValue> }[];
  conflicts: { id: string; kind: string; node_ids: string[] }[];
  records: ResearchRecord[];
  shadow_studies: Record<string, JsonValue>[];
  networks: Record<string, JsonValue>[];
  jobs: { id: number; status: string; progress: number }[];
  learning_queue: { items: { finding_id: number; source_id: number; label: string; reasons: string[]; priority: number }[]; priority_semantics: string };
  truncated: boolean;
};
export type ImpactPreview = {
  source_id: number; roots: string[]; affected_evidence: { id: string; kind: string; label: string }[];
  affected_products: { id: string; kind: string; title: string }[]; recompute_views: string[];
  precision: string; export_notice: string;
};
