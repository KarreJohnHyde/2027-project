/** A bounded publication check, not a mesh-quality or clinical validation. */
export type AssetCheck = {
  available: boolean;
  reason: "AVAILABLE" | "HTTP_ERROR" | "CONTENT_TYPE_INVALID" | "GLB_INVALID" | "NETWORK_ERROR";
};

const PREFIX_BYTES = 20; // GLB header and first chunk header
const pending = new Map<string, Promise<AssetCheck>>();

async function prefix(response: Response): Promise<Uint8Array> {
  const reader = response.body?.getReader();
  if (!reader) return new Uint8Array();
  const bytes = new Uint8Array(PREFIX_BYTES);
  let offset = 0;
  try {
    while (offset < bytes.length) {
      const { value, done } = await reader.read();
      if (done) break;
      const count = Math.min(value.length, bytes.length - offset);
      bytes.set(value.subarray(0, count), offset);
      offset += count;
    }
  } finally {
    // Servers may ignore Range and stream a multi-hundred-MB model. Never buffer that model here.
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  return bytes.subarray(0, offset);
}

async function check(url: string): Promise<AssetCheck> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetch(url, {
      headers: { Range: "bytes=0-19" },
      cache: "no-store",
      signal: controller.signal,
    });
    let reason: AssetCheck["reason"] = "AVAILABLE";
    if (response.status !== 200 && response.status !== 206) reason = "HTTP_ERROR";
    const mime = response.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase();
    if (reason === "AVAILABLE" && mime !== "model/gltf-binary" && mime !== "application/octet-stream") reason = "CONTENT_TYPE_INVALID";
    if (reason !== "AVAILABLE") {
      await response.body?.cancel();
      return { available: false, reason };
    }

    const bytes = await prefix(response);
    if (bytes.length !== PREFIX_BYTES) return { available: false, reason: "GLB_INVALID" };
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const length = view.getUint32(8, true);
    const jsonLength = view.getUint32(12, true);
    const range = response.headers.get("content-range");
    const match = range?.match(/^bytes 0-19\/(\d+)$/);
    const contentLength = response.headers.get("content-length");
    // Fetch exposes decompressed bytes; a compressed full response's wire length is not the GLB length.
    const encoding = response.headers.get("content-encoding")?.trim().toLowerCase();
    const size = response.status === 206 ? (match ? Number(match[1]) : null) : (contentLength && (!encoding || encoding === "identity") ? Number(contentLength) : null);
    const valid = view.getUint32(0, true) === 0x46546c67 // glTF, not HTML, JSON or an LFS pointer
      && view.getUint32(4, true) === 2
      && length >= 24 && length % 4 === 0
      && jsonLength >= 4 && jsonLength % 4 === 0 && 20 + jsonLength <= length
      && view.getUint32(16, true) === 0x4e4f534a
      // CORS servers need not expose Content-Range; if exposed it must be coherent.
      && (response.status !== 206 || !range || !!match)
      && (size === null || size === length);
    return { available: valid, reason: valid ? "AVAILABLE" : "GLB_INVALID" };
  } catch {
    return { available: false, reason: "NETWORK_ERROR" };
  } finally {
    clearTimeout(timeout);
  }
}

/** Coalesce concurrent probes only. Every later navigation/retry rechecks the current deployment. */
export function inspectAsset(url: string): Promise<AssetCheck> {
  const existing = pending.get(url);
  if (existing) return existing;
  const request = check(url).finally(() => pending.delete(url));
  pending.set(url, request);
  return request;
}

export async function probeAsset(url: string): Promise<boolean> {
  return (await inspectAsset(url)).available;
}
