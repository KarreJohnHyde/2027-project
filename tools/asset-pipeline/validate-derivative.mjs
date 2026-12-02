// Technical acceptance only; never updates publication manifests or anatomical approval.
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { createHash } from "node:crypto";
import validator from "gltf-validator";
import { createIO } from "./lib.mjs";

import { surfaceBounds } from "./surface-bounds.mjs";

function countTriangles(document) {
  let triangles = 0, points = 0;
  for (const node of document.getRoot().listNodes()) {
    for (const primitive of node.getMesh()?.listPrimitives() ?? []) {
      const count = primitive.getIndices()?.getCount() ?? primitive.getAttribute("POSITION")?.getCount() ?? 0;
      if (primitive.getMode() === 4) triangles += count/3;
      else if ([5,6].includes(primitive.getMode())) triangles += Math.max(0,count-2);
      else if (primitive.getMode() === 0) points += count;
    }
  }
  return {rendered_triangles:triangles,points};
}

const folder = process.argv[2], target = process.argv[3];
if (!folder || !target) throw new Error("Provide a build directory and a NEW acceptance JSON path");
const build = JSON.parse(await readFile(path.join(folder, "build.json"), "utf8"));
if (build.schema_version !== "medtwin.blender-derivative.v1" || !build.original_unchanged) throw new Error("BUILD_SOURCE_INTEGRITY_REQUIRED");
const io = await createIO(), results = [];
for (const name of ["standard.glb", "preview.glb"].filter((name) => build.outputs[name])) {
  const bytes = await readFile(path.join(folder, name));
  const sha = createHash("sha256").update(bytes).digest("hex");
  if (sha !== build.outputs[name].sha256) throw new Error("DERIVATIVE_HASH_MISMATCH");
  const validation = await validator.validateBytes(new Uint8Array(bytes), { maxIssues: 100, writeTimestamp: false });
  const document = await io.readBinary(new Uint8Array(bytes));
  const counts = countTriangles(document);
  const names = new Set(document.getRoot().listNodes().filter((node) => node.getMesh()).map((node) => createHash("sha256").update(node.getName()).digest("hex")));
  const deformation = (build.deformation_contract ?? []).map((expected) => {
    const node = document.getRoot().listNodes().find((item) => item.getMesh() && createHash("sha256").update(item.getName()).digest("hex") === expected.object_name_sha256);
    const primitives = node?.getMesh()?.listPrimitives() ?? [];
    return { object_name_sha256: expected.object_name_sha256,
      skin_preserved: !expected.skin_required || Boolean(node?.getSkin() && primitives.length && primitives.every(p => p.getAttribute("JOINTS_0") && p.getAttribute("WEIGHTS_0"))),
      morph_targets_preserved: primitives.length > 0 && primitives.every(p => p.listTargets().length === expected.morph_targets) };
  });
  const deformationOK = deformation.every(row => row.skin_preserved && row.morph_targets_preserved);
  const missing = build.semantic_object_name_hashes.filter((name) => !names.has(name));
  const topology = name === "standard.glb" ? counts.rendered_triangles === build.original_triangles : counts.rendered_triangles <= build.original_triangles;
  const bounds=surfaceBounds(document), expected=build.source_bounds_gltf_m;
  const diagonal=expected ? Math.hypot(...expected.max.map((v,i)=>v-expected.min[i])) : 0;
  const deviation=expected ? Math.max(...bounds.min.map((v,i)=>Math.abs(v-expected.min[i])),...bounds.max.map((v,i)=>Math.abs(v-expected.max[i]))) : null;
  const boundsOK=deviation !== null && deviation <= Math.max(1e-6,diagonal*(name==="standard.glb"?1e-4:.01));
  results.push({ file: name, sha256: sha, bytes: bytes.length, counts, validator_errors: validation.issues.numErrors,
    validator_warnings: validation.issues.numWarnings, semantic_mesh_names_preserved: missing.length === 0,
    topology_contract: topology, source_bounds:expected, rendered_bounds:bounds, bounds_maximum_deviation_m:deviation, bounds_within_budget:boundsOK, deformation,
    passed: validation.issues.numErrors === 0 && missing.length === 0 && topology && boundsOK && deformationOK });
}
const accepted = results.length > 0 && results.every((row) => row.passed) && build.preview?.within_sampled_error_budget !== false;
const result = { schema_version: "medtwin.asset-acceptance.v1", status: accepted ? "TECHNICAL_CHECKS_PASSED_REVIEW_REQUIRED" : "TECHNICAL_CHECK_FAILED",
  anatomical_fidelity_approved: false, publication_authorized: false, results };
await writeFile(target, JSON.stringify(result, null, 2)+"\n", { flag: "wx" });
process.stdout.write(JSON.stringify({ status: result.status, results: results.map(({file,counts,passed}) => ({file,counts,passed})) })+"\n");
process.exitCode = accepted ? 0 : 2;
