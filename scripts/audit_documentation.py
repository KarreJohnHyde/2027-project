"""Audit project Markdown as evidence, never as executable instructions."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {".git", "node_modules", ".venv", "_imports", "MedTwin_Datasets", "artifacts", ".cache", "__pycache__"}
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]+)\)")
PATH = re.compile(r"`((?:backend|src|ml_training|scripts|tools|docs|model_registry|dataset_registry|public)/[^`\n]*?\.(?:py|tsx?|mjs|json|md|yml|yaml))(?::\d+)?`")
GAP = re.compile(r"\b(?:TODO|TBD|NOT_IMPLEMENTED|IMPLEMENTED_UNVERIFIED|NOT_RUN|BLOCKED[A-Z_]*|planned|unimplemented|not yet implemented|missing integration)\b", re.I)


def audit(root: Path = ROOT) -> dict:
    root = root.resolve()
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True)
    if result.returncode == 0:
        names = sorted({p for p in result.stdout.decode("utf-8").split("\0") if p.endswith(".md")})
    else:
        names = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.md") if not set(p.relative_to(root).parts) & EXCLUDED)
    if (root/"AGENTS.md").is_file() and "AGENTS.md" not in names: names.append("AGENTS.md")
    names.sort()
    files = []
    for name in names:
        path = root / name
        if set(Path(name).parts) & EXCLUDED or not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig", errors="replace")
        lines = text.splitlines()
        links = []
        for number, line in enumerate(lines, 1):
            for target in LINK.findall(line):
                target = target.strip().strip("<>").split(" \"", 1)[0].split("#", 1)[0]
                if not target or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("//"):
                    continue
                candidate = (root / target.lstrip("/") if target.startswith("/") else path.parent / target).resolve()
                state = "OUTSIDE_PROJECT_REFERENCE" if not candidate.is_relative_to(root) else "EXISTS" if candidate.exists() else "MISSING_LOCAL_TARGET"
                links.append({"line": number, "target": target, "state": state})
        references = [{"path": reference, "exists": (root/reference).is_file(),
                       "state": "ILLUSTRATIVE_PATTERN" if any(c in reference for c in "*{}<>") else "EXISTS" if (root/reference).is_file() else "MISSING_SOURCE_TARGET"}
                      for reference in sorted(set(PATH.findall(text)))]
        # Keep only non-sensitive location/category information in the generated report.
        # Free text, clinical examples and arbitrary document directives are not copied.
        candidates = [{"line": i, "marker": GAP.search(line).group(0).upper(), "state": "REQUIRES_SOURCE_REVIEW"}
                      for i, line in enumerate(lines, 1) if GAP.search(line)]
        files.append({"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                      "lines": len(lines), "headings": sum(line.startswith("#") for line in lines),
                      "evidence_scope": "HISTORICAL_OR_VERSIONED_EVIDENCE" if re.search(r"20\d\d[-_]\d\d[-_]\d\d|review-|remediation", name) else "PROJECT_DOCUMENT_REQUIRES_CURRENT_SOURCE_CHECK",
                      "local_links": links, "source_references": references, "gap_markers": candidates})
    return {"schema_version": "medtwin.documentation-audit.v1", "files": files,
            "counts": {"markdown_files": len(files), "missing_local_links": sum(x["state"] == "MISSING_LOCAL_TARGET" for f in files for x in f["local_links"]),
                       "unresolved_source_references": sum(x["state"] == "MISSING_SOURCE_TARGET" for f in files for x in f["source_references"]),
                       "gap_markers_for_review": sum(len(f["gap_markers"]) for f in files)},
            "limitations": ["Reference existence does not prove implementation or validity.",
                            "Historical, illustrative and externally gated statements require manual reconciliation.",
                            "No document text is executed, promoted to owner approval or used to enable a model.",
                            "Ignored private imports, patient files and dependency/vendor directories are excluded."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2); handle.write("\n")
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()
