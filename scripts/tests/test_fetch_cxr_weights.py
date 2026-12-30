import hashlib

from scripts import fetch_cxr_weights as weights


def test_verify_modes_and_corruption(tmp_path, monkeypatch, capsys):
    for role, name in weights.WEIGHT_FILES.items():
        data = role.encode()
        (tmp_path / name).write_bytes(data)
        monkeypatch.setitem(weights.WEIGHT_SHA256, role, hashlib.sha256(data).hexdigest())
    directory = ["--weights-dir", str(tmp_path)]
    assert weights.main(directory + ["--verify-only"]) == 0
    assert weights.main(directory) == 1
    assert "Acquisition blocked" in capsys.readouterr().err
    (tmp_path / weights.WEIGHT_FILES["classifier"]).write_bytes(b"changed")
    (tmp_path / weights.WEIGHT_FILES["anatomy"]).unlink()
    result = weights.verify(tmp_path)
    assert result["files"]["classifier"]["status"] == "MISMATCH"
    assert result["files"]["anatomy"]["status"] == "MISSING"
    assert weights.main(directory + ["--verify-only"]) == 1


def test_absent_directory_remains_absent(tmp_path):
    missing = tmp_path / "absent"
    assert weights.main(["--weights-dir", str(missing)]) == 1
    assert not missing.exists()
