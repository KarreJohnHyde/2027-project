import { expect, test } from "@playwright/test";
import { readFileSync, existsSync, writeFileSync } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
// Vite (a frontend dependency) strips the types. TypeScript 7 no longer ships lib/typescript.js.
import { transformWithOxc } from "vite";

const root = fileURLToPath(new URL("../../../", import.meta.url));
test.use({ launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

async function session(page) {
  const login = await page.request.post("/api/v1/auth/login", { data: { username: process.env.MEDTWIN_E2E_USERNAME, password: process.env.MEDTWIN_E2E_PASSWORD } });
  const token = (await login.json()).access_token;
  const created = await page.request.post("/api/v1/cases", { headers: { Authorization: `Bearer ${token}` }, data: { pseudonymous_id: `SYNTHETIC-REPLAY-${randomUUID().slice(0,8)}` } });
  expect(created.ok()).toBeTruthy(); const record = await created.json();
  await page.addInitScript(({ token, id }) => { localStorage.setItem("medtwin_token", token); localStorage.setItem("medtwin.selectedCase", String(id)); }, { token, id: record.id });
  return { token, caseId: record.id };
}

function edfFixture() {
  const field = (value, length) => String(value).padEnd(length, " ");
  const head = field(0,8)+field("SYNTHETIC SOFTWARE CONTROL",80)+field("SYNTHETIC",80)+field("01.01.25",8)+field("00.00.00",8)+field(512,8)+field("",44)+field(3,8)+field(1,8)+field(1,4);
  const signal = field("ECG I",16)+field("",80)+field("mV",8)+field(-1,8)+field(1,8)+field(-32768,8)+field(32767,8)+field("",80)+field(32,8)+field("",32);
  const values = Buffer.alloc(192); for (let i=0;i<96;i++) values.writeInt16LE(Math.round(15000*Math.sin(i/8)),2*i);
  return Buffer.concat([Buffer.from(head+signal,"ascii"), values]);
}

test("recorded telemetry renders source envelopes and acknowledges frames without live claims", async ({ page }) => {
  const { token, caseId } = await session(page);
  const upload = await page.request.post(`/api/v1/cases/${caseId}/uploads`, { headers: { Authorization: `Bearer ${token}` }, multipart: { deidentified: "true", file: { name: "synthetic-replay.edf", mimeType: "application/octet-stream", buffer: edfFixture() } } });
  expect(upload.ok()).toBeTruthy();
  const source = await upload.json(), received = [], acknowledgements = [];
  page.on("websocket", (socket) => {
    socket.on("framereceived", (event) => { const data = JSON.parse(String(event.payload)); if (data.kind === "recorded_window") received.push({ sequence: data.sequence, hash: data.source_sha256 }); });
    socket.on("framesent", (event) => { const data = JSON.parse(String(event.payload)); if (Number.isInteger(data.ack)) acknowledgements.push(data.ack); });
  });
  await page.goto("/multimodal");
  const replay = page.getByRole("region", { name: "Recorded signal replay", exact: true });
  await replay.getByRole("button", { name: "Play recorded signal", exact: true }).click();
  await expect(replay.getByRole("status")).toContainText("Playing");
  await expect(replay.getByRole("img")).toBeVisible();
  await expect.poll(() => acknowledgements.length).toBeGreaterThan(0);
  await replay.getByRole("button", { name: "Stop recorded replay", exact: true }).click();
  expect(received.length).toBeGreaterThan(0);
  expect(received.every((frame) => frame.hash === source.file_hash)).toBeTruthy();
  await expect(replay).toContainText("not live hardware or validated organ deformation");
});

test("atlas batching measures actual WebGL draw calls while retaining triangles", async ({ page }, testInfo) => {
  const current = readFileSync(path.join(root,"src/anatomy/geometry.ts"), "utf8");
  const beforePath = process.env.MEDTWIN_GEOMETRY_BASELINE;
  const before = beforePath && existsSync(beforePath) ? readFileSync(beforePath,"utf8") : null;
  const compiled = async (source) => (await transformWithOxc(source, "geometry.ts", { lang: "ts", target: "es2022" })).code;
  await page.route("**/__qa__/**", async (route) => {
    const name = new URL(route.request().url()).pathname.split("/").at(-1);
    const modules = { "three.module.js": "node_modules/three/build/three.module.js", "three.core.js": "node_modules/three/build/three.core.js", "skeleton.js": "node_modules/three/examples/jsm/utils/SkeletonUtils.js" };
    if (name === "index.html") return route.fulfill({ contentType: "text/html", body: '<!doctype html><html><head><script type="importmap">{"imports":{"three":"/__qa__/three.module.js","three/examples/jsm/utils/SkeletonUtils.js":"/__qa__/skeleton.js"}}</script></head><body></body></html>' });
    if (name === "after.js" || name === "before.js") return route.fulfill({ contentType: "text/javascript", body: await compiled(name === "after.js" ? current : before) });
    if (modules[name]) return route.fulfill({ contentType: "text/javascript", body: readFileSync(path.join(root,modules[name])) });
    return route.abort();
  });
  await page.goto("/__qa__/index.html");
  const results = await page.evaluate(async (hasBefore) => {
    const THREE = await import("/__qa__/three.module.js");
    const variants = [["after", (await import("/__qa__/after.js")).prepareAtlasChunk]];
    if (hasBefore) variants.unshift(["before", (await import("/__qa__/before.js")).prepareAtlasChunk]);
    const results = {};
    for (const [name, prepare] of variants) {
      const fragments = 1200, structures = 4, positions = [], normals = [], ids = [], indices = [];
      for (let t=0;t<fragments;t++) for (let c=0;c<3;c++) { positions.push(t%40+(c===1?.8:0),Math.floor(t/40)+(c===2?.8:0),0); normals.push(0,0,1); ids.push(t%structures,0); indices.push(indices.length); }
      const source = new THREE.BufferGeometry(); source.setAttribute("position", new THREE.Float32BufferAttribute(positions,3)); source.setAttribute("normal", new THREE.Float32BufferAttribute(normals,3)); source.setAttribute("_id", new THREE.Float32BufferAttribute(ids,2)); source.setIndex(indices);
      const original = new THREE.Group(), sourceMaterial = new THREE.MeshStandardMaterial(); original.add(new THREE.Mesh(source, sourceMaterial));
      const entries = Array.from({length: structures}, (_,i)=>({id:`fixture-${i}`,name:`Fictional ${i}`,meshes:[i]}));
      const started = performance.now(), prepared = prepare(original,"fixture",entries,["#abcdef"]), preparation = performance.now()-started;
      const renderer = new THREE.WebGLRenderer(); renderer.setSize(256,256); document.body.appendChild(renderer.domElement);
      const scene = new THREE.Scene(); scene.add(prepared.root,new THREE.AmbientLight(0xffffff,1));
      const camera = new THREE.OrthographicCamera(-21,21,16,-16,.1,100); camera.position.set(20,15,10); camera.lookAt(20,15,0);
      renderer.render(scene,camera);
      const pixels = new Uint8Array(256*256*4), gl = renderer.getContext(); gl.readPixels(0,0,256,256,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
      let lit = 0; for (let i=0;i<pixels.length;i+=4) if (pixels[i] || pixels[i+1] || pixels[i+2]) lit++;
      const pixelSha = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",pixels))).map(v=>v.toString(16).padStart(2,"0")).join("");
      results[name] = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, gpu_geometry_records: renderer.info.memory.geometries, selectable_targets: prepared.targets.length, preparation_ms: preparation, vertex_count: source.getAttribute("position").count, lit_pixels: lit, pixel_sha256: pixelSha };
      prepared.dispose(); source.dispose(); sourceMaterial.dispose(); renderer.dispose(); renderer.domElement.remove();
    }
    return results;
  }, Boolean(before));
  expect(results.after.calls).toBe(4); expect(results.after.triangles).toBe(1200);
  expect(results.after.lit_pixels).toBeGreaterThan(100);
  if (before) { expect(results.before.calls).toBe(1200); expect(results.before.triangles).toBe(results.after.triangles); expect(results.before.pixel_sha256).toBe(results.after.pixel_sha256); }
  writeFileSync(testInfo.outputPath("renderer-benchmark.json"), JSON.stringify({ scope: "ORIGINAL_SYNTHETIC_ATLAS_CONTROL_SWIFTSHADER", before_source_sha256: before ? createHash("sha256").update(before).digest("hex") : null, after_source_sha256: createHash("sha256").update(current).digest("hex"), ...results },null,2));
});
