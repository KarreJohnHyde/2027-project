import assert from "node:assert/strict";
import test from "node:test";
import { Document } from "@gltf-transform/core";
import { surfaceBounds } from "./surface-bounds.mjs";

test("skinned bounds use joint world and inverse bind transforms without a second mesh transform", () => {
  const d=new Document(),buffer=d.createBuffer(),scene=d.createScene();
  const attribute=(type,array)=>d.createAccessor().setType(type).setArray(array).setBuffer(buffer);
  const p=d.createPrimitive().setAttribute("POSITION",attribute("VEC3",new Float32Array([0,0,0,1,0,0,0,1,0])))
    .setAttribute("JOINTS_0",attribute("VEC4",new Uint16Array(12)))
    .setAttribute("WEIGHTS_0",attribute("VEC4",new Float32Array([1,0,0,0,1,0,0,0,1,0,0,0])));
  const joint=d.createNode("bone").setTranslation([5,0,0]);scene.addChild(joint);
  const skin=d.createSkin().addJoint(joint).setInverseBindMatrices(attribute("MAT4",new Float32Array([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1])));
  const mesh=d.createMesh().addPrimitive(p);scene.addChild(d.createNode("surface").setMesh(mesh).setSkin(skin).setTranslation([10,0,0]));
  assert.deepEqual(surfaceBounds(d),{min:[5,0,0],max:[6,1,0]});
  p.getAttribute("WEIGHTS_0").setElement(0,[0,0,0,0]);
  assert.throws(()=>surfaceBounds(d),/SKIN_WEIGHTS_NOT_NORMALIZED/);
});

test("morph weights and static object transforms are included in visible bounds",()=>{
  const d=new Document(),buffer=d.createBuffer(),scene=d.createScene();
  const attribute=array=>d.createAccessor().setType("VEC3").setArray(new Float32Array(array)).setBuffer(buffer);
  const target=d.createPrimitiveTarget().setAttribute("POSITION",attribute([2,0,0,2,0,0,2,0,0]));
  const primitive=d.createPrimitive().setAttribute("POSITION",attribute([0,0,0,1,0,0,0,1,0])).addTarget(target);
  const mesh=d.createMesh().addPrimitive(primitive).setWeights([.5]);scene.addChild(d.createNode().setMesh(mesh).setTranslation([3,0,0]));
  assert.deepEqual(surfaceBounds(d),{min:[4,0,0],max:[5,1,0]});
});
