"""Audit project Markdown as evidence, never as executable instructions."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {".git", "node_modules", ".venv", "_imports", "MedTwin_Datasets", "artifacts", ".cache", "__pycache__"}
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]+)\)")
PATH = re.compile(r"`((?:backend|src|ml_training|scripts|tools|docs|model_registry|dataset_registry|public)/[^`\n]*?\.(?:py|tsx?|mjs|json|md|yml|yaml))(?::\d+)?`")
GAP = re.compile(r"\b(?:TODO|TBD|NOT_IMPLEMENTED|IMPLEMENTED_UNVERIFIED|NOT_RUN|BLOCKED[A-Z_]*|planned|unimplemented|not yet implemented|missing integration)\b", re.IGNORECASE)
LINK_CLASSES = {"LOCAL_PRIVATE_EVIDENCE", "RENAMED_OR_RELOCATED", "MISSING", "INTENTIONALLY_EXCLUDED", "RESTRICTED", "UNVERIFIED"}


def _local_target(target: str) -> str | None:
    """The local part of a Markdown link target, or None for empty, external and scheme links."""
    target = target.strip().strip("<>").split(" \"", 1)[0].split("#", 1)[0]
    if not target or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("//"):
        return None
    return target


def untracked_links(root: Path = ROOT) -> list[dict]:
    """Links in tracked Markdown whose target inside the project is not tracked by Git.

    Tracking, not presence on disk, decides: a public checkout lacks ignored local evidence, so presence would
    give different answers on different machines.
    """
    root = root.resolve()
    tracked = set(subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True)
                  .stdout.decode("utf-8").split("\0")) - {""}
    tracked_dirs = {parent.as_posix() for name in tracked for parent in Path(name).parents}
    found = set()
    for name in sorted(n for n in tracked if n.endswith(".md")):
        path = root / name
        if set(Path(name).parts) & EXCLUDED or not path.is_file() or path.is_symlink():
            continue
        for line in path.read_bytes().decode("utf-8-sig", errors="replace").splitlines():
            for raw in LINK.findall(line):
                target = _local_target(raw)
                if target is None:
                    continue
                resolved = (root / target.lstrip("/") if target.startswith("/") else path.parent / target).resolve()
                if not resolved.is_relative_to(root):
                    continue
                relative = resolved.relative_to(root).as_posix()
                if relative not in tracked and relative not in tracked_dirs:
                    found.add((name, relative, resolved.exists()))
    return [{"document": d, "target": t, "present_locally": p} for d, t, p in sorted(found)]


def check_links(root: Path, manifest: Path) -> list[str]:
    """Problems with the reviewed list of links to untracked targets; an empty list means every such link is covered.

    One list serves the private workspace and the public snapshot, whose documents differ, so an entry for a link
    that this tree does not contain is not a problem (see unused_entries).
    """
    root = root.resolve()
    entries = json.loads(manifest.read_text(encoding="utf-8"))["links"]
    current = {(link["document"], link["target"]) for link in untracked_links(root)}
    problems, seen = [], set()
    for entry in entries:
        key = (entry["document"], entry["target"])
        label = f"{key[0]} -> {key[1]}"
        if key in seen:
            problems.append(f"{label}: duplicate entry")
            continue
        seen.add(key)
        if entry["classification"] not in LINK_CLASSES:
            problems.append(f"{label}: unknown classification {entry['classification']}")
        local = root / key[1]
        if key in current and entry.get("sha256") and local.is_file() \
                and hashlib.sha256(local.read_bytes()).hexdigest() != entry["sha256"]:
            problems.append(f"{label}: the local file no longer matches its recorded SHA-256")
    problems += [f"{d} links to untracked {t} without a reviewed entry" for d, t in sorted(current - seen)]
    return problems


def unused_entries(root: Path, manifest: Path) -> list[tuple[str, str]]:
    """Reviewed entries for links that no tracked document in this tree contains."""
    current = {(link["document"], link["target"]) for link in untracked_links(root)}
    entries = json.loads(manifest.read_text(encoding="utf-8"))["links"]
    return sorted({(e["document"], e["target"]) for e in entries} - current)


def audit(root: Path = ROOT) -> dict:
    root = root.resolve()
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], check=False, capture_output=True)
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
            for link_text in LINK.findall(line):
                target = _local_target(link_text)
                if target is None:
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
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-links", type=Path, metavar="MANIFEST",
                        help="Check that every link to an untracked target has a reviewed entry in MANIFEST.")
    args = parser.parse_args()
    if args.check_links:
        problems = check_links(ROOT, args.check_links)
        print("\n".join(problems) or "Every link to an untracked target has a current reviewed entry.")
        unused = unused_entries(ROOT, args.check_links)
        if unused:
            print(f"{len(unused)} reviewed entries describe links this tree does not contain (allowed).")
        raise SystemExit(1 if problems else 0)
    if not args.output:
        parser.error("--output is required unless --check-links is given")
    result = audit()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2); handle.write("\n")
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()
