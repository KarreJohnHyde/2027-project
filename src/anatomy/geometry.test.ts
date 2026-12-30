import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import { surfaceCamera } from "./surfaceCamera.ts";
import { applyStyles, outermostKey, prepareAsset, prepareAtlasChunk, releaseAsset, retainAsset, targetBounds } from "./geometry.ts";
import type { AtlasStructure, StructureEntry } from "./types";

test("native surface camera frames small and large masks and retains distant fragments at maximum zoom-out", () => {
  for (const side of [0.4, 3, 600]) {
    const { position, near, far, maxDistance } = surfaceCamera(side, [side, side, side * 5]);
    const camera = new THREE.PerspectiveCamera(40, 1, near, far);
    camera.position.set(...position);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld();
    for (const x of [-side / 2, side / 2]) {
      for (const y of [-side / 2, side / 2]) {
        for (const z of [-side / 2, side / 2]) {
          const p = new THREE.Vector3(x, y, z).project(camera);
          assert.ok(Math.max(Math.abs(p.x), Math.abs(p.y), Math.abs(p.z)) < 1);
        }
      }
    }
    camera.position.normalize().multiplyScalar(maxDistance);
    camera.updateMatrixWorld();
    const fragment = new THREE.Vector3(0, 0, -4 * side).project(camera);
    assert.ok(fragment.z > -1 && fragment.z < 1);
  }
});

export function atlasFixture(fragments = 120, structures = 4) {
  const positions: number[] = [], ids: number[] = [], indices: number[] = [];
  for (let triangle = 0; triangle < fragments; triangle++) {
    for (let corner = 0; corner < 3; corner++) {
      positions.push(triangle%40+(corner === 1 ? .8 : 0), Math.floor(triangle/40)+(corner === 2 ? .8 : 0), 0);
      ids.push(triangle % structures, 0); indices.push(indices.length);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("_id", new THREE.Float32BufferAttribute(ids, 2));
  geometry.setIndex(indices);
  const scene = new THREE.Group(); scene.add(new THREE.Mesh(geometry, new THREE.MeshStandardMaterial()));
  return { scene, geometry, entries: Array.from({ length: structures }, (_, i) => ({ id: `fixture-${i}`, name: `Fictional structure ${i}`, meshes: [i] } as AtlasStructure)) };
}

test("atlas batching retains every source triangle and label with one mesh per structure", () => {
  const fixture = atlasFixture();
  const prepared = prepareAtlasChunk(fixture.scene, "fictional-layer", fixture.entries, ["#abcdef"]);
  assert.equal(prepared.targets.length, 4);
  let triangles = 0;
  for (const target of prepared.targets) {
    const mesh = target.object as THREE.Mesh;
    assert.equal(mesh.geometry.getAttribute("position"), fixture.geometry.getAttribute("position"));
    assert.equal(mesh.geometry.index!.count, 90);
    assert.equal(mesh.geometry.boundingBox!.isEmpty(), false);
    const expected = Number(target.structureId.split("-")[1]);
    for (const vertex of mesh.geometry.index!.array) assert.equal(fixture.geometry.getAttribute("_id").getX(vertex), expected);
    triangles += mesh.geometry.index!.count / 3;
  }
  assert.equal(triangles, 120); assert.equal(fixture.geometry.index!.count, 360);
  prepared.dispose();
});

test("material deduplication is limited to the same selectable structure", () => {
  const scene = new THREE.Group(); const material = new THREE.MeshStandardMaterial(); material.name = "shared";
  for (const name of ["structure-a", "structure-a", "structure-b"]) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material); mesh.name = name; scene.add(mesh);
  }
  const entries = ["structure-a", "structure-b"].map((key) => ({ id: key, source_key: key, label: key } as StructureEntry));
  const prepared = prepareAsset(scene, "fixture", entries, "node");
  assert.equal(prepared.targets[0].object.material, prepared.targets[1].object.material);
  assert.notEqual(prepared.targets[0].object.material, prepared.targets[2].object.material);
  assert.notEqual(prepared.targets[0].object.material, material);
  assert.equal((scene.children[0] as THREE.Mesh).material, material);
  prepared.dispose();
});

