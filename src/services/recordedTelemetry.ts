import type { SignalPreview } from "./api";

export type ReplayState = "connecting" | "playing" | "reconnecting" | "stopped" | "complete" | "unavailable";
export type ReplayPacket = { kind: "recorded_window" | "recording_end"; sequence: number; window?: SignalPreview; next_start_s?: number; processing_ms?: number };
type Identity = { caseId: number; uploadId: number; sourceSha256: string };

export function validateReplayPacket(value: unknown, identity: Identity, sequence: number): ReplayPacket {
  if (!value || typeof value !== "object") throw new Error("REPLAY_PACKET_INVALID");
  const packet = value as Record<string, unknown>;
  if (packet.schema_version !== "medtwin.recorded-telemetry.v1" || packet.case_id !== identity.caseId || packet.upload_id !== identity.uploadId || packet.source_sha256 !== identity.sourceSha256 || packet.sequence !== sequence || packet.clinical_deformation !== false) throw new Error("REPLAY_SOURCE_OR_SEQUENCE_INVALID");
  if (packet.kind === "recording_end") return packet as unknown as ReplayPacket;
  if (packet.kind !== "recorded_window" || !packet.window || typeof packet.window !== "object") throw new Error("REPLAY_WINDOW_INVALID");
  const window = packet.window as SignalPreview;
  if (!Number.isFinite(window.start_s) || !Number.isFinite(window.duration_s) || window.duration_s <= 0 || window.duration_s > 2 || !Array.isArray(window.channels) || window.channels.length < 1 || window.channels.length > 4 || !Number.isFinite(packet.next_start_s) || Number(packet.next_start_s) <= window.start_s || typeof packet.processing_ms !== "number" || !Number.isFinite(packet.processing_ms) || packet.processing_ms < 0) throw new Error("REPLAY_WINDOW_INVALID");
  if (Math.abs(Number(packet.next_start_s)-window.start_s-window.duration_s) > 1e-6) throw new Error("REPLAY_TIMEBASE_INVALID");
  const seen = new Set<number>();
  for (const channel of window.channels) {
    if (seen.has(channel.index) || !Number.isInteger(channel.index) || typeof channel.label !== "string" || typeof channel.unit !== "string" || !Number.isInteger(channel.points) || channel.points < 0 || channel.points > 512 || !Array.isArray(channel.min) || !Array.isArray(channel.max) || channel.min.length !== channel.points || channel.max.length !== channel.points || channel.min.some((v, i) => !Number.isFinite(v) || !Number.isFinite(channel.max[i]) || v > channel.max[i])) throw new Error("REPLAY_CHANNEL_INVALID");
    seen.add(channel.index);
  }
  return packet as unknown as ReplayPacket;
}

export function startRecordedReplay(options: Identity & {
  url: string; fromS: number; channels: number[]; bearer?: string | null;
  onWindow: (window: SignalPreview, processingMs: number) => void;
  onState: (state: ReplayState) => void;
  onError: (message: string) => void;
  createSocket?: (url: string) => WebSocket;
}): () => void {
  let active = true, cursor = options.fromS, retries = 0, sequence = 0;
  let socket: WebSocket | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const clear = () => { if (timer !== undefined) clearTimeout(timer); timer = undefined; };
  const failed = (message: string) => { options.onState("unavailable"); options.onError(message); };
  function connect() {
    if (!active) return;
    sequence = 0;
    options.onState(retries ? "reconnecting" : "connecting");
    try { socket = (options.createSocket ?? ((url) => new WebSocket(url)))(options.url); }
    catch { failed("Recorded replay could not connect."); return; }
    const current = socket;
    let ended = false, awaitingAck = false;
    timer = setTimeout(() => { if (active && current.readyState === 0) current.close(); }, 5000);
    current.onopen = () => {
      if (!active) return;
      clear();
      current.send(JSON.stringify({ start_s: cursor, window_s: 1, channels: options.channels, max_points: 256, ...(options.bearer ? { bearer_token: options.bearer } : {}) }));
    };
    current.onmessage = (event) => {
      if (!active) return;
      try {
        if (typeof event.data !== "string" || event.data.length > 256*1024) throw new Error("REPLAY_PACKET_LIMIT");
        if (awaitingAck) throw new Error("REPLAY_BACKPRESSURE_VIOLATION");
        const packet = validateReplayPacket(JSON.parse(event.data), options, sequence);
        if (packet.kind === "recording_end") { ended = true; options.onState("complete"); current.close(1000); return; }
        if (Math.abs(packet.window!.start_s-cursor) > 1e-6) throw new Error("REPLAY_TIMEBASE_CHANGED");
        options.onState("playing"); options.onWindow(packet.window!, packet.processing_ms!);
        awaitingAck = true;
        // One visible window and one outstanding ACK: never append an unbounded queue.
        timer = setTimeout(() => {
          timer = undefined; awaitingAck = false;
          if (!active || current.readyState !== 1) return;
          try { current.send(JSON.stringify({ ack: sequence })); cursor = packet.next_start_s!; sequence++; }
          catch { current.close(); }
        }, packet.window!.duration_s*1000);
      } catch {
        failed("Recorded replay returned incompatible source, timing or channel data.");
        active = false; clear(); current.close(1000);
      }
    };
    current.onerror = () => { if (active) options.onState("reconnecting"); /* close owns bounded retry */ };
    current.onclose = (event) => {
      clear(); if (!active || ended) return;
      if (event.code === 1008) { failed("Replay was refused. Check session, case access and digital recording eligibility."); return; }
      if (event.code === 1000) { options.onState("stopped"); return; }
      if (retries >= 3) { failed("Recorded replay is unavailable after three reconnect attempts."); return; }
      options.onState("reconnecting"); retries++;
      timer = setTimeout(connect, 250 * 2**(retries-1));
    };
  }
  connect();
  return () => {
    active = false; clear();
    if (!socket) return;
    socket.onmessage = null; socket.onclose = null; socket.onerror = null;
    if (socket.readyState === 0) socket.onopen = () => socket?.close(1000);
    else if (socket.readyState === 1) socket.close(1000);
  };
}
