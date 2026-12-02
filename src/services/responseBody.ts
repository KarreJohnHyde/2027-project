/** Read a complete JSON response without presenting proxy HTML as application data. */
export async function readResponseBody(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined;
  let raw: string;
  try { raw = await response.text(); }
  catch { throw new Error("RESPONSE_BODY_INTERRUPTED"); }
  if (!raw) {
    if (response.ok) throw new Error("EMPTY_JSON_RESPONSE");
    return null;
  }
  try { return JSON.parse(raw) as unknown; }
  catch {
    if (response.ok) throw new Error("INVALID_JSON_RESPONSE");
    return null;
  }
}
