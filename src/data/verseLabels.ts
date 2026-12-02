/** Numbering in the publisher's restructured VerSe 2019/2020 releases. */
export const verseLabelSource = "https://github.com/anjany/verse/blob/02b292b86021a8873043124982f5f58da9ba1cb8/README.md#data";
export const verseModelId = "ct_totalsegmentator_v2";

type SourceLabel = { sourceId: number; anatomy: string; annotated: boolean };
type MappingState = "SOURCE_UNANNOTATED" | "MODEL_UNAVAILABLE" | "EXACT_LABEL_MATCH" | "NO_MATCHING_OUTPUT";

function sequence(prefix: string, count: number, firstId: number): SourceLabel[] {
  return Array.from({ length: count }, (_, index) => ({
    sourceId: firstId + index, anatomy: prefix + (index + 1), annotated: true,
  }));
}

const sourceLabels: SourceLabel[] = [
  ...sequence("C", 7, 1), ...sequence("T", 12, 8), ...sequence("L", 6, 20),
  { sourceId: 26, anatomy: "Sacrum", annotated: false },
  { sourceId: 27, anatomy: "Coccyx", annotated: false },
  { sourceId: 28, anatomy: "T13", annotated: true },
];

type RegistryModel = { model_id: string; task: string; supported_classes: string[] };

export function compareVerseLabels(models: readonly RegistryModel[]) {
  const model = models.find(entry => entry.model_id === verseModelId && entry.task === "volumetric_semantic_segmentation");
  const known = Array.isArray(model?.supported_classes);
  const classes = new Set(model?.supported_classes ?? []);
  const rows = sourceLabels.map(source => {
    const expected = `vertebrae_${source.anatomy}`;
    const output = source.annotated && known && classes.has(expected) ? expected : null;
    const state: MappingState = !source.annotated ? "SOURCE_UNANNOTATED" : !known ? "MODEL_UNAVAILABLE"
      : output ? "EXACT_LABEL_MATCH" : "NO_MATCHING_OUTPUT";
    return { ...source, output, state };
  });
  return {
    dataset: "VerSe restructured 2019/2020", source: verseLabelSource, model_id: verseModelId,
    model_available: known, annotated: sourceLabels.filter(label => label.annotated).length,
    matching: known ? rows.filter(row => row.output !== null).length : null,
    evaluation_status: "LABEL_COMPARISON_ONLY", rows,
  };
}
