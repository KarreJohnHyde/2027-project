import { useEffect, useState, type FormEvent } from "react";
import { api } from "../services/api";
import { errorMessage } from "../lib/format";
import { Link } from "../lib/router";
import type { ResearchWorkspace } from "../types/researchLab";
import { Button, Card, ErrorBlock, Field, SelectInput, TextInput } from "./ui";

export default function ResearchAnnotationWorkbench({ workspace, onSaved, canWrite }: { workspace: ResearchWorkspace; onSaved: () => void; canWrite: boolean }) {
  const [sourceId, setSource] = useState("");
  const [view, setView] = useState("raster");
  const [page, setPage] = useState(1);
  const [axis, setAxis] = useState("axial");
  const [slice, setSlice] = useState(0);
  const [points, setPoints] = useState<number[][]>([]);
  const [image, setImage] = useState<{ url: string; info: { width: number; height: number; source_sha256: string } } | null>(null);
  const [title, setTitle] = useState("");
  const [label, setLabel] = useState("");
  const [independent, setIndependent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [pointX, setPointX] = useState(0.5), [pointY, setPointY] = useState(0.5);
  function resetFrame() { setImage(null); setPoints([]); setError(null); setMessage(""); }
  useEffect(() => {
    let active = true; let url: string | undefined;
    if (sourceId) api.getResearchAnnotationImage(workspace.case_id, Number(sourceId), { view, page, axis, slice_index: slice }).then(result => {
      url = result.url; if (active) setImage(result); else URL.revokeObjectURL(url);
    }, err => { if (active) setError(errorMessage(err)); });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [sourceId, workspace.case_id, view, page, axis, slice]);
  async function save(event: FormEvent) {
    event.preventDefault(); if (!image) return;
    setBusy(true); setError(null); setMessage("");
    try {
      await api.createResearchRecord(workspace.case_id, { kind: "region_annotation", title, source_id: Number(sourceId),
        source_sha256: image.info.source_sha256, source_width: image.info.width, source_height: image.info.height,
        view, page, axis, slice_index: slice, label, points, independent_of_model_attested: independent });
      setPoints([]); setTitle(""); setMessage("Reference contour saved. A different annotator can create an independent version for adjudication."); onSaved();
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  return <Card title="Draw a reference contour"><form onSubmit={event => void save(event)} className="space-y-4">
    <div className="grid gap-3 sm:grid-cols-2"><Field label="Annotation source" htmlFor="annotation-source"><SelectInput id="annotation-source" aria-label="Annotation source" value={sourceId} onChange={e => { resetFrame(); setSource(e.target.value); }} required><option value="">Choose source evidence</option>{workspace.sources.filter(s => s.active).map(s => <option key={s.id} value={s.id}>#{s.id} · {s.filename}</option>)}</SelectInput></Field>
    <Field label="Source view" htmlFor="annotation-view"><SelectInput id="annotation-view" value={view} onChange={e => { resetFrame(); setView(e.target.value); }}><option value="raster">Raster image</option><option value="document_page">PDF document page</option><option value="native_slice">Native volume slice</option></SelectInput></Field>
    {view === "document_page" && <Field label="Page" htmlFor="annotation-page"><TextInput id="annotation-page" type="number" min={1} max={250} value={page} onChange={e => { resetFrame(); setPage(Number(e.target.value)); }} /></Field>}
    {view === "native_slice" && <><Field label="Voxel plane" htmlFor="annotation-axis"><SelectInput id="annotation-axis" value={axis} onChange={e => { resetFrame(); setAxis(e.target.value); }}>{["axial", "coronal", "sagittal"].map(a => <option key={a}>{a}</option>)}</SelectInput></Field><Field label="Slice index (zero based)" htmlFor="annotation-slice"><TextInput id="annotation-slice" type="number" min={0} max={100000} value={slice} onChange={e => { resetFrame(); setSlice(Number(e.target.value)); }} /></Field></>}
    </div>
    {sourceId && <Link to={`/documents/verify?upload=${sourceId}`} className="block text-xs text-accent-text underline">Correct extracted document fields beside the source</Link>}
    {image && <><p className="text-xs text-ink-2">Click at least three boundary points. The contour closes automatically. Use Undo to revise it. Source grid: {image.info.width} × {image.info.height} pixels.</p><div className="mx-auto max-w-full rounded-lg bg-black" style={{ width: `${Math.min(900, 512 * image.info.width / image.info.height)}px` }}>
      <svg aria-label="Source contour drawing surface" role="img" viewBox={`0 0 ${image.info.width} ${image.info.height}`} className="block w-full cursor-crosshair" onClick={e => {
        if (points.length >= 256) return;
        const box = e.currentTarget.getBoundingClientRect();
        setPoints(p => [...p, [Math.max(0, Math.min(1, (e.clientX - box.left) / box.width)), Math.max(0, Math.min(1, (e.clientY - box.top) / box.height))]]);
      }}><image href={image.url} width={image.info.width} height={image.info.height} /><polygon points={points.map(([x, y]) => `${x * image.info.width},${y * image.info.height}`).join(" ")} fill="#2dd4bf33" stroke="#2dd4bf" strokeWidth={2} vectorEffect="non-scaling-stroke" />{points.map(([x, y], i) => <circle key={i} cx={x * image.info.width} cy={y * image.info.height} r={image.info.width / 180} fill="#ffffff" />)}</svg>
    </div><div className="flex gap-2"><Button size="sm" disabled={!points.length} onClick={() => setPoints(p => p.slice(0, -1))}>Undo point</Button><Button size="sm" onClick={() => setPoints([])}>Clear contour</Button><span className="self-center text-xs">{points.length} vertices</span></div>
    <details><summary className="text-xs">Enter boundary points with the keyboard</summary><div className="mt-2 grid gap-2 sm:grid-cols-3"><Field label="Normalized X" htmlFor="contour-x"><TextInput id="contour-x" type="number" min={0} max={1} step="any" value={pointX} onChange={e => setPointX(Number(e.target.value))} /></Field><Field label="Normalized Y" htmlFor="contour-y"><TextInput id="contour-y" type="number" min={0} max={1} step="any" value={pointY} onChange={e => setPointY(Number(e.target.value))} /></Field><Button size="sm" disabled={points.length >= 256 || !Number.isFinite(pointX) || !Number.isFinite(pointY) || pointX < 0 || pointX > 1 || pointY < 0 || pointY > 1} onClick={() => setPoints(p => [...p, [pointX, pointY]])}>Add boundary point</Button></div></details></>}
    <Field label="Contour record title" htmlFor="annotation-title"><TextInput id="annotation-title" value={title} onChange={e => setTitle(e.target.value)} minLength={3} maxLength={160} required /></Field>
    <Field label="Lesion or structure label" htmlFor="annotation-label"><TextInput id="annotation-label" value={label} onChange={e => setLabel(e.target.value)} maxLength={96} required /></Field>
    <label className="flex gap-2 text-xs"><input type="checkbox" checked={independent} onChange={e => setIndependent(e.target.checked)} />I drew this without seeing the model contour</label>
    {error && <ErrorBlock message={error} />}{message && <p role="status" className="text-xs text-good-text">{message}</p>}
    <Button type="submit" variant="primary" loading={busy} disabled={!canWrite || !image || points.length < 3}>Save reference contour</Button>
  </form></Card>;
}
