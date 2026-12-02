import json
import os
import pytest
from app.services import model_registry as registry


def test_same_size_and_timestamp_changes_are_visible_and_corruption_fails_closed(tmp_path, monkeypatch):
    original = registry._load_registry()
    path = tmp_path / "models.json"
    data = json.loads(json.dumps(original))
    data["models"][0]["display_name"] = "Revision A"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(registry, "REGISTRY_PATH", path)
    assert registry._load_registry()["models"][0]["display_name"] == "Revision A"
    stamp = path.stat()
    data["models"][0]["display_name"] = "Revision B"
    path.write_text(json.dumps(data), encoding="utf-8")
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert registry._load_registry()["models"][0]["display_name"] == "Revision B"
    path.write_text("{invalid-json", encoding="utf-8")
    with pytest.raises(registry.RegistryConfigurationError, match="invalid UTF-8 JSON"):
        registry._load_registry()


def test_registry_reads_are_bounded(tmp_path, monkeypatch):
    path = tmp_path / "oversized.json"
    path.write_bytes(b" " * (2 * 1024**2 + 1))
    monkeypatch.setattr(registry, "REGISTRY_PATH", path)
    with pytest.raises(registry.RegistryConfigurationError, match="size limit"):
        registry._load_registry()
