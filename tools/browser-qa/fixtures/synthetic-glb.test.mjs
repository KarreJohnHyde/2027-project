import assert from "node:assert/strict";
import test from "node:test";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { syntheticGlb } from "./synthetic-glb.mjs";

test("original CC0 software fixture parses as labelled glTF geometry without external resources", async () => {
  const bytes = syntheticGlb();
  const model = await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), "");
  const meshes = [];
  model.scene.traverse((object) => { if (object.isMesh) meshes.push(object); });
  assert.equal(meshes.length, 1);
  assert.equal(meshes[0].name, "synthetic_triangle");
  assert.equal(meshes[0].geometry.attributes.position.count, 3);
  assert.deepEqual(bytes, syntheticGlb(), "deterministic bytes");
  assert.equal(bytes.readUInt32LE(8), bytes.length);
});
