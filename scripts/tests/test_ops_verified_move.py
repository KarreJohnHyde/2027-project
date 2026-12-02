"""scripts/ops/Move-MedTwinVerifiedCopy.ps1 on synthetic fixtures: copy, verify by SHA-256, then remove the source."""
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MOVE = ROOT / "scripts" / "ops" / "Move-MedTwinVerifiedCopy.ps1"
# A cross-volume move needs a second volume: fixtures go to the git-ignored artifacts folder on D:.
OTHER_VOLUME = Path("D:/project/artifacts/ops-test-scratch")

pytestmark = pytest.mark.skipif(os.name != "nt" or not OTHER_VOLUME.parent.exists() or Path(os.environ.get("TEMP", "C:/")).drive == "D:",
                                reason="needs Windows PowerShell 5.1, TEMP on C: and the D: project folder")


@pytest.fixture
def dest_root():
    root = OTHER_VOLUME / uuid.uuid4().hex[:8]
    root.mkdir(parents=True)
    yield root
    shutil.rmtree(root, ignore_errors=True)
    try:
        OTHER_VOLUME.rmdir()
    except OSError:
        pass


def run(source: Path, destination: Path, logs: Path, *flags) -> tuple[subprocess.CompletedProcess, dict]:
    completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(MOVE), "-Source", str(source),
                                "-Destination", str(destination), "-LogDir", str(logs), "-ApprovedBy", "fixture owner",
                                "-MinFreeAfterGB", "0", *flags], capture_output=True, text=True, timeout=300)
    log_line = [line for line in completed.stdout.splitlines() if line.startswith("Log: ")][-1]
    return completed, json.loads(Path(log_line[5:]).read_text(encoding="utf-8-sig"))


def fixture_tree(base: Path) -> dict[str, bytes]:
    contents = {"archive (1).zip": os.urandom(5000), "dist/anatomy/heart.glb": os.urandom(700), "notes.txt": b"kept"}
    for relative, data in contents.items():
        target = base / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return contents


def test_dry_run_copies_and_removes_nothing(tmp_path, dest_root):
    source = tmp_path / "recovery"
    fixture_tree(source)
    completed, log = run(source, dest_root / "moved", tmp_path / "logs")
    assert completed.returncode == 0 and log["outcome"] == "WOULD_MOVE" and log["files"] == 3
    assert (source / "notes.txt").exists() and not (dest_root / "moved").exists()


def test_execute_moves_every_file_with_a_verified_manifest_and_leaves_a_pointer(tmp_path, dest_root):
    source = tmp_path / "recovery"
    contents = fixture_tree(source)
    destination = dest_root / "moved"
    completed, log = run(source, destination, tmp_path / "logs", "-Execute")
    assert completed.returncode == 0 and log["outcome"] == "MOVED", completed.stdout + completed.stderr
    for relative, data in contents.items():
        assert (destination / relative).read_bytes() == data
    manifest = json.loads((destination / "MOVE-MANIFEST.json").read_text(encoding="utf-8"))
    assert {row["relative"].replace("\\", "/"): row["sha256"] for row in manifest["files"]} == {
        relative: hashlib.sha256(data).hexdigest() for relative, data in contents.items()}
    assert not source.exists()
    pointer = Path(str(source) + ".MOVED-TO.txt").read_text(encoding="utf-8")
    assert str(destination) in pointer and log["manifest_sha256"] in pointer


def test_refusals_leave_the_source_untouched(tmp_path, dest_root):
    source = tmp_path / "recovery"
    fixture_tree(source)
    existing = dest_root / "exists"
    existing.mkdir()
    completed, log = run(source, existing, tmp_path / "logs", "-Execute")
    assert completed.returncode == 2 and log["detail"] == "DESTINATION_EXISTS"
    completed, log = run(source, tmp_path / "same-volume", tmp_path / "logs", "-Execute")
    assert log["detail"] == "SAME_VOLUME_MOVE_FREES_NOTHING"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.bin").write_bytes(b"p")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(source / "link"), str(outside)], check=True, capture_output=True)
    completed, log = run(source, dest_root / "moved", tmp_path / "logs", "-Execute")
    assert log["detail"].startswith("SOURCE_CONTAINS_REPARSE_POINT") and not (dest_root / "moved").exists()
    assert (source / "notes.txt").exists() and (outside / "precious.bin").exists()
