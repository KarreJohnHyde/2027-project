"""Versioned local Blender derivatives. Originals and publication manifests are never saved.

Run: blender --background --disable-autoexec --python-exit-code 1 source.blend --python this.py --
     --output NEW_DIRECTORY --local-processing-attested [--bake-static-pbr] [--preview-ratio .5]
PBR baking supports opaque static Principled surfaces only; unsupported materials fail explicitly.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys


def digest(path):
    with Path(path).open("rb") as handle: return hashlib.file_digest(handle,"sha256").hexdigest()


def triangles(objects):
    import bpy
    total = 0
    graph = bpy.context.evaluated_depsgraph_get()
    for obj in objects:
        evaluated = obj.evaluated_get(graph); mesh = evaluated.to_mesh()
        try: mesh.calc_loop_triangles(); total += len(mesh.loop_triangles)
        finally: evaluated.to_mesh_clear()
    return total


def export_surfaces(scene):
    """Match Blender's glTF exclusion of bone display widgets, not anatomical meshes."""
    shapes={bone.custom_shape for obj in scene.objects if obj.type=="ARMATURE" for bone in obj.pose.bones if bone.custom_shape}
    meshes=[obj for obj in scene.objects if obj.type=="MESH"]
    controls=[obj for obj in meshes if obj in shapes]
    return [obj for obj in meshes if obj not in shapes],controls


def deformation_contract(objects):
    rows=[]
    for obj in objects:
        armatures=[m.object for m in obj.modifiers if m.type=="ARMATURE" and m.object and m.show_viewport]
        morphs=max(0,len(obj.data.shape_keys.key_blocks)-1) if obj.data.shape_keys else 0
        if armatures or morphs:
            rows.append({"object_name_sha256":hashlib.sha256(obj.name.encode()).hexdigest(),"skin_required":bool(armatures),
                         "morph_targets":morphs,"source_bones":sum(len(a.data.bones) for a in armatures)})
    return rows


def source_bounds(objects):
    import bpy
    import numpy as np
    graph=bpy.context.evaluated_depsgraph_get()
    minimum=np.full(3,np.inf); maximum=np.full(3,-np.inf)
    scale=bpy.context.scene.unit_settings.scale_length
    for obj in objects:
        evaluated=obj.evaluated_get(graph)
        mesh=evaluated.to_mesh()
        try:
            # Rotating a local AABB gives a loose world AABB. Match the GLTF
            # checker's actual referenced vertices, including object transforms.
            if not mesh.loops: continue
            positions=np.empty(len(mesh.vertices)*3,dtype=np.float32)
            mesh.vertices.foreach_get("co",positions)
            indices=np.empty(len(mesh.loops),dtype=np.int32)
            mesh.loops.foreach_get("vertex_index",indices)
            used=np.zeros(len(mesh.vertices),dtype=bool); used[indices]=True
            matrix=np.asarray(evaluated.matrix_world,dtype=np.float64)
            world=positions.reshape(-1,3)[used]@matrix[:3,:3].T+matrix[:3,3]
            points=world[:,[0,2,1]]*np.asarray([scale,scale,-scale])
            minimum=np.minimum(minimum,points.min(axis=0)); maximum=np.maximum(maximum,points.max(axis=0))
        finally: evaluated.to_mesh_clear()
    if not np.isfinite([minimum,maximum]).all(): raise ValueError("FINITE_SOURCE_SURFACE_BOUNDS_REQUIRED")
    return {"min":minimum.tolist(),"max":maximum.tolist()}


def export(path):
    import bpy
    bpy.ops.export_scene.gltf(filepath=str(path),export_format="GLB",export_cameras=False,export_lights=False,
                              export_animations=True,export_morph=True,export_skins=True,export_apply=False,
                              export_current_frame=True,export_rest_position_armature=False)
    if not path.is_file(): raise ValueError("GLB_EXPORT_NOT_CREATED")


