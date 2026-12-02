import { useEffect, useState } from "react";
import { api } from "../services/api";
import { errorMessage } from "../lib/format";
import type { ResearchRecord } from "../types/researchLab";
import { ErrorBlock, LoadingBlock } from "./ui";

const frameKeys = ["source_id", "source_sha256", "view", "page", "axis", "slice_index", "source_width", "source_height", "label"];
const colors = ["#2dd4bf", "#fbbf24"];

function Frame({ caseId, records }: { caseId: number; records: ResearchRecord[] }) {
  const source = records[0].payload;
  const sourceId = Number(source.source_id), view = String(source.view), page = Number(source.page), axis = String(source.axis), slice = Number(source.slice_index);
  const expectedHash = String(source.source_sha256), width = Number(source.source_width), height = Number(source.source_height);
  const [image, setImage] = useState<string | null>(null), [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true; let url: string | undefined;
    api.getResearchAnnotationImage(caseId, sourceId, { view, page, axis, slice_index: slice }).then(result => {
      url = result.url;
      if (!active) { URL.revokeObjectURL(url); return; }
      if (result.info.source_sha256 !== expectedHash || result.info.width !== width || result.info.height !== height) setError("Saved contours refer to a different source version or display grid.");
      else setImage(result.url);
    }, err => { if (active) setError(errorMessage(err)); });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [caseId, sourceId, view, page, axis, slice, expectedHash, width, height]);
  if (error) return <ErrorBlock message={error} />;
  if (!image) return <LoadingBlock label="Loading saved contour source" />;
  return <figure className="space-y-2"><div className="mx-auto max-w-full rounded-lg bg-black" style={{ width: `${Math.min(900, 512 * width / height)}px` }}>
    <svg role="img" aria-label="Saved reference contours on their source grid" viewBox={`0 0 ${width} ${height}`} className="block w-full"><image href={image} width={width} height={height} />{records.map((record, i) => {
      const points = record.payload.points;
      return <polygon key={record.id} points={Array.isArray(points) ? points.map(point => Array.isArray(point) ? `${Number(point[0]) * width},${Number(point[1]) * height}` : "").join(" ") : ""} fill={`${colors[i % 2]}22`} stroke={colors[i % 2]} strokeWidth={2} strokeDasharray={i ? "6 3" : undefined} vectorEffect="non-scaling-stroke" />;
    })}</svg>
  </div><figcaption className="space-y-1 text-xs text-ink-2">{records.map((record, i) => <p key={record.id}><span aria-hidden="true" className="mr-2 inline-block h-2 w-4" style={{ background: colors[i % 2] }} />{record.title} · annotator #{record.created_by_id} · {record.freshness}</p>)}<p>Display-grid agreement only. Source #{sourceId}; {view === "document_page" ? `page ${page}` : view === "native_slice" ? `${axis} voxel plane ${slice}` : "upright raster"}. No physical measurement or registration is inferred.</p></figcaption></figure>;
}

export default function SavedResearchContours({ caseId, records }: { caseId: number; records: ResearchRecord[] }) {
  const contours = records.filter(r => r.kind === "region_annotation").slice(0, 2);
  if (!contours.length) return null;
  if (contours.some(r => frameKeys.some(key => r.payload[key] !== contours[0].payload[key]))) return <p className="text-xs text-warning-text">Choose contours with the same source version, label and display frame to compare them.</p>;
  const identity = frameKeys.map(key => String(contours[0].payload[key])).join(":");
  return <Frame key={`${caseId}:${identity}`} caseId={caseId} records={contours} />;
}
