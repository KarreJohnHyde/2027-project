"""Offline software checks for the optional fusion and 2D/3D research stack, plus a dependency reconciliation.

Synthetic inputs prove execution only. No clinical predictions or validation claims.
--require-pretrained additionally requires the verified local BiomedCLIP checkpoint.

Capability checks (each runs on its own and is reported separately; the assertions are the 2026-11-07 ones):
kornia identity warp, highdicom pixel-to-reference transform, torchio spacing/label resampling, marching-cubes GLB
mesh, lossless DICOM codec round trips, diffdrr projection and pose gradients, and the BiomedCLIP encoders.

Dependency reconciliation. Every entry of the 2026-11-07 inventory (artifacts/audits/installed-after-2026-11-07.txt)
is reported as UNCHANGED, VERSION_CHANGED or REMOVED, with whether the current declared runtime requires it and which
executed capabilities depend on it; distributions installed since are listed separately. The declared runtime is
backend/requirements.txt (core), backend/requirements-multimodal.txt with its lock (this stack),
backend/requirements-third-party.txt (third-party research models) and one of the torch variants
(requirements-ml.txt or requirements-local-gpu.txt), expanded through installed package metadata.

Status: FAILED when any capability fails, or a core or multimodal requirement is missing or outside its declared
version; PASSED_WITH_UNAVAILABLE_CAPABILITY when a capability fails only in the exact way an owner decision declared
unavailable (KNOWN_UNAVAILABLE); PASSED_WITH_HISTORICAL_DRIFT when the only differences are with the 2026-11-07
environment; PASSED otherwise.
Nothing is installed, upgraded or downgraded. The 2026-11-07 inventory and result stay untouched: the result is
written to artifacts/audits/multimodal-stack-<UTC date>.json (or --output), never over the historical record.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, distributions, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
HISTORICAL_INVENTORY = ROOT / "artifacts/audits/installed-after-2026-11-07.txt"
HISTORICAL_RESULT = ROOT / "artifacts/audits/multimodal-stack-2026-11-07.json"
DECLARED = {"core_runtime": [BACKEND / "requirements.txt"], "multimodal_stack": [BACKEND / "requirements-multimodal.txt"],
            "third_party_research": [BACKEND / "requirements-third-party.txt"]}
TORCH_VARIANTS = [BACKEND / "requirements-ml.txt", BACKEND / "requirements-local-gpu.txt"]
STRICT_SETS = ("core_runtime", "multimodal_stack")
# Distributions each capability imports directly; their installed dependency closure is what the capability exercises.
CAPABILITY_ROOTS = {
    "kornia_identity_warp": ["kornia", "torch"],
    "dicom_pixel_to_3d_reference": ["highdicom", "numpy"],
    "torchio_spacing_and_label_resampling": ["torchio", "torch", "numpy"],
    "native_frame_mesh_glb": ["scikit-image", "trimesh", "numpy"],
    "dicom_lossless_round_trips": ["pydicom", "pylibjpeg", "pylibjpeg-libjpeg", "pylibjpeg-openjpeg", "numpy"],
    "diffdrr_projection_and_pose_gradients": ["diffdrr", "torchio", "torch"],
    "biomedclip_encoders": ["open-clip-torch", "transformers", "torch", "pillow"],
}
SELECTED_VERSIONS = ["torchio", "kornia", "trimesh", "highdicom", "open-clip-torch", "pylibjpeg", "pylibjpeg-libjpeg",
                     "pylibjpeg-openjpeg", "diffdrr", "google-crc32c"]
# Owner decision 2026-11-15: BiomedCLIP text encoding is unavailable under transformers 5. open-clip-torch 3.2.0's
# Hugging Face tokenizer calls batch_encode_plus, which transformers 5 removed (transformers 5.22.2 is declared for
# RadGraph in requirements-third-party.txt). No application code imports BiomedCLIP. The check still runs; only this
# exact failure under these exact versions is recorded as UNAVAILABLE. Any other failure, or this one under other
# versions, is still FAILED, and a passing run under these versions is reported as passing.
KNOWN_UNAVAILABLE = {
    "biomedclip_encoders": {
        "decision": "owner, 2026-11-15: mark the capability unavailable rather than change package versions",
        "applies_when": {"transformers": ">=5", "open-clip-torch": "==3.2.0"},
        "error_contains": "batch_encode_plus",
        "reason": "open-clip-torch 3.2.0 tokenizer calls batch_encode_plus, removed in transformers 5; no application code uses BiomedCLIP.",
    },
}


def known_unavailable(capability: str, result: dict) -> dict | None:
    """The owner-declared unavailability that explains this failure, if its versions and error both match."""
    from packaging.specifiers import SpecifierSet
    entry = KNOWN_UNAVAILABLE.get(capability)
    if not entry or result.get("reason") != "FUNCTIONAL_ERROR" or entry["error_contains"] not in (result.get("error") or ""):
        return None
    for name, spec in entry["applies_when"].items():
        installed = current_version(name)
        if installed is None or not SpecifierSet(spec).contains(installed, prereleases=True):
            return None
    return entry


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_distributions() -> dict[str, dict]:
    found = {}
    for dist in distributions():
        name = dist.metadata["Name"]
        if name:
            found.setdefault(normalize(name), {"name": name, "version": dist.version, "requires": dist.requires or []})
    return found


def current_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def parse_requirement_file(path: Path, seen: set | None = None) -> list[str]:
    """Requirement strings from a pip requirements file, following -r includes; comments and options dropped."""
    seen = set() if seen is None else seen
    if path in seen or not path.is_file():
        return []
    seen.add(path)
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("-r ", "--requirement ")):
            lines += parse_requirement_file(path.parent / line.split(None, 1)[1].strip(), seen)
        elif not line.startswith("-"):
            lines.append(line)
    return lines


def parse_requirement(text: str):
    from packaging.requirements import InvalidRequirement, Requirement
    try:
        return Requirement(text)
    except InvalidRequirement:
        return None


def marker_applies(requirement, extras) -> bool:
    if requirement.marker is None:
        return True
    try:
        return any(requirement.marker.evaluate({"extra": extra}) for extra in [""] + sorted(extras))
    except Exception:  # an unevaluable marker is not counted as a requirement
        return False


def closure(roots: list[tuple[str, set]], installed: dict[str, dict]) -> set[str]:
    """Normalized names reachable from the roots through installed Requires-Dist metadata (includes names not installed)."""
    reached, stack = set(), list(roots)
    while stack:
        name, extras = stack.pop()
        key = normalize(name)
        if key in reached:
            continue
        reached.add(key)
        for text in (installed.get(key) or {}).get("requires", []):
            requirement = parse_requirement(text)
            if requirement is not None and marker_applies(requirement, extras):
                stack.append((requirement.name, set(requirement.extras)))
    return reached


def declared_requirements(installed: dict[str, dict]) -> dict:
    """Declared requirement checks per set, plus the torch variant accepted if any variant pin matches."""
    sets = {}
    for set_name, files in DECLARED.items():
        rows = []
        for path in files:
            for text in parse_requirement_file(path):
                requirement = parse_requirement(text)
                if requirement is None or not marker_applies(requirement, set()):
                    continue
                have = (installed.get(normalize(requirement.name)) or {}).get("version")
                status = ("MISSING" if have is None else
                          "SATISFIED" if requirement.specifier.contains(have, prereleases=True) or not str(requirement.specifier) else "VERSION_MISMATCH")
                rows.append({"name": requirement.name, "declared": str(requirement.specifier) or "(any)", "extras": sorted(requirement.extras),
                             "installed": have, "status": status, "source": path.relative_to(ROOT).as_posix()})
        sets[set_name] = rows
    torch_pins = [(path.relative_to(ROOT).as_posix(), requirement) for path in TORCH_VARIANTS for text in parse_requirement_file(path)
                  if (requirement := parse_requirement(text)) is not None and normalize(requirement.name) == "torch"]
    have = (installed.get("torch") or {}).get("version")
    matched = [source for source, requirement in torch_pins if have and requirement.specifier.contains(have, prereleases=True)]
    sets["torch_variant"] = [{"name": "torch", "declared": " or ".join(f"{r.specifier} ({s})" for s, r in torch_pins), "installed": have,
                              "status": "MISSING" if have is None else "SATISFIED" if matched else "VERSION_MISMATCH",
                              "matched_variant": matched[0] if matched else None}]
    return sets


def reconcile(installed: dict[str, dict], declared: dict, capability_closures: dict[str, set]) -> dict:
    historical = {}
    for line in HISTORICAL_INVENTORY.read_text(encoding="utf-8").splitlines():
        if "==" in line:
            name, old = line.strip().split("==", 1)
            historical[name] = old
    roots = [(row["name"], set(row.get("extras", []))) for rows in declared.values() for row in rows]
    required = closure(roots, installed)
    by_set = {set_name: closure([(row["name"], set(row.get("extras", []))) for row in rows], installed) for set_name, rows in declared.items()}
    declared_status = {normalize(row["name"]): row for rows in declared.values() for row in rows}
    entries = []
    for name, old in historical.items():
        key = normalize(name)
        now = current_version(name)
        status = "UNCHANGED" if now == old else "REMOVED" if now is None else "VERSION_CHANGED"
        needed_by = sorted(set_name for set_name, names in by_set.items() if key in names)
        affects = sorted(capability for capability, names in capability_closures.items() if key in names)
        declared_row = declared_status.get(key)
        strict = any(set_name in STRICT_SETS for set_name in needed_by)
        if status == "UNCHANGED":
            disposition = "UNCHANGED"
        elif key in required and now is None:
            disposition = "MISSING_REQUIRED_DEPENDENCY"
        elif declared_row and declared_row["status"] == "VERSION_MISMATCH":
            disposition = "REQUIRED_VERSION_MISMATCH"
        elif key in required:
            disposition = "HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED" if declared_row else "HISTORICAL_DRIFT_TRANSITIVE_REQUIREMENT_PRESENT"
        else:
            disposition = "HISTORICAL_DRIFT_OPTIONAL_ABSENT" if now is None else "HISTORICAL_DRIFT_NOT_REQUIRED"
        entries.append({"name": name, "historical_version": old, "current_version": now, "status": status,
                        "required_by_current_declared_runtime": key in required, "required_by_declared_sets": needed_by,
                        "strictly_required": strict, "affects_executed_capabilities": affects, "disposition": disposition})
    historical_keys = {normalize(name) for name in historical}
    added = sorted(({"name": info["name"], "current_version": info["version"], "required_by_current_declared_runtime": key in required}
                    for key, info in installed.items() if key not in historical_keys), key=lambda row: normalize(row["name"]))
    counts = {status: sum(1 for entry in entries if entry["status"] == status) for status in ("UNCHANGED", "VERSION_CHANGED", "REMOVED")}
    inventory = HISTORICAL_INVENTORY.resolve()
    shown = inventory.relative_to(ROOT).as_posix() if inventory.is_relative_to(ROOT) else str(inventory)
    return {"historical_inventory": shown, "historical_entries": len(entries),
            "counts": {**counts, "ADDED_SINCE": len(added)}, "entries": entries, "added_since_historical_inventory": added}


# --- capability checks: the 2026-11-07 assertions, each isolated -------------------------------------------------

def check_kornia(state):
    import kornia
    import torch
    image = torch.rand(1, 1, 32, 32, device=state["device"])
    warped = kornia.geometry.transform.warp_perspective(image, torch.eye(3, device=state["device"])[None], (32, 32))
    assert torch.allclose(warped, image, atol=1e-4)
    return "PASS"


def check_highdicom(state):
    import highdicom
    import numpy as np
    to_reference = highdicom.spatial.PixelToReferenceTransformer(
        image_position=[10.0, 20.0, 30.0], image_orientation=[1.0, 0.0, 0.0, 0.0, 1.0, 0.0], pixel_spacing=[0.7, 0.8])
    reference_points = to_reference(np.array([[0, 0], [5, 6]]))
    assert np.allclose(reference_points, [[10, 20, 30], [14, 24.2, 30]])
    return "PASS"


def sphere():
    import numpy as np
    grid = np.indices((20, 20, 20)).astype(np.float32)
    return ((grid - 9.5) ** 2).sum(0) < 25


def check_torchio(state):
    import numpy as np
    import torch
    import torchio as tio
    ball = sphere()
    affine = np.diag([1.0, 2.0, 3.0, 1.0])
    subject = tio.Subject(image=tio.ScalarImage(tensor=torch.tensor(ball, dtype=torch.float32)[None], affine=affine),
                          label=tio.LabelMap(tensor=torch.tensor(ball, dtype=torch.uint8)[None], affine=affine))
    resampled = tio.Resample(2)(subject)
    assert np.allclose(resampled.image.spacing, (2, 2, 2))
    assert set(torch.unique(resampled.label.data).tolist()) <= {0, 1}
    return "PASS"


def check_mesh(state):
    import numpy as np
    import trimesh
    from skimage.measure import marching_cubes
    vertices, faces, _, _ = marching_cubes(sphere().astype(np.float32), level=0.5, spacing=(1, 2, 3))
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    glb = mesh.export(file_type="glb")
    assert glb[:4] == b"glTF" and len(mesh.faces) > 0
    return {"vertices": len(vertices), "faces": len(faces), "bytes": len(glb)}


def check_codecs(state):
    import numpy as np
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, JPEG2000Lossless, JPEGLSLossless
    pixels = np.arange(64 * 64, dtype=np.uint16).reshape(64, 64)
    checks = []
    for syntax in (JPEGLSLossless, JPEG2000Lossless):
        ds = Dataset()
        ds.file_meta = FileMetaDataset()
        ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds.Rows, ds.Columns = pixels.shape
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated = ds.BitsStored = 16
        ds.HighBit = 15
        ds.PixelRepresentation = 0
        ds.PixelData = pixels.tobytes()
        ds.compress(syntax)
        ds.decompress()
        assert np.array_equal(ds.pixel_array, pixels)
        checks.append(syntax.name)
    return checks


def check_diffdrr(state):
    import numpy as np
    import torch
    import torchio as tio
    from diffdrr.data import read
    from diffdrr.drr import DRR
    device = state["device"]
    ball = sphere()
    ct = np.full((20, 20, 20), -1000, dtype=np.float32)
    ct[ball] = 50
    ct[7:13, 7:13, 7:13] = 500
    ct[8:12, 8:12, 8:12] = 1200
    ct_subject = read(tio.ScalarImage(tensor=torch.tensor(ct)[None], affine=np.eye(4)), orientation="AP")
    renderer = DRR(ct_subject, sdd=1020, height=32, delx=2, renderer="trilinear").to(device)
    rotations = torch.tensor([[torch.pi / 2 + 0.01, 0.02, 0.03]], device=device, requires_grad=True)
    translations = torch.tensor([[0.0, 850.0, 0.0]], device=device, requires_grad=True)
    projection = renderer(rotations, translations, parameterization="euler_angles", convention="ZXY")
    assert projection.shape == (1, 1, 32, 32) and torch.isfinite(projection).all()
    assert projection.max() > 0
    projection.square().mean().backward()
    assert rotations.grad is not None and torch.isfinite(rotations.grad).all()
    assert translations.grad is not None and torch.isfinite(translations.grad).all()
    return {"shape": list(projection.shape), "status": "PASS"}


def check_biomedclip(state):
    import open_clip
    import torch
    from PIL import Image
    device = state["device"]
    folder = ROOT / "artifacts/third_party/biomedclip"
    checkpoint = folder / "open_clip_pytorch_model.bin"
    if state["require_pretrained"] and not checkpoint.is_file():
        raise FileNotFoundError("BiomedCLIP checkpoint is not present (--require-pretrained)")
    configuration = json.loads((folder / "open_clip_config.json").read_text())
    cfg = copy.deepcopy(configuration["model_cfg"])
    cfg["text_cfg"].update(hf_model_name=str(folder / "text_encoder"), hf_tokenizer_name=str(folder), hf_model_pretrained=False)
    name = "medtwin_local_biomedclip"
    open_clip.factory._MODEL_CONFIGS[name] = cfg
    model, _, preprocess = open_clip.create_model_and_transforms(name, pretrained=str(checkpoint) if checkpoint.is_file() else None,
                                                               pretrained_hf=False, device=device)
    model.eval()
    tokenizer = open_clip.get_tokenizer(name)
    batch = preprocess(Image.new("RGB", (224, 224), (128, 128, 128)))[None].to(device)
    tokens = tokenizer(["a biomedical research image", "a research diagram"]).to(device)
    with torch.inference_mode():
        visual = model.encode_image(batch)
        textual = model.encode_text(tokens)
    assert visual.shape == (1, 512) and textual.shape == (2, 512)
    assert torch.isfinite(visual).all() and torch.isfinite(textual).all()
    return {"image_shape": list(visual.shape), "text_shape": list(textual.shape), "pretrained_checkpoint_loaded": checkpoint.is_file(),
            "status": "PRETRAINED_ENCODER_EXECUTED" if checkpoint.is_file() else "ARCHITECTURE_ONLY_PRETRAINED_DOWNLOAD_PENDING"}


CHECKS = {"kornia_identity_warp": check_kornia, "dicom_pixel_to_3d_reference": check_highdicom,
          "torchio_spacing_and_label_resampling": check_torchio, "native_frame_mesh_glb": check_mesh,
          "dicom_lossless_round_trips": check_codecs, "diffdrr_projection_and_pose_gradients": check_diffdrr,
          "biomedclip_encoders": check_biomedclip}


def run_capabilities(device: str, require_pretrained: bool, installed: dict[str, dict]) -> dict:
    state = {"device": device, "require_pretrained": require_pretrained}
    results = {}
    for capability, check in CHECKS.items():
        missing = [name for name in CAPABILITY_ROOTS[capability] if normalize(name) not in installed]
        if missing:
            results[capability] = {"status": "FAIL", "reason": "MISSING_REQUIRED_DEPENDENCY", "missing": missing}
            continue
        try:
            results[capability] = {"status": "PASS", "detail": check(state)}
        except Exception as exc:  # a failing check is reported, never allowed to hide the others
            results[capability] = {"status": "FAIL", "reason": "FUNCTIONAL_ERROR", "error": f"{type(exc).__name__}: {exc}",
                                   "traceback_tail": traceback.format_exc().strip().splitlines()[-4:]}
            declared = known_unavailable(capability, results[capability])
            if declared:
                results[capability].update(status="UNAVAILABLE", reason="KNOWN_INCOMPATIBILITY_DECLARED_UNAVAILABLE",
                                           declared_unavailable=declared)
    return results


def overall_status(capabilities: dict, declared: dict, reconciliation: dict):
    """FAILED for a failed capability, a strict declared requirement not satisfied, or a strictly required dependency
    missing; PASSED_WITH_HISTORICAL_DRIFT when only the 2026-11-07 comparison differs; PASSED otherwise."""
    strict_problems = [row for set_name in STRICT_SETS for row in declared.get(set_name, []) if row["status"] != "SATISFIED"]
    strict_problems += [row for row in declared.get("torch_variant", []) if row["status"] != "SATISFIED"]
    missing_required = [entry for entry in reconciliation["entries"] if entry["disposition"] == "MISSING_REQUIRED_DEPENDENCY"]
    failed_capabilities = sorted(name for name, result in capabilities.items() if result["status"] not in ("PASS", "UNAVAILABLE"))
    unavailable = [name for name, result in capabilities.items() if result["status"] == "UNAVAILABLE"]
    drift = [entry for entry in reconciliation["entries"] if entry["status"] != "UNCHANGED"]
    status = ("FAILED" if failed_capabilities or strict_problems or any(entry["strictly_required"] for entry in missing_required)
              else "PASSED_WITH_UNAVAILABLE_CAPABILITY" if unavailable else "PASSED_WITH_HISTORICAL_DRIFT" if drift else "PASSED")
    return status, failed_capabilities, strict_problems, missing_required


def verify(require_pretrained: bool = False, device: str = "cpu") -> dict:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    installed = installed_distributions()
    capability_closures = {capability: closure([(name, set()) for name in roots], installed) for capability, roots in CAPABILITY_ROOTS.items()}
    declared = declared_requirements(installed)
    reconciliation = reconcile(installed, declared, capability_closures)
    capabilities = run_capabilities(device, require_pretrained, installed)

    status, failed_capabilities, strict_problems, missing_required = overall_status(capabilities, declared, reconciliation)
    other_declared = [row for row in declared.get("third_party_research", []) if row["status"] != "SATISFIED"]
    return {
        "schema_version": "medtwin.multimodal-stack-verification.v2",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "synthetic execution checks only; no clinical validation", "device": device, "status": status,
        "capabilities": capabilities, "failed_capabilities": failed_capabilities,
        "unavailable_capabilities": {name: result["declared_unavailable"] for name, result in capabilities.items() if result["status"] == "UNAVAILABLE"},
        "versions": {name: current_version(name) for name in SELECTED_VERSIONS},
        "packages_in_environment": len(installed),
        "declared_runtime": {"strict_sets": list(STRICT_SETS), "problems_in_strict_sets": strict_problems,
                             "third_party_research_not_satisfied": other_declared,
                             "checked": {name: len(rows) for name, rows in declared.items()}},
        "dependency_reconciliation": reconciliation,
        "missing_required_dependencies": missing_required,
        "historical_record_preserved": HISTORICAL_RESULT.relative_to(ROOT).as_posix(),
        "interpretation": {"HISTORICAL_DRIFT": "differs from the 2026-11-07 environment only; current declarations are what this run checks",
                           "MISSING_REQUIRED_DEPENDENCY": "a current declared requirement (direct or transitive) is not installed",
                           "REQUIRED_VERSION_MISMATCH": "installed version is outside the current declared specifier",
                           "OPTIONAL_ABSENT": "no longer installed and not required by any current declaration",
                           "FUNCTIONAL_ERROR": "a capability check raised or failed an assertion"},
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--require-pretrained", action="store_true")
    parser.add_argument("--device", default="cpu", help="cpu (default) or cuda; the GPU is not used unless asked for")
    parser.add_argument("--output", type=Path, help="Result path (default artifacts/audits/multimodal-stack-<UTC date>.json)")
    args = parser.parse_args(argv)
    output = args.output or ROOT / f"artifacts/audits/multimodal-stack-{datetime.now(timezone.utc):%Y-%m-%d}.json"
    if output.resolve() == HISTORICAL_RESULT.resolve():
        parser.error(f"refusing to overwrite the historical record {HISTORICAL_RESULT.relative_to(ROOT)}")
    result = verify(args.require_pretrained, args.device)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    summary = {key: result[key] for key in ("status", "failed_capabilities", "device")}
    summary["unavailable_capabilities"] = sorted(result["unavailable_capabilities"])
    summary["reconciliation"] = result["dependency_reconciliation"]["counts"]
    summary["missing_required_dependencies"] = [entry["name"] for entry in result["missing_required_dependencies"]]
    summary["output"] = str(output)
    print(json.dumps(summary, indent=2), flush=True)
    return 1 if result["status"] == "FAILED" else 0


if __name__ == "__main__":
    sys.exit(main())
