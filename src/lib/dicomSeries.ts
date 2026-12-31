/** Bind a saved series prediction to the ordered uploads before restoring its overlay. */
export function matchesSeriesSource(
  provenance: unknown,
  orderedIds: number[],
  uploads: ReadonlyArray<{ id: number; file_hash: string }>,
  phase: number | null,
): boolean {
  if (!provenance || typeof provenance !== "object" || !orderedIds.length) return false;
  const frame = provenance as Record<string, unknown>;
  const ids = frame.ordered_upload_ids;
  const saved = frame.file_sha256;
  if (!Array.isArray(ids) || !Array.isArray(saved) || ids.length !== orderedIds.length ||
      saved.length !== ids.length || new Set(ids).size !== ids.length ||
      !ids.every((id, index) => id === orderedIds[index]) || (frame.cardiac_phase ?? null) !== phase) return false;

  const hashes = new Map(uploads.map(upload => [upload.id, upload.file_hash]));
  const matches = (order: number[]) => order.every((id, index) => {
    const digest = hashes.get(id);
    return typeof digest === "string" && /^[a-f0-9]{64}$/i.test(digest) && digest === saved[index];
  });
  if (frame.file_sha256_order === "NATIVE_SLICE_ORDER") return matches(orderedIds);
  // Older workers also recorded hashes in ascending upload ID order.
  return !("file_sha256_order" in frame) && (matches(orderedIds) || matches([...orderedIds].sort((a, b) => a - b)));
}
