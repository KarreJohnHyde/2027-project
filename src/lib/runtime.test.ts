import assert from "node:assert/strict";
import test from "node:test";
import { startAsyncTask } from "./asyncTask.ts";
import { readResponseBody } from "../services/responseBody.ts";
import { validateReplayPacket, startRecordedReplay } from "../services/recordedTelemetry.ts";
import { frameworkLabel } from "./displayNames.ts";

test("declared methods are not misrepresented as missing when a display alias is absent", () => {
  assert.equal(frameworkLabel(null), "Not declared");
  assert.equal(frameworkLabel("  "), "Not declared");
  assert.equal(frameworkLabel("torchvision r2plus1d_18"), "R(2+1)-D spatiotemporal convolutional network");
  assert.notEqual(frameworkLabel("SYNTHETIC_NEW_ARCHITECTURE"), "Not declared");
});

const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

test("synchronous loader throws reach the same error state as async rejection", async () => {
  const errors: unknown[] = [];
  startAsyncTask(() => { throw new Error("synthetic synchronous failure"); }, () => assert.fail(), (error) => errors.push(error));
  await settle(); assert.equal(errors.length, 1);
});

test("unmount aborts work and ignores later resolutions and rejections", async () => {
  let resolve!: (value: string) => void; let signal: AbortSignal | undefined;
  const cleanup = startAsyncTask((next) => { signal = next; return new Promise<string>((done) => { resolve = done; }); }, () => assert.fail("stale result"), () => assert.fail("stale failure"));
  await settle(); cleanup(); assert.equal(signal?.aborted, true); resolve("late"); await settle();
});

test("JSON reader rejects HTML success and interrupted bodies but preserves JSON errors", async () => {
  await assert.rejects(readResponseBody(new Response("<!doctype html>")), /INVALID_JSON_RESPONSE/);
  await assert.rejects(readResponseBody(new Response("")), /EMPTY_JSON_RESPONSE/);
  assert.equal(await readResponseBody(new Response(null, { status: 204 })), undefined);
  assert.deepEqual(await readResponseBody(Response.json({ detail: "Refused" }, { status: 422 })), { detail: "Refused" });
  assert.equal(await readResponseBody(new Response("Proxy HTML", { status: 503 })), null);
  const broken = { status: 200, ok: true, text: async () => { throw new Error("network"); } } as unknown as Response;
  await assert.rejects(readResponseBody(broken), /RESPONSE_BODY_INTERRUPTED/);
});

const identity = { caseId: 1, uploadId: 2, sourceSha256: "a".repeat(64) };
const packet = (start = 0, sequence = 0) => ({ schema_version: "medtwin.recorded-telemetry.v1", case_id: 1, upload_id: 2,
  source_sha256: identity.sourceSha256, sequence, kind: "recorded_window", clinical_deformation: false, processing_ms: 2,
  next_start_s: start+1, window: { start_s: start, duration_s: 1, recording_duration_s: 3, reduction: "min/max envelope",
    channels: [{ index: 0, label: "ECG I", unit: "mV", sampling_rate_hz: 10, points: 2, seconds_per_point: .1, min: [0, 1], max: [1, 2], window_min: 0, window_max: 2 }] } });

test("replay rejects wrong source, stale sequence and nonfinite envelope samples", () => {
  assert.equal(validateReplayPacket(packet(), identity, 0).kind, "recorded_window");
  assert.throws(() => validateReplayPacket({ ...packet(), source_sha256: "b".repeat(64) }, identity, 0));
  assert.throws(() => validateReplayPacket(packet(), identity, 1));
  const invalid = packet(); invalid.window.channels[0].min[0] = NaN;
  assert.throws(() => validateReplayPacket(invalid, identity, 0));
});

test("replay paces exact acknowledgements, resumes at source time and cancels retry timers", (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const sockets: Array<{ readyState: number; sent: string[]; onopen: (() => void) | null; onclose: ((event: { code: number }) => void) | null; onmessage: ((event: { data: string }) => void) | null; close: () => void; send: (data: string) => void }> = [];
  const states: string[] = [], windows: number[] = [];
  const cleanup = startRecordedReplay({ ...identity, url: "ws://fixture.invalid/api/v1/replay", fromS: 0, channels: [0],
    onWindow: (window) => windows.push(window.start_s), onState: (state) => states.push(state), onError: () => assert.fail(),
    createSocket: () => {
      const socket = { readyState: 1, sent: [] as string[], onopen: null, onclose: null, onmessage: null,
        close() { this.readyState = 3; }, send(data: string) { this.sent.push(data); } } as typeof sockets[number];
      sockets.push(socket); return socket as unknown as WebSocket;
    } });
  sockets[0].onopen!(); sockets[0].onmessage!({ data: JSON.stringify(packet()) });
  assert.equal(sockets[0].sent.length, 1); context.mock.timers.tick(1000);
  assert.deepEqual(JSON.parse(sockets[0].sent[1]), { ack: 0 });
  sockets[0].onclose!({ code: 1006 }); context.mock.timers.tick(250);
  sockets[1].onopen!(); assert.equal(JSON.parse(sockets[1].sent[0]).start_s, 1);
  sockets[1].onmessage!({ data: JSON.stringify(packet(1, 0)) });
  cleanup(); context.mock.timers.tick(10000);
  assert.deepEqual(windows, [0, 1]); assert.equal(sockets.length, 2); assert.ok(states.includes("reconnecting"));
});
