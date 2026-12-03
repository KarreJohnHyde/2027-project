import { Link } from "../lib/router";
import { humanize } from "../lib/format";
import { useAsync } from "../lib/useAsync";
import { api } from "../services/api";
import { useWorkspace } from "../state/workspace";
import { ErrorBlock, LoadingBlock, StatusBadge, Table } from "./ui";

const positiveComparisonSubjects = new Map([
  ["gi_kvasir_v2_classifier", "the Kvasir GI endoscopy classifier"],
  ["bone_fracture_detector", "the bone fracture detector"],
  ["gi_gastrovision_27class_classifier", "the GastroVision Esophagitis class"],
]);

export function SpecialistReportComparisons({ run }: { run: { id: number; case_id: number; model_name: string } }) {
  if (!positiveComparisonSubjects.has(run.model_name)) return null;
  return <section aria-label="Report comparison for this run" className="space-y-2">
    <h3 className="text-xs font-medium text-ink">Reports from this examination</h3>
    <ReportModelComparisons caseId={run.case_id} run={{ id: run.id, modelId: run.model_name }} />
  </section>;
}

export default function ReportModelComparisons({ caseId, run }: { caseId: number; run?: { id: number; modelId: string } }) {
  const revision = useWorkspace((state) => state.evidenceVersion);
  const hasLimitedRun = useWorkspace((state) => state.evidence.jobs.some((job) =>
    job.case_id === caseId && positiveComparisonSubjects.has(job.model_name)));
  const result = useAsync(() => api.getConcordance(caseId), [caseId, revision]);

  const items = (result.data?.items ?? []).filter((item) => !run || (item.model_run_id === run.id && item.model_id === run.modelId));
  const showLimit = run ? positiveComparisonSubjects.has(run.modelId)
    : (result.data && items.length === 0) || hasLimitedRun || items.some((item) => positiveComparisonSubjects.has(item.model_id));
  const subject = run ? positiveComparisonSubjects.get(run.modelId)
    : "the Kvasir GI endoscopy classifier, the bone fracture detector and the GastroVision Esophagitis class";
  const notice = showLimit && <p role="note" className="text-xs leading-5 text-ink-2">
    Report comparison uses only positive model findings from {subject}. Negative findings remain uncorroborated.
    A finding described in the report can be missed by the model without triggering a disagreement flag.
  </p>;
  if (result.error) return <div className="space-y-2">{notice}<ErrorBlock message={result.error} onRetry={result.reload} /></div>;
  if (!result.data || result.loading) return <div className="space-y-2">{notice}<LoadingBlock label="Loading source comparisons" /></div>;
  return <div className="space-y-2">
    {notice}
    {result.data.truncated && <p role="status" className="text-xs text-warning-text">This view contains a limited selection of the case evidence.</p>}
    {items.length === 0 ? <div className="space-y-1 text-xs text-ink-2">
      <p>No comparable report and model output in the available evidence.</p>
      <p>Comparison requires a current patient statement and a matching model label linked to the same examination. Site-specific statements require a model output with matching spatial scope.</p>
      <Link to="/cases" className="text-accent-text hover:underline">Review examination links</Link>
    </div> : <Table headers={["Examination", "Report statement", "Model output", "Comparison"]} dense>
      {items.map((item) => <tr key={[item.report_statement_id, item.model_finding_id, item.model_label].join("-")}>
        <td>#{item.examination_id}</td>
        <td>
          <p>{item.report_entity} · {humanize(item.report_status)}</p>
          <p className="mt-1 text-xs text-ink-2">“{item.report_quote}”</p>
          <Link to={`/documents/verify?case=${caseId}&upload=${item.report_upload_id}${item.report_page ? `&page=${item.report_page}` : ""}`} className="text-xs text-accent-text hover:underline">Report #{item.report_upload_id}{item.report_page ? `, page ${item.report_page}` : ""}</Link>
        </td>
        <td><p>{humanize(item.model_label)}</p><p className="text-xs text-ink-2">{item.model_reading} · {item.score.toFixed(3)}</p>
          <Link to={`/imaging?upload=${item.model_upload_id}`} className="text-xs text-accent-text hover:underline">Image #{item.model_upload_id} · run #{item.model_run_id}</Link></td>
        <td><StatusBadge status={item.is_discordant ? "IDENTITY_REVIEW_REQUIRED" : "CONSISTENT"} label={item.is_discordant ? "Review disagreement" : "Report and model agree"} /></td>
      </tr>)}
    </Table>}
  </div>;
}
