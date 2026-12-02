// A loopback-only synthetic deployment smoke: actual HTTP upload and ACK-paced WebSocket through the proxy.
import { randomBytes } from "node:crypto";

const base = new URL(process.argv[2] || "http://127.0.0.1:5173");
if (!["127.0.0.1", "localhost", "[::1]"].includes(base.hostname) || base.username || base.password || base.search || base.hash) throw new Error("LOOPBACK_DISPOSABLE_TARGET_REQUIRED");
const prefix = new URL("/api/v1/", base), id = randomBytes(8).toString("hex");
async function request(path, options = {}) {
  const response = await fetch(new URL(path, prefix), { ...options, signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error(`SMOKE_HTTP_${response.status}`);
  return response.json();
}
const password = randomBytes(24).toString("base64url");
await request("auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: `synthetic_smoke_${id}`, email: `synthetic-${id}@example.invalid`, password }) });
const login = await request("auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: `synthetic_smoke_${id}`, password }) });
const headers = { Authorization: `Bearer ${login.access_token}` };
const record = await request("cases", { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify({ pseudonymous_id: `SYNTHETIC-SMOKE-${id}` }) });
const field = (value, n) => String(value).padEnd(n, " ");
const header = field(0,8)+field("SYNTHETIC SOFTWARE CONTROL",80)+field("SYNTHETIC",80)+field("01.01.25",8)+field("00.00.00",8)+field(512,8)+field("",44)+field(1,8)+field(1,8)+field(1,4);
const signal = field("ECG I",16)+field("",80)+field("mV",8)+field(-1,8)+field(1,8)+field(-32768,8)+field(32767,8)+field("",80)+field(32,8)+field("",32);
const samples = Buffer.alloc(64); for (let i=0;i<32;i++) samples.writeInt16LE(Math.round(Math.sin(i/4)*10000),i*2);
const data = new FormData(); data.append("deidentified", "true"); data.append("file",new Blob([Buffer.concat([Buffer.from(header+signal),samples])]),"synthetic-signal.edf");
const uploaded = await request(`cases/${record.id}/uploads`, { method: "POST", headers, body: data });
const analysis = await request(`uploads/${uploaded.id}/analysis-jobs`, { method: "POST", headers });
if (analysis.queued_job) {
  const deadline=Date.now()+45000; let job=analysis.queued_job;
  while (["QUEUED","RUNNING"].includes(job.status) && Date.now()<deadline) {
    await new Promise((resolve)=>setTimeout(resolve,250)); job=await request(`jobs/${job.id}`,{headers});
  }
  if (job.status!=="SUCCEEDED") throw new Error("SMOKE_DURABLE_WORKER_NOT_SUCCEEDED");
}
const address = new URL(`/api/v1/cases/${record.id}/telemetry/${uploaded.id}`,base); address.protocol = base.protocol === "https:" ? "wss:" : "ws:";
await new Promise((resolve,reject) => {
  const socket = new WebSocket(address), timer = setTimeout(() => { socket.close(); reject(new Error("SMOKE_WS_TIMEOUT")); },15000);
  socket.onopen = () => socket.send(JSON.stringify({ channels:[0],max_points:64,bearer_token:login.access_token }));
  socket.onmessage = (event) => {
    try {
      const frame = JSON.parse(event.data);
      if (frame.kind === "recorded_window") {
        if (frame.source_sha256 !== uploaded.file_hash || frame.clinical_deformation !== false || frame.window.channels[0].unit !== "mV") throw new Error("SMOKE_SOURCE_CONTRACT_FAILED");
        socket.send(JSON.stringify({ack:frame.sequence}));
      } else if (frame.kind === "recording_end") { clearTimeout(timer); socket.close(1000); resolve(); }
      else throw new Error("SMOKE_UNEXPECTED_FRAME");
    } catch(error) { clearTimeout(timer); socket.close(); reject(error); }
  };
  socket.onerror = () => { clearTimeout(timer); reject(new Error("SMOKE_WS_ERROR")); };
});
process.stdout.write(JSON.stringify({status:"SYNTHETIC_PROXY_HTTP_AND_WEBSOCKET_PASSED",durable_worker_exercised:Boolean(analysis.queued_job),credentials_logged:false,clinical_validation:false})+"\n");
