import { useEffect, useState } from "react";
import { api, type DeviceSnapshot } from "../services/api";
import { useAsync } from "../lib/useAsync";
import { Button, Card, ErrorBlock, TextInput } from "./ui";

export default function DeviceSignalPanel({ caseId }: { caseId: number }) {
  const caps = useAsync(() => api.getDeviceCapabilities(), []);
  const [draft, setDraft] = useState(""), [session, setSession] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<DeviceSnapshot | null>(null), [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!session) return;
    let active = true, attempts = 0, timer: ReturnType<typeof setTimeout> | undefined;
    async function poll() {
      try {
        const next = await api.getDeviceSnapshot(caseId, session!);
        if (!active) return;
        setSnapshot(next); setError(null); attempts = 0; timer = setTimeout(poll, 1000);
      } catch (failure) {
        if (!active) return;
        setError(failure instanceof Error ? failure.message : String(failure));
        if (attempts < 3) { attempts++; timer = setTimeout(poll, 500*2**(attempts-1)); }
      }
    }
    void poll(); return () => { active = false; clearTimeout(timer); };
  }, [caseId, session, retry]);
  async function close() {
    if (!session) return;
    try { await api.closeDeviceSession(caseId, session); setSession(null); setSnapshot(null); }
    catch (failure) { setError(failure instanceof Error ? failure.message : String(failure)); }
  }
  const frame = snapshot?.new_frame;
  return <Card title="Device signal monitor" eyebrow="Opt-in source stream · hardware not independently verified">
    <p className="mb-3 text-xs text-ink-2">Shows source timestamps, declared physical units, signal quality and stale-data warnings. No validated physiological organ deformation is available.</p>
    {caps.error && <ErrorBlock message={caps.error} onRetry={caps.reload} />}
    {!caps.data?.transport_enabled ? <p className="text-xs">Device transport is not configured on this deployment.</p> : <div className="space-y-3">
      <label className="block text-xs">Authorized case session<TextInput aria-label="Device session ID" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Session ID from the authorized device bridge" /></label>
      <div className="flex gap-2"><Button size="sm" disabled={!/^[A-Za-z0-9_-]{20,64}$/.test(draft)} onClick={() => { setSnapshot(null); setSession(draft); setRetry(value => value+1); }}>Monitor device session</Button>{session && <><Button size="sm" onClick={() => { setSession(null); setSnapshot(null); }}>Stop monitoring</Button><Button size="sm" onClick={() => void close()}>Close producer session</Button></>}</div>
      {error && <ErrorBlock message={error} onRetry={() => setRetry(value => value+1)} />}
      {snapshot && <p role="status" className="text-xs">{snapshot.status} · {snapshot.producer_connected ? "Producer connected" : "Producer disconnected"}{snapshot.age_seconds !== null ? ` · ${snapshot.age_seconds.toFixed(1)} seconds since last packet` : ""}</p>}
      {frame && <div role="region" aria-label="Device signal frame" className="space-y-2">
        <p className="text-xs">{frame.source_kind} · packet {frame.sequence} · device time {new Date(frame.device_time_s*1000).toISOString()}</p>
        {frame.quality_flags.length > 0 && <p role="alert" className="text-xs text-warning-text">{frame.quality_flags.join(" · ")}</p>}
        {frame.channels.map((channel) => {
          const low = Math.min(...channel.min), high = Math.max(...channel.max), scale = high-low || 1;
          const points = channel.min.map((value,index) => `${index/Math.max(1,channel.min.length-1)*400},${70-(value-low)/scale*60}`).join(" ");
          const upper = channel.max.map((value,index) => `${index/Math.max(1,channel.max.length-1)*400},${70-(value-low)/scale*60}`).reverse().join(" ");
          return <div key={channel.index}><p className="text-xs">{channel.label} · {channel.unit} · {channel.sampling_rate_hz} Hz · min/max preview</p><svg viewBox="0 0 400 80" className="h-20 w-full" role="img" aria-label={`${channel.label} source signal`}><polygon points={`${points} ${upper}`} fill="currentColor" fillOpacity=".15" /><polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg></div>;
        })}
      </div>}
    </div>}
  </Card>;
}
