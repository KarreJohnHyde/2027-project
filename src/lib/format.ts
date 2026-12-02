export function formatDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "Not available";
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" }).format(date);
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const abs = Math.abs(value);
  if (abs !== 0 && (abs < 0.001 || abs >= 1e6)) return value.toExponential(2);
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(value);
}

/** Unit-scale quantities (risks, risk differences, proportions, standardized mean differences), at fixed decimals.
 * Presentation only: the stored and exported value is unchanged. For a quantity of order 1, |value| <= 1e-12 is
 * floating-point cancellation and shows as 0 (never "-0"). A larger nonzero value too small for the decimals shown is
 * written "< 0.0001" or "> -0.0001", never 0, so a real small difference is not hidden. */
export function formatUnitScale(value: number | null | undefined, decimals = 4): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const format = (v: number) => new Intl.NumberFormat(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(v);
  const step = 10 ** -decimals;
  if (Math.abs(value) <= 1e-12) return format(0);
  if (Math.abs(value) < step / 2) return value > 0 ? `< ${format(step)}` : `> ${format(-step)}`;
  const rounded = Number(value.toFixed(decimals));
  return format(Object.is(rounded, -0) ? 0 : rounded);
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat().format(value);
}

// Words a status code spells in capitals that stay capitals when shown ("ECG evidence", not "Ecg evidence").
const ACRONYMS = new Set(["ai", "api", "bmi", "cpu", "csv", "ct", "dicom", "ecg", "eeg", "ekg", "emg", "fhir", "gpu", "hl7", "icu", "id", "json", "l1", "l2", "l3", "mri", "nlp", "ocr", "ood", "pdf", "pet", "roi", "url"]);
const SPELLINGS: Record<string, string> = { xray: "X-ray", nifti: "NIfTI", hba1c: "HbA1c" };

/** Machine status codes are shown verbatim but readable: "MODEL_NOT_VALIDATED" -> "Model not validated",
 * "HEAD_CT_SERIES" -> "Head CT series". */
export function humanize(code: string | null | undefined): string {
  if (!code) return "—";
  const words = code
    .replace(/[_-]+/g, " ")
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .map((word) => SPELLINGS[word] ?? (ACRONYMS.has(word) ? word.toUpperCase() : word))
    .join(" ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function shortHash(hash: string | null | undefined, length = 12): string {
  return hash ? `${hash.slice(0, length)}…` : "—";
}

export function todayInputValue(): string {
  const local = new Date();
  local.setMinutes(local.getMinutes() - local.getTimezoneOffset());
  return local.toISOString().slice(0, 10);
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) {
    const requestId =
      "requestId" in error && typeof error.requestId === "string"
        ? error.requestId
        : null;
    return requestId ? `${error.message} (request ${requestId})` : error.message;
  }
  return "The request could not be completed.";
}
