function multiply(a, b) {
  const out = new Array(16).fill(0);
  for (let column = 0; column < 4; column++) for (let row = 0; row < 4; row++)
    for (let k = 0; k < 4; k++) out[column * 4 + row] += a[k * 4 + row] * b[column * 4 + k];
  return out;
}

function point(matrix, p) {
  return [0, 1, 2].map(r => matrix[r] * p[0] + matrix[4 + r] * p[1] + matrix[8 + r] * p[2] + matrix[12 + r]);
}

// Generic glTF bounds omit skinning. Compare rendered surface coordinates using
// joint world matrices and inverse bind matrices; do not apply mesh transforms twice.
export function surfaceBounds(document) {
  const bounds = { min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] };
  const identity = [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
  for (const node of document.getRoot().listNodes()) {
    const mesh = node.getMesh(); if (!mesh) continue;
    const skin = node.getSkin();
    const matrices = skin?.listJoints().map((joint, i) => multiply(joint.getWorldMatrix(), skin.getInverseBindMatrices()?.getElement(i, []) ?? identity));
    for (const primitive of mesh.listPrimitives()) {
      const positions = primitive.getAttribute("POSITION"); if (!positions) continue;
      const indices = primitive.getIndices();
      const used = indices ? new Set(Array.from(indices.getArray())) : Array.from({length: positions.getCount()}, (_, i) => i);
      const weights = node.getWeights().length ? node.getWeights() : mesh.getWeights();
      for (const index of used) {
        const p = positions.getElement(index, []);
        primitive.listTargets().forEach((target, i) => {
          const delta = target.getAttribute("POSITION");
          if (delta && weights[i]) delta.getElement(index, []).forEach((v, axis) => p[axis] += v * weights[i]);
        });
        let world;
        if (skin) {
          world = [0,0,0]; let total = 0;
          for (let set = 0; primitive.getAttribute(`JOINTS_${set}`); set++) {
            const joint = primitive.getAttribute(`JOINTS_${set}`).getElement(index, []);
            const weight = primitive.getAttribute(`WEIGHTS_${set}`).getElement(index, []);
            joint.forEach((id, i) => { if (weight[i]) {
              if (!matrices[id]) throw new Error("INVALID_SKIN_JOINT_INDEX");
              const v = point(matrices[id], p); total += weight[i];
              v.forEach((x, axis) => world[axis] += weight[i] * x);
            }});
          }
          if (Math.abs(total - 1) > 1e-3) throw new Error("SKIN_WEIGHTS_NOT_NORMALIZED");
        } else world = point(node.getWorldMatrix(), p);
        world.forEach((v, axis) => { if (!Number.isFinite(v)) throw new Error("NONFINITE_SURFACE"); bounds.min[axis] = Math.min(bounds.min[axis], v); bounds.max[axis] = Math.max(bounds.max[axis], v); });
      }
    }
  }
  return bounds;
}

