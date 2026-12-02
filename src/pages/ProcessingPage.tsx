import ProcessingDiagnostics from "../components/ProcessingDiagnostics";
import { PageHeader } from "../components/ui";
import { useSelectedCase } from "../state/workspace";

export default function ProcessingPage() {
  const selected = useSelectedCase()!;
  return <><PageHeader eyebrow="Case processing" title="Processing diagnostics" description="Inspect persisted job state, bounded timing history, cancellation and explicit retries for this case." /><ProcessingDiagnostics key={selected.id} caseId={selected.id} /></>;
}