def bake(objects, folder, size):
    import bpy
    if any(obj.data.shape_keys or any(mod.type=="ARMATURE" for mod in obj.modifiers) for obj in objects):
        raise ValueError("PBR_BAKE_REQUIRES_STATIC_OPAQUE_PRINCIPLED_GEOMETRY")
    materials = {material for obj in objects for material in obj.data.materials if material}
    if not materials or any(not obj.data.uv_layers for obj in objects): raise ValueError("PBR_BAKE_REQUIRES_SOURCE_UVS_AND_MATERIALS")
    for material in materials:
        if not material.use_nodes: raise ValueError("PBR_BAKE_REQUIRES_NODE_MATERIALS")
        principled = [node for node in material.node_tree.nodes if node.type=="BSDF_PRINCIPLED"]
        outputs = [node for node in material.node_tree.nodes if node.type=="OUTPUT_MATERIAL" and node.is_active_output]
        if len(principled)!=1 or len(outputs)!=1 or outputs[0].inputs["Displacement"].is_linked:
            raise ValueError("PBR_SHADER_GRAPH_UNSUPPORTED")
        surface = outputs[0].inputs["Surface"]
        if not surface.is_linked or surface.links[0].from_node != principled[0]: raise ValueError("PBR_SHADER_GRAPH_UNSUPPORTED")
        for name, expected in (("Metallic",0),("Alpha",1),("Transmission Weight",0)):
            slot = principled[0].inputs.get(name)
            if slot and (slot.is_linked or abs(slot.default_value-expected)>1e-6): raise ValueError("PBR_OPAQUE_NONMETALLIC_SUBSET_REQUIRED")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
        prior = obj.data.uv_layers.active
        layer = obj.data.uv_layers.new(name="MedTwin_Baked_UV")
        obj.data.uv_layers.active = layer
        prior.active_render = True
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(island_margin=.02)
    bpy.ops.uv.pack_islands(rotate=True,margin=.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    scene = bpy.context.scene; scene.render.engine="CYCLES"; scene.cycles.device="CPU"; scene.cycles.samples=1
    images = {}
    for role, kind in (("basecolor","DIFFUSE"),("roughness","ROUGHNESS"),("normal","NORMAL")):
        image = bpy.data.images.new("MedTwin_"+role,width=size,height=size,alpha=True)
        if role != "basecolor": image.colorspace_settings.name="Non-Color"
        for material in materials:
            nodes = material.node_tree.nodes
            for node in nodes: node.select=False
            target = nodes.new("ShaderNodeTexImage"); target.image=image; target.select=True; nodes.active=target
        options = {"type":kind,"use_clear":True,"margin":4}
        if kind=="DIFFUSE": options["pass_filter"]={"COLOR"}
        bpy.ops.object.bake(**options)
        image.filepath_raw=str(folder/(role+".png")); image.file_format="PNG"; image.save(); image.pack()
        images[role]=image
    atlas = bpy.data.materials.new("MedTwin_Static_PBR_Atlas"); atlas.use_nodes=True
    nodes=atlas.node_tree.nodes; links=atlas.node_tree.links; shader=nodes.get("Principled BSDF")
    uv=nodes.new("ShaderNodeUVMap"); uv.uv_map="MedTwin_Baked_UV"
    for role, slot in (("basecolor","Base Color"),("roughness","Roughness"),("normal","Normal")):
        texture=nodes.new("ShaderNodeTexImage"); texture.image=images[role]; links.new(uv.outputs["UV"],texture.inputs["Vector"])
        if role=="normal":
            normal=nodes.new("ShaderNodeNormalMap"); normal.uv_map="MedTwin_Baked_UV"
            links.new(texture.outputs["Color"],normal.inputs["Color"]); links.new(normal.outputs["Normal"],shader.inputs[slot])
        else: links.new(texture.outputs["Color"],shader.inputs[slot])
    for obj in objects:
        # Mesh/node names remain the semantic boundary. Shader slots share one atlas.
        for index in range(len(obj.data.materials)): obj.data.materials[index]=atlas
        obj.data.uv_layers["MedTwin_Baked_UV"].active_render=True
    return {"roles":list(images),"resolution":[size,size],"source_material_count":len(materials),"atlas_material_count":1,
            "geometry_changed":False,"independent_render_fidelity_verified":False}


def preview(objects, ratio, max_error):
    import bpy
    from mathutils.bvhtree import BVHTree
    graph=bpy.context.evaluated_depsgraph_get(); worst=0; samples=0
    for obj in objects:
        if obj.data.shape_keys or any(mod.type=="ARMATURE" for mod in obj.modifiers): raise ValueError("DEFORMABLE_PREVIEW_REQUIRES_SEPARATE_REVIEW")
        original=obj.evaluated_get(graph); mesh=original.to_mesh()
        try: points=[mesh.vertices[i].co.copy() for i in range(0,len(mesh.vertices),max(1,len(mesh.vertices)//256))]
        finally: original.to_mesh_clear()
        original_bvh=BVHTree.FromObject(obj,graph)
        modifier=obj.modifiers.new("MedTwin_Preview_Decimation","DECIMATE"); modifier.ratio=ratio
        bpy.context.view_layer.update(); graph=bpy.context.evaluated_depsgraph_get()
        derived_bvh=BVHTree.FromObject(obj,graph)
        evaluated=obj.evaluated_get(graph); reduced=evaluated.to_mesh()
        try: reduced_points=[reduced.vertices[i].co.copy() for i in range(0,len(reduced.vertices),max(1,len(reduced.vertices)//256))]
        finally: evaluated.to_mesh_clear()
        diagonal=max((sum(value*value for value in obj.dimensions))**.5,1e-12)
        for collection,tree in ((points,derived_bvh),(reduced_points,original_bvh)):
            for point in collection:
                nearest=tree.find_nearest(point)
                if nearest is None or nearest[0] is None: raise ValueError("PREVIEW_SURFACE_UNAVAILABLE")
                distance=(obj.matrix_world.to_3x3()@(point-nearest[0])).length/diagonal
                worst=max(worst,distance); samples+=1
    return {"sampled_bidirectional_relative_error":worst,"surface_samples":samples,"declared_maximum_relative_error":max_error,
            "within_sampled_error_budget":worst<=max_error,"full_hausdorff_or_anatomical_validation":False}


def main():
    import bpy
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--local-processing-attested",action="store_true")
    parser.add_argument("--bake-static-pbr",action="store_true")
    parser.add_argument("--atlas-size",type=int,default=1024,choices=[256,512,1024,2048])
    parser.add_argument("--preview-ratio",type=float)
    parser.add_argument("--maximum-relative-error",type=float,default=.005)
    args=parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    source=Path(bpy.data.filepath).resolve(); output=args.output.resolve()
    root=Path(__file__).resolve().parents[1]
    if not args.local_processing_attested or not source.is_file() or output.exists() or output.is_relative_to(root/"public"):
        raise ValueError("ATTESTED_LOCAL_PROCESSING_AND_NEW_NONPUBLIC_OUTPUT_REQUIRED")
    if args.preview_ratio is not None and not .1<=args.preview_ratio<1: raise ValueError("BOUNDED_PREVIEW_RATIO_REQUIRED")
    if not 0<args.maximum_relative_error<=.05: raise ValueError("BOUNDED_SURFACE_ERROR_REQUIRED")
    before=digest(source); objects,rig_controls=export_surfaces(bpy.context.scene)
    if not objects: raise ValueError("NO_MESH_OBJECTS")
    output.mkdir(parents=True,exist_ok=False)
    bpy.context.scene.render.image_settings.file_format="PNG"
    stats={"schema_version":"medtwin.blender-derivative.v1","source_sha256":before,"blender_version":bpy.app.version_string,
           "source_bounds_gltf_m":source_bounds(objects),"source_scene_scale_length":bpy.context.scene.unit_settings.scale_length,
           "source_frame":bpy.context.scene.frame_current,"armature_default_pose":"CURRENT_SOURCE_FRAME_WITH_SKINS_AND_ANIMATION_PRESERVED",
           "original_triangles":triangles(objects),"original_meshes":len(objects),"generic_reference_only":True,
           "source_all_mesh_triangles":triangles([*objects,*rig_controls]),
           "excluded_rig_display_widgets":[{"object_name_sha256":hashlib.sha256(o.name.encode()).hexdigest(),"triangles":triangles([o]),"reason":"BONE_CUSTOM_DISPLAY_SHAPE_NOT_EXPORTED_BY_BLENDER_GLTF"} for o in rig_controls],
           "deformation_contract":deformation_contract(objects),
           "publication_authorized":False,"anatomical_fidelity_approved":False,"semantic_object_name_hashes":[hashlib.sha256(o.name.encode()).hexdigest() for o in objects]}
    if args.bake_static_pbr: stats["pbr_atlas"]=bake(objects,output,args.atlas_size)
    export(output/"standard.glb"); stats["standard_triangles"]=triangles(objects)
    if stats["standard_triangles"] != stats["original_triangles"]: raise ValueError("STANDARD_GEOMETRY_CHANGED")
    if args.preview_ratio is not None:
        if any(o.data.shape_keys or any(mod.type=="ARMATURE" for mod in o.modifiers) for o in objects):
            shutil.copyfile(output/"standard.glb",output/"preview.glb")
            stats["preview"]={"status":"FULL_FIDELITY_DEFORMABLE_PREVIEW","within_sampled_error_budget":True,
                              "triangles":stats["original_triangles"],"geometry_changed":False,"requested_ratio":args.preview_ratio,"effective_ratio":1.0,
                              "reason":"Exact standard GLB copy retains skins, morphs and animation. No rigged surface is simplified."}
        else:
            stats["preview"]=preview(objects,args.preview_ratio,args.maximum_relative_error)
            # Export evaluated decimation while preserving object names and transforms.
            bpy.ops.export_scene.gltf(filepath=str(output/"preview.glb"),export_format="GLB",export_apply=True,export_animations=False)
            stats["preview"]["triangles"]=triangles(objects)
    stats["original_unchanged"]=digest(source)==before
    if not stats["original_unchanged"]: raise ValueError("ORIGINAL_SOURCE_CHANGED")
    stats["outputs"]={p.name:{"sha256":digest(p),"bytes":p.stat().st_size} for p in output.iterdir() if p.is_file()}
    stats["status"]="TECHNICAL_DERIVATIVE_REQUIRES_REVIEW"
    with (output/"build.json").open("x",encoding="utf-8") as handle: json.dump(stats,handle,indent=2)
    print(json.dumps({"status":stats["status"],"original_triangles":stats["original_triangles"],"standard_triangles":stats["standard_triangles"]}))
    if stats.get("preview",{}).get("within_sampled_error_budget") is False: raise SystemExit(2)


if __name__=="__main__": main()
