import type { BiomedBertTaskStatus } from "../services/api.ts";

function sentenceStatus(status: string): string {
  const cleaned = status.trim().replace(/_/g, " ").toLowerCase();
  return cleaned ? `${cleaned[0].toUpperCase()}${cleaned.slice(1)}` : "Not recorded";
}

function formatCi95(ci95: unknown): string {
  if (Array.isArray(ci95) && ci95.length === 2 && typeof ci95[0] === "number" && typeof ci95[1] === "number") {
    return ` [${ci95[0].toFixed(3)}, ${ci95[1].toFixed(3)}]`;
  }
  if (ci95 && typeof ci95 === "object") {
    const { low, high } = ci95 as { low?: unknown; high?: unknown };
    if (typeof low === "number" && typeof high === "number") {
      return ` [${low.toFixed(3)}, ${high.toFixed(3)}]`;
    }
  }
  return "";
}

/** Extracts a safe display string from the META-09 research_champion field (string or object record). */
export function formatGovernanceChampion(champion: unknown): string {
  if (typeof champion === "string") {
    const trimmed = champion.trim();
    return trimmed || "None";
  }
  if (champion && typeof champion === "object") {
    const candidateId = (champion as { candidate_id?: unknown }).candidate_id;
    if (typeof candidateId === "string" && candidateId.trim()) {
      return candidateId.trim();
    }
  }
  return "None";
}

/** Matches backend/app/routers/biomedbert_experimental.py: only verified researchers or administrators may run extraction when enabled. */
export function canRunBiomedBertProbe(
  servingEnabled: boolean,
  user: { role: string; verification_status: string } | null | undefined,
): boolean {
  if (!servingEnabled || !user) return false;
  if (user.verification_status !== "VERIFIED") return false;
  return user.role === "researcher" || user.role === "admin";
}

/** Formats one-time biomedical literature held-out results without extrapolating beyond recorded figures. */
export function formatBiomedBertHeldOut(heldOut: BiomedBertTaskStatus["held_out"] | null | undefined): string {
  if (!heldOut) return "Not recorded";
  if (heldOut.status !== "EVALUATED_ONCE") return sentenceStatus(heldOut.status);

  const parts: string[] = [];
  if (typeof heldOut.micro?.f1 === "number") {
    parts.push(`Micro F1 ${heldOut.micro.f1.toFixed(3)}${formatCi95(heldOut.micro_f1_ci95)}`);
  }
  if (typeof heldOut.token_f1 === "number") {
    parts.push(`Token F1 ${heldOut.token_f1.toFixed(3)}`);
  }
  if (typeof heldOut.pcs === "number") {
    parts.push(`PCS ${heldOut.pcs.toFixed(3)}`);
  }
  if (typeof heldOut.documents === "number") {
    parts.push(`${heldOut.documents} docs`);
  }
  return parts.length > 0 ? parts.join(" · ") : "Evaluated once";
}
