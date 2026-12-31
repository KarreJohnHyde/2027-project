"""The pre-launch check refuses a run whose trainer files differ from the protocol's current receipt."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import verify_protocol_code_hashes as verify

ROOT = Path(__file__).resolve().parents[2]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _repo(tmp_path: Path, files: dict[str, bytes], receipt: object) -> Path:
    for rel, data in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    protocol = tmp_path / "docs/validation/protocols/demo-v9.json"
    protocol.parent.mkdir(parents=True, exist_ok=True)
    protocol.write_text(json.dumps({"protocol_id": "demo-v9", "pre_run_receipts": receipt}), encoding="utf-8")
    return protocol


def test_matching_receipt_passes(tmp_path):
    trainer = b"def main():\n    return 0\n"
    protocol = _repo(tmp_path, {"ml_training/trainer.py": trainer},
                     {"training_code_sha256": {"ml_training/trainer.py": _digest(trainer)}})
    result = verify.check(protocol, tmp_path)
    assert result["verdict"] == "MATCH"
    assert result["mismatches"] == []


def test_changed_trainer_is_a_mismatch(tmp_path):
    protocol = _repo(tmp_path, {"ml_training/trainer.py": b"changed\n"},
                     {"training_code_sha256": {"ml_training/trainer.py": _digest(b"original\n")}})
    result = verify.check(protocol, tmp_path)
    assert result["verdict"] == "MISMATCH"
    assert result["mismatches"] == [{"file": "ml_training/trainer.py", "bound": _digest(b"original\n"),
                                     "actual": _digest(b"changed\n")}]


def test_line_endings_count_because_the_receipt_is_byte_exact(tmp_path):
    protocol = _repo(tmp_path, {"ml_training/trainer.py": b"a\r\nb\r\n"},
                     {"training_code_sha256": {"ml_training/trainer.py": _digest(b"a\nb\n")}})
    assert verify.check(protocol, tmp_path)["verdict"] == "MISMATCH"


def test_missing_trainer_is_a_mismatch(tmp_path):
    protocol = _repo(tmp_path, {}, {"training_code_sha256": {"ml_training/gone.py": "0" * 64}})
    result = verify.check(protocol, tmp_path)
    assert result["verdict"] == "MISMATCH"
    assert result["mismatches"][0]["actual"] is None


@pytest.mark.parametrize("receipt", [
    None,
    {},
    {"training_code_sha256": {}},
    {"training_code_sha256": "f" * 64},
    {"training_code_sha256": {"ml_training/trainer.py": "not-a-digest"}},
    {"training_code_sha256": {"../outside.py": "0" * 64}},
    {"training_code_sha256": {"C:/outside.py": "0" * 64}},
])
def test_incomplete_or_unsafe_receipt_is_refused(tmp_path, receipt):
    protocol = _repo(tmp_path, {"ml_training/trainer.py": b"x\n"}, receipt)
    result = verify.check(protocol, tmp_path)
    assert result["verdict"] == "REFUSED"


def test_arm_receipt_is_checked_instead_of_the_first_run_receipt(tmp_path):
    current = b"arm code\n"
    protocol = _repo(tmp_path, {"ml_training/trainer.py": current},
                     {"training_code_sha256": {"ml_training/trainer.py": _digest(b"first run code\n")}})
    data = json.loads(protocol.read_text(encoding="utf-8"))
    data["arm_receipts"] = [{"candidate": "retinanet_v2",
                             "training_code_sha256": {"ml_training/trainer.py": _digest(current)}}]
    protocol.write_text(json.dumps(data), encoding="utf-8")
    assert verify.check(protocol, tmp_path)["verdict"] == "MISMATCH"
    assert verify.check(protocol, tmp_path, arm="retinanet_v2")["verdict"] == "MATCH"
    assert verify.check(protocol, tmp_path, arm="unknown")["verdict"] == "REFUSED"


def test_cli_exit_codes(tmp_path):
    trainer = b"x\n"
    good = _repo(tmp_path, {"ml_training/trainer.py": trainer},
                 {"training_code_sha256": {"ml_training/trainer.py": _digest(trainer)}})
    script = str(ROOT / "scripts" / "verify_protocol_code_hashes.py")
    ok = subprocess.run([sys.executable, "-I", script, "--protocol", str(good), "--root", str(tmp_path)],
                        capture_output=True, text=True, timeout=60, check=False)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert json.loads(ok.stdout)["verdict"] == "MATCH"
    (tmp_path / "ml_training/trainer.py").write_bytes(b"y\n")
    bad = subprocess.run([sys.executable, "-I", script, "--protocol", str(good), "--root", str(tmp_path)],
                         capture_output=True, text=True, timeout=60, check=False)
    assert bad.returncode == 1
    assert json.loads(bad.stdout)["verdict"] == "MISMATCH"
    _repo(tmp_path, {}, {})
    refused = subprocess.run([sys.executable, "-I", script, "--protocol", str(good), "--root", str(tmp_path)],
                             capture_output=True, text=True, timeout=60, check=False)
    assert refused.returncode == 2
    assert json.loads(refused.stdout)["verdict"] == "REFUSED"
