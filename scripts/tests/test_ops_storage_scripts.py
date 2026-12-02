"""Guardrails of the storage audit and the safe cleanup scripts (scripts/ops), exercised on synthetic fixture folders only.

Every script run gets fixture values for TEMP, LOCALAPPDATA, APPDATA, USERPROFILE and the project root, so no test reads
or deletes anything outside its own temporary folder.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell 5.1 scripts")

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "scripts" / "ops" / "Get-MedTwinStorageAudit.ps1"
CLEANUP = ROOT / "scripts" / "ops" / "Invoke-MedTwinSafeCleanup.ps1"
OLD = time.time() - 3 * 86400


@pytest.fixture
def box(tmp_path):
    """A fake profile, temp folder and Git project. Returns a dict of paths and the environment overrides."""
    profile = tmp_path / "profile"
    paths = {"profile": profile, "local": profile / "AppData" / "Local", "roaming": profile / "AppData" / "Roaming",
             "temp": tmp_path / "temp", "project": tmp_path / "project", "logs": tmp_path / "logs", "outside": tmp_path / "outside"}
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    git = ["git", "-C", str(paths["project"]), "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    tracked = paths["project"] / ".cache" / "tracked" / "kept.txt"
    tracked.parent.mkdir(parents=True)
    tracked.write_text("tracked", encoding="utf-8")
    subprocess.run(git + ["add", "-f", str(tracked)], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "fixture"], check=True)
    age(paths["project"] / ".cache")
    env = {"TEMP": str(paths["temp"]), "TMP": str(paths["temp"]), "LOCALAPPDATA": str(paths["local"]),
           "APPDATA": str(paths["roaming"]), "USERPROFILE": str(profile)}
    return {**paths, "env": env}


def age(path: Path) -> None:
    for item in [path, *path.rglob("*")]:
        os.utime(item, (OLD, OLD))


def make(base: Path, files: dict[str, int]) -> Path:
    for relative, size in files.items():
        target = base / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * size)
    age(base)
    return base


def junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def powershell(script: Path, box: dict, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script), *map(str, args)],
                          capture_output=True, text=True, timeout=300, env={**os.environ, **box["env"]})


def cleanup(box: dict, items: list[dict], *flags) -> list[dict]:
    manifest = box["logs"] / f"approval-{time.monotonic_ns()}.json"
    manifest.write_text(json.dumps({"schema": "medtwin.cleanup-approval.v1", "approved_by": "fixture owner",
                                    "approved_utc": "2026-11-22T00:00:00Z", "items": items}), encoding="utf-8")
    completed = powershell(CLEANUP, box, "-Manifest", manifest, "-LogDir", box["logs"], "-ProjectRoot", box["project"], *flags)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    log_line = [line for line in completed.stdout.splitlines() if line.startswith("Log: ")][-1]
    log = json.loads(Path(log_line[5:]).read_text(encoding="utf-8-sig"))
    assert log["mode"] == ("EXECUTE" if "-Execute" in flags else "DRY_RUN")
    return log["items"]


def item(path: Path, approved_bytes: int, cls: str = "GREEN", **extra) -> dict:
    return {"path": str(path), "category": "fixture", "class": cls, "approved_bytes": approved_bytes, **extra}


def test_audit_totals_sizes_lists_junctions_without_entering_them_and_hides_private_contents(box, tmp_path):
    tree = make(tmp_path / "tree", {"a/one.bin": 1000, "a/b/two.bin": 2000, "private/secret-name.bin": 4000})
    make(box["outside"], {"elsewhere.bin": 5000})
    junction(tree / "a" / "link", box["outside"])
    out = tmp_path / "audit"
    completed = powershell(AUDIT, box, "-Root", tree, "-OutDir", out, "-Depth", 2, "-MinDirMB", 0, "-MinFileMB", 0.000001,
                           "-ProjectRoot", box["project"], "-SummarizeOnly", tree / "private")
    assert completed.returncode == 0, completed.stdout + completed.stderr
    import csv

    rows = {row["path"]: row for row in csv.DictReader((out / "directories.csv").open(encoding="utf-8-sig"))}
    assert int(rows[str(tree)]["bytes"]) == 7000  # the junction target's 5000 bytes are not counted
    assert int(rows[str(tree / "a")]["bytes"]) == 3000
    assert int(rows[str(tree / "private")]["bytes"]) == 4000  # totalled
    large = (out / "large-files.csv").read_text(encoding="utf-8-sig")
    assert "two.bin" in large and "secret-name" not in large  # but nothing inside it is listed
    assert (out / "reparse-points.txt").read_text(encoding="utf-8-sig").strip() == str(tree / "a" / "link")
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8-sig"))
    assert summary["read_only"] is True and summary["walks"][0]["stats"]["reparse_points"] == 1


def test_dry_run_changes_nothing(box):
    target = make(box["local"] / "pip" / "Cache", {"wheels/a.whl": 3000})
    [row] = cleanup(box, [item(target, 3000)])
    assert row["outcome"] == "WOULD_DELETE" and row["bytes"] == 3000
    assert (target / "wheels" / "a.whl").exists()


def test_execute_deletes_only_the_approved_folder(box):
    approved = make(box["local"] / "pip" / "Cache", {"a.whl": 3000, "deep/b.whl": 1000})
    sibling = make(box["local"] / "pip" / "Keep", {"c.whl": 10})
    [row] = cleanup(box, [item(approved, 4000)], "-Execute")
    assert row["outcome"] == "DELETED" and row["freed_bytes"] == 4000
    assert not approved.exists() and (sibling / "c.whl").exists()
    assert not list(approved.parent.glob("~mtc-*"))


@pytest.mark.parametrize("make_path, expected", [
    (lambda b: Path(str(b["local"]) + "\\pip\\*"), "PATH_HAS_WILDCARD"),
    (lambda b: Path("relative\\cache"), "PATH_NOT_ABSOLUTE"),
    (lambda b: Path("C:\\"), "PATH_IS_DRIVE_ROOT"),
    (lambda b: Path(str(b["local"]) + "\\pip\\..\\..\\Roaming"), "PATH_HAS_PARENT_SEGMENT"),
    (lambda b: b["project"] / "artifacts" / "evidence" / "pkg", "PATH_INSIDE_PROTECTED"),
    (lambda b: b["project"] / ".git", "PATH_INSIDE_PROTECTED"),
    (lambda b: b["project"] / "_derived", "PATH_CONTAINS_PROTECTED"),
    (lambda b: b["project"], "PATH_IS_PROJECT_ROOT"),
    (lambda b: b["profile"], "PATH_IS_PROFILE_ROOT"),
    (lambda b: b["profile"] / "Downloads" / "x", "PATH_INSIDE_PROTECTED"),
    (lambda b: b["temp"] / "claude" / "session", "PATH_INSIDE_PROTECTED"),
    (lambda b: b["local"] / "Docker" / "wsl", "PATH_INSIDE_PROTECTED"),
])
def test_protected_and_malformed_paths_are_refused_even_with_execute(box, make_path, expected):
    target = make_path(box)
    if target.is_absolute() and "*" not in str(target) and len(str(target)) > 3:
        make(Path(os.path.normpath(target)), {"payload.bin": 10})
    [row] = cleanup(box, [item(target, 10)], "-Execute")
    assert row["outcome"] == "REFUSED" and row["detail"].startswith(expected), row
    if target.is_absolute() and len(str(target)) > 3 and "*" not in str(target):
        assert (Path(os.path.normpath(target)) / "payload.bin").exists()


def test_red_and_unplanned_amber_items_are_refused(box):
    red = make(box["local"] / "cache-red", {"a": 1})
    amber = make(box["local"] / "cache-amber", {"a": 1})
    planned = make(box["local"] / "cache-planned", {"a": 1})
    rows = cleanup(box, [item(red, 1, "RED"), item(amber, 1, "AMBER"), item(planned, 1, "AMBER", amber_plan="owner-approved rebuild plan")],
                   "-Execute")
    assert [row["detail"] for row in rows[:2]] == ["CLASS_RED", "CLASS_AMBER_NEEDS_PLAN_AND_ALLOWAMBER"]
    assert rows[2]["outcome"] == "REFUSED" and red.exists() and amber.exists() and planned.exists()  # no -AllowAmber
    [row] = cleanup(box, [item(planned, 1, "AMBER", amber_plan="owner-approved rebuild plan")], "-Execute", "-AllowAmber")
    assert row["outcome"] == "DELETED" and not planned.exists()


def test_a_junction_inside_an_approved_folder_is_refused_and_its_target_survives(box):
    target = make(box["local"] / "npm-cache", {"index": 100})
    make(box["outside"], {"precious.bin": 50})
    junction(target / "link", box["outside"])
    [row] = cleanup(box, [item(target, 100)], "-Execute")
    assert row["outcome"] == "REFUSED" and row["detail"].startswith("CONTAINS_REPARSE_POINT")
    assert (box["outside"] / "precious.bin").exists() and (target / "index").exists()


def test_protected_data_types_are_refused_except_in_pytest_temporary_folders(box):
    cache = make(box["local"] / "some-cache", {"model.pt": 10, "note.txt": 10})
    pytest_temp = make(box["temp"] / f"pytest-of-{os.environ['USERNAME']}" / "pytest-1", {"fixture.db": 10})
    rows = cleanup(box, [item(cache, 20), item(pytest_temp, 10)])
    assert rows[0]["outcome"] == "REFUSED" and rows[0]["detail"].startswith("CONTAINS_PROTECTED_DATA_TYPES")
    assert rows[1]["outcome"] == "WOULD_DELETE"


def test_paths_longer_than_260_characters_are_deleted_completely(box):
    # Regression (2026-11-22): renaming to "<name>.medtwin-cleanup-<stamp>" pushed deep Playwright result paths past
    # MAX_PATH, and the delete stopped part-way.
    target = box["local"] / "deep-results"
    deep = Path("\\\\?\\" + str(target))
    while len(str(deep)) < 330:
        deep = deep / ("d" * 40)
    os.makedirs(deep)
    (deep / "screen.png").write_bytes(b"x" * 10)
    for folder, _, _ in os.walk("\\\\?\\" + str(target)):
        os.utime(folder, (OLD, OLD))
    os.utime(deep / "screen.png", (OLD, OLD))
    [row] = cleanup(box, [item(target, 10)], "-Execute")
    assert row["outcome"] == "DELETED" and row["bytes"] == 10, row
    assert not target.exists() and not list(box["local"].glob("~mtc-*"))


def test_read_only_files_inside_an_approved_folder_are_deleted(box):
    # Regression (2026-11-22): Git marks object files read-only, and pytest folders holding test repositories stopped part-way.
    target = make(box["local"] / "old-session", {"repo/objects/14/4daf8a": 55, "plain.txt": 5})
    os.chmod(target / "repo" / "objects" / "14" / "4daf8a", 0o444)
    age(target)
    [row] = cleanup(box, [item(target, 60)], "-Execute")
    assert row["outcome"] == "DELETED" and "cleared read-only flag on 1 files" in row["detail"], row
    assert not target.exists()


def test_owner_accepted_protected_types_need_a_disclosure_and_cover_only_the_named_types(box):
    scratch = make(box["local"] / "e2e-scratch", {"uploads/a.dcm": 10, "e2e.db": 10})
    mixed = make(box["local"] / "mixed-scratch", {"uploads/a.dcm": 10, "weights/model.pt": 10})
    accepted = {"owner_accepted_types": [".dcm", ".db"]}
    rows = cleanup(box, [item(scratch, 20, **accepted), item(mixed, 20, **accepted, owner_disclosure="told")], "-Execute")
    assert rows[0]["outcome"] == "REFUSED"  # no disclosure recorded
    assert rows[1]["outcome"] == "REFUSED" and "1 not accepted" in rows[1]["detail"]  # .pt was not accepted
    assert (scratch / "e2e.db").exists() and (mixed / "weights" / "model.pt").exists()
    [row] = cleanup(box, [item(scratch, 20, **accepted, owner_disclosure="told: test databases and DICOM uploads")], "-Execute")
    assert row["outcome"] == "DELETED" and row["detail"].startswith("owner accepted 2") and not scratch.exists()


def test_git_tracked_content_is_refused(box):
    [row] = cleanup(box, [item(box["project"] / ".cache" / "tracked", 7)], "-Execute")
    assert row["outcome"] == "REFUSED" and row["detail"] == "CONTAINS_GIT_TRACKED_FILES (1)"
    assert (box["project"] / ".cache" / "tracked" / "kept.txt").exists()


def test_recent_grown_and_locked_folders_are_deferred_not_forced(box):
    recent = box["local"] / "recent-cache"
    recent.mkdir()
    (recent / "new.bin").write_bytes(b"x" * 10)  # written now
    grown = make(box["local"] / "grown-cache", {"big.bin": 5000})
    locked = make(box["local"] / "locked-cache", {"open.bin": 10})
    with (locked / "open.bin").open("rb"):  # an open handle, as a running program would hold
        rows = cleanup(box, [item(recent, 10), item(grown, 1000), item(locked, 10)], "-Execute", "-GrowthSlackMB", 0)
    assert [row["outcome"] for row in rows] == ["DEFERRED_RECENTLY_WRITTEN", "DEFERRED_GREW_SINCE_APPROVAL", "DEFERRED_IN_USE"]
    assert (recent / "new.bin").exists() and (grown / "big.bin").exists() and (locked / "open.bin").exists()
    assert not list(box["local"].glob("~mtc-*"))


def test_a_malformed_manifest_deletes_nothing_and_still_writes_a_log(box):
    target = make(box["local"] / "pip" / "Cache", {"a.whl": 1})
    manifest = box["logs"] / "bad.json"
    manifest.write_text(json.dumps({"schema": "other", "items": [item(target, 1)]}), encoding="utf-8")
    completed = powershell(CLEANUP, box, "-Manifest", manifest, "-LogDir", box["logs"], "-ProjectRoot", box["project"], "-Execute")
    assert completed.returncode == 2 and "MANIFEST_SCHEMA_UNSUPPORTED" in completed.stdout
    assert (target / "a.whl").exists() and list(box["logs"].glob("cleanup-execute-*.json"))
