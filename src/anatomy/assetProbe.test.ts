import assert from "node:assert/strict";
import test from "node:test";
import { inspectAsset } from "./assetProbe.ts";

function header(length = 24) {
  const bytes = new Uint8Array(length);
  const view = new DataView(bytes.buffer);
  [0x46546c67, 2, length, length - 20, 0x4e4f534a].forEach((value, i) => view.setUint32(i * 4, value, true));
  return bytes;
}

test("GLB publication probe validates responses and recovers without a stale availability cache", async (t) => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  let answer = () => new Response(header(), { headers: { "Content-Type": "model/gltf-binary", "Content-Length": "24" } });
  let calls = 0;
  globalThis.fetch = async (_url, init) => {
    calls++;
    assert.ok(init?.headers);
    assert.equal((init.headers as Record<string, string>).Range, "bytes=0-19");
    assert.equal(init?.cache, "no-store");
    return answer();
  };
  const both = await Promise.all([inspectAsset("fixture"), inspectAsset("fixture")]);
  assert.deepEqual(both, [{ available: true, reason: "AVAILABLE" }, { available: true, reason: "AVAILABLE" }]);
  assert.equal(calls, 1, "coalesce in-flight requests");

  const cases: Array<[string, () => Response, string]> = [
    ["missing HTML", () => new Response("<!doctype html>", { status: 404 }), "HTTP_ERROR"],
    ["SPA fallback", () => new Response("<!doctype html>", { headers: { "Content-Type": "Text/HTML; charset=utf-8" } }), "CONTENT_TYPE_INVALID"],
    ["wrong MIME", () => new Response(header(), { headers: { "Content-Type": "application/json" } }), "CONTENT_TYPE_INVALID"],
    ["absent MIME", () => new Response(header()), "CONTENT_TYPE_INVALID"],
    ["lying MIME", () => new Response("<!doctype html>not a model", { headers: { "Content-Type": "model/gltf-binary" } }), "GLB_INVALID"],
    ["LFS pointer", () => new Response("version https://git-lfs.github.com/spec/v1", { headers: { "Content-Type": "application/octet-stream" } }), "GLB_INVALID"],
    ["truncation", () => new Response(header().subarray(0, 12), { headers: { "Content-Type": "model/gltf-binary" } }), "GLB_INVALID"],
    ["wrong size", () => new Response(header(), { headers: { "Content-Type": "model/gltf-binary", "Content-Length": "100" } }), "GLB_INVALID"],
    ["decompressed full response", () => new Response(header(), { headers: { "Content-Type": "model/gltf-binary", "Content-Encoding": "gzip", "Content-Length": "100" } }), "AVAILABLE"],
    ["shifted range", () => new Response(header().subarray(0, 20), { status: 206, headers: { "Content-Type": "model/gltf-binary", "Content-Range": "bytes 4-23/24" } }), "GLB_INVALID"],
    ["valid range", () => new Response(header().subarray(0, 20), { status: 206, headers: { "Content-Type": "application/octet-stream", "Content-Range": "bytes 0-19/24" } }), "AVAILABLE"],
    ["CORS-hidden range metadata", () => new Response(header().subarray(0, 20), { status: 206, headers: { "Content-Type": "model/gltf-binary" } }), "AVAILABLE"],
    ["network failure", () => { throw new Error("offline"); }, "NETWORK_ERROR"],
  ];
  for (const [name, response, reason] of cases) {
    answer = response;
    const result = await inspectAsset("fixture");
    assert.equal(result.reason, reason, name);
    assert.equal(result.available, reason === "AVAILABLE", name);
  }
  for (const [offset, value] of [[0, 123], [4, 1], [8, 0], [12, 99], [16, 0]] as const) {
    const bytes = header();
    new DataView(bytes.buffer).setUint32(offset, value, true);
    answer = () => new Response(bytes, { headers: { "Content-Type": "model/gltf-binary" } });
    assert.equal((await inspectAsset("fixture")).reason, "GLB_INVALID", `invalid header at ${offset}`);
  }
  answer = () => new Response(header(), { headers: { "Content-Type": "model/gltf-binary" } });
  assert.equal((await inspectAsset("fixture")).available, true, "failed deployment can recover at the same URL");
});

test("a server ignoring Range is cancelled after the prefix, including split chunks", async (t) => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  let cancelled = false;
  let chunks = 0;
  const bytes = header();
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      controller.enqueue(chunks++ === 0 ? bytes.subarray(0, 8) : bytes.subarray(8));
    },
    cancel() { cancelled = true; },
  });
  globalThis.fetch = async () => new Response(body, { headers: { "Content-Type": "model/gltf-binary" } });
  assert.equal((await inspectAsset("stream")).available, true);
  assert.equal(cancelled, true);
  assert.ok(chunks <= 3, "no unbounded model download");
});
