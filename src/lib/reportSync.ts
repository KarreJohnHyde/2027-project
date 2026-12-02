export const REPORTS_POLL_INTERVAL_MS = 10_000;

/** Returns true only when both SHA-256 versions are non-empty and differ. */
export function hasEvidenceVersionChanged(
  loadedSha: string | null | undefined,
  latestSha: string | null | undefined,
): boolean {
  const loaded = loadedSha?.trim() ?? "";
  const latest = latestSha?.trim() ?? "";
  return Boolean(loaded && latest && loaded !== latest);
}
