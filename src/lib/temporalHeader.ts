export function parseComparisonStatistics(raw: string | null): Record<string, number> | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    const stats = (parsed as { statistics?: unknown }).statistics;
    if (!stats || typeof stats !== "object" || Array.isArray(stats)) return null;
    return stats as Record<string, number>;
  } catch {
    return null;
  }
}
