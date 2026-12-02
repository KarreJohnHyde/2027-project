"""Read-only Blender source audit. Run with Blender --disable-autoexec --python this-file.

No save, bake, decimation, remesh, modifier application or export is performed.
Renderer batching is verified separately without changing source anatomy.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys


def finite_bounds(points):
    values = [list(map(float, point)) for point in points]
    if not values or any(len(point)!=3 or not all(math.isfinite(x) for x in point) for point in values):
        raise ValueError("NONFINITE_OR_EMPTY_GEOMETRY_BOUNDS")
    return {"min": [min(p[i] for p in values) for i in range(3)], "max": [max(p[i] for p in values) for i in range(3)]}


def audit():
    import bpy
    from mathutils import Vector
    source = Path(bpy.data.filepath)
    with source.open("rb") as handle: digest = hashlib.file_digest(handle,"sha256").hexdigest()
    rows = []
    for obj in bpy.data.objects:
        if obj.type != "MESH": continue
        mesh = obj.data
        mesh.calc_loop_triangles()
        rows.append({"object_name_sha256": hashlib.sha256(obj.name.encode()).hexdigest(), "vertices": len(mesh.vertices),
                     "edges": len(mesh.edges), "polygons": len(mesh.polygons), "triangles": len(mesh.loop_triangles),
                     "materials": len(mesh.materials), "uv_layers": len(mesh.uv_layers), "modifiers": [m.type for m in obj.modifiers],
                     "shape_keys": bool(mesh.shape_keys), "negative_transform_determinant": obj.matrix_world.determinant()<0,
                     "world_bounds": finite_bounds(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)})
    images = [{"image_name_sha256": hashlib.sha256(image.name.encode()).hexdigest(), "dimensions": list(image.size),
               "packed": bool(image.packed_file), "resident_pixels": image.has_data} for image in bpy.data.images if image.type != "RENDER_RESULT"]
    return {"schema_version": "medtwin.blender-source-audit.v1", "blender_version": bpy.app.version_string,
            "source_sha256": digest, "objects": rows, "images": images,
            "units": {"system": bpy.context.scene.unit_settings.system, "scale_length": bpy.context.scene.unit_settings.scale_length},
            "totals": {"mesh_objects": len(rows), "vertices": sum(r["vertices"] for r in rows), "triangles": sum(r["triangles"] for r in rows), "materials": len(bpy.data.materials)},
            "source_modified": False, "anatomical_fidelity": "NOT_INDEPENDENTLY_VALIDATED", "rights": "NOT_GRANTED_BY_TECHNICAL_INSPECTION",
            "optimization_policy": "Keep semantic labels, morphs, transforms and texture meaning. Original geometry is never blindly decimated or merged across structures."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if args.output.exists(): raise ValueError("NEW_AUDIT_OUTPUT_REQUIRED")
    result = audit()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as handle: json.dump(result,handle,indent=2); handle.write("\n")
    print(json.dumps({"status":"SOURCE_AUDITED_UNCHANGED","totals":result["totals"]}))