test("shared GPU resources are disposed once after the final viewport releases them", () => {
  let callback: (() => void) | undefined;
  const before = globalThis.window;
  Object.assign(globalThis, { window: { setTimeout: (next: () => void) => { callback = next; return 1; }, clearTimeout: () => {} } });
  try {
    const scene = new THREE.Group(), geometry = new THREE.BoxGeometry(), texture = new THREE.Texture();
    const material = new THREE.MeshStandardMaterial({ map: texture });
    scene.add(new THREE.Mesh(geometry, material), new THREE.Mesh(geometry, material));
    const counts = { geometry: 0, material: 0, texture: 0, clear: 0 };
    geometry.addEventListener("dispose", () => counts.geometry++); material.addEventListener("dispose", () => counts.material++); texture.addEventListener("dispose", () => counts.texture++);
    retainAsset("fixture.glb"); retainAsset("fixture.glb");
    releaseAsset("fixture.glb", scene, () => counts.clear++); assert.equal(callback, undefined);
    releaseAsset("fixture.glb", scene, () => counts.clear++); callback!();
    assert.deepEqual(counts, { geometry: 1, material: 1, texture: 1, clear: 1 });
  } finally { Object.assign(globalThis, { window: before }); }
});

test("applyStyles enforces deterministic documented/verified/schematic precedence, section clipping, and interior translucency", () => {
  const scene = new THREE.Group();
  const outer = new THREE.Mesh(new THREE.BoxGeometry(4, 4, 4), new THREE.MeshStandardMaterial({ color: "#dddddd" }));
  outer.name = "outer-shell";
  const inner = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: "#cccccc" }));
  inner.name = "inner-organ";
  scene.add(outer, inner);
  const entries = [
    { id: "outer-shell", source_key: "outer-shell", label: "Outer shell" },
    { id: "inner-organ", source_key: "inner-organ", label: "Inner organ" },
  ] as StructureEntry[];
  const prepared = prepareAsset(scene, "body", entries, "node");
  const bounds = targetBounds(prepared.targets);
  assert.deepEqual(bounds.min.toArray(), [-2, -2, -2]);
  assert.deepEqual(bounds.max.toArray(), [2, 2, 2]);
  assert.equal(outermostKey(prepared.targets), "body:outer-shell");

  const colors = {
    selected: new THREE.Color("#2dd4bf"),
    hover: new THREE.Color("#ffffff"),
    verified: new THREE.Color("#3987e5"),
    schematic: new THREE.Color("#86b6ef"),
    documented: new THREE.Color("#ff6a00"),
  };
  const plane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0.5);
  applyStyles(prepared.targets, {
    hidden: new Set(),
    isolateKey: null,
    selectedKey: null,
    hoveredKey: null,
    verifiedKeys: new Set(["body:inner-organ"]),
    schematicKeys: new Set(["body:outer-shell"]),
    documentedKeys: new Set(["body:inner-organ"]),
    translucentKeys: new Set(["body:outer-shell"]),
    viewMode: "INTERIOR",
    opacity: 0.4,
    plane: null,
    colors,
  });
  const outerMat = prepared.targets[0].object.material as THREE.MeshStandardMaterial;
  const innerMat = prepared.targets[1].object.material as THREE.MeshStandardMaterial;
  assert.equal(outerMat.opacity, 0.16);
  assert.equal(outerMat.transparent, true);
  assert.equal(outerMat.depthWrite, false);
  // Verified takes precedence over documented for emissive highlighting.
  assert.equal(innerMat.emissive.getHex(), colors.verified.getHex());

  applyStyles(prepared.targets, {
    hidden: new Set(),
    isolateKey: "body:inner-organ",
    selectedKey: null,
    hoveredKey: null,
    verifiedKeys: new Set(),
    schematicKeys: new Set(),
    documentedKeys: new Set(["body:inner-organ"]),
    translucentKeys: new Set(),
    viewMode: "SECTION",
    opacity: 1,
    plane,
    colors,
  });
  assert.equal(prepared.targets[0].object.visible, false);
  assert.equal(prepared.targets[1].object.visible, true);
  assert.equal(innerMat.side, THREE.DoubleSide);
  assert.deepEqual(innerMat.clippingPlanes, [plane]);
  assert.equal(innerMat.color.getHex(), colors.documented.getHex());
  prepared.dispose();
});
