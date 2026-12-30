import hashlib
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("rights_package_evidence", Path(__file__).parents[1]/"rights_package_evidence.py")
evidence = importlib.util.module_from_spec(spec); spec.loader.exec_module(evidence)

APPROVAL_FIELDS = {"approval_status", "reviewer", "review_date"}


def _record(resource_id, kind="code"):
    return {"resource_id": resource_id, "resource_type": kind, "approval_status": "REVIEW_REQUIRED", "reviewer": None, "review_date": None}


def _npm(directory, name, version, licence, licence_text=None):
    directory.mkdir(parents=True)
    (directory/"package.json").write_text(json.dumps({"name": name, "version": version, **licence}))
    if licence_text is not None:
        (directory/"LICENSE").write_text(licence_text)


def _workspace(tmp_path):
    _npm(tmp_path/"node_modules/pkg-a", "pkg-a", "1.0.0", {"license": "MIT"}, "MIT License\n")
    _npm(tmp_path/"node_modules/pkg-b", "pkg-b", "2.0.0", {"license": "ISC"}, "ISC\n")
    _npm(tmp_path/"node_modules/pkg-a/node_modules/pkg-b", "pkg-b", "1.5.0", {"licenses": [{"type": "Apache-2.0"}]}, "Apache\n")
    _npm(tmp_path/"node_modules/@scope/pkg-d", "@scope/pkg-d", "0.1.0", {"license": {"type": "BSD-2-Clause"}})
    (tmp_path/"tools/qa").mkdir(parents=True)
    (tmp_path/"tools/qa/package.json").write_text(json.dumps({"name": "qa", "private": True}))
    _npm(tmp_path/"tools/qa/node_modules/pkg-e", "pkg-e", "1.0.0", {"license": "MIT"}, "MIT License\n")
    site = tmp_path/".venv/Lib/site-packages"
    info = site/"Foo_Bar-1.2.dist-info"
    (info/"licenses").mkdir(parents=True)
    (info/"METADATA").write_text("Metadata-Version: 2.4\nName: Foo_Bar\nVersion: 1.2\nLicense-Expression: BSD-3-Clause\nLicense-File: LICENSE.txt\n")
    (info/"licenses/LICENSE.txt").write_text("BSD\n")
    old = site/"legacy-0.9.dist-info"
    old.mkdir()
    (old/"METADATA").write_text("Metadata-Version: 2.1\nName: legacy\nVersion: 0.9\nLicense: UNKNOWN\n"
                                "Classifier: License :: OSI Approved :: MIT License\n")
    registry = tmp_path/"resources.json"
    registry.write_text(json.dumps({"schema_version": "medtwin.rights.v1", "resources": [
        _record("medtwin-owned-source"), _record("npm:pkg-a:1.0.0"), _record("npm:pkg-b:1.5.0"), _record("npm:pkg-c:3.0.0"),
        _record("npm:@scope/pkg-d:0.1.0"), _record("npm:pkg-e:1.0.0"), _record("python:foo-bar:1.2"), _record("python:legacy:1.0"),
        _record("dataset-x", kind="dataset")]}))
    return registry, site


def _by_id(tmp_path):
    registry, site = _workspace(tmp_path)
    report = evidence.propose(tmp_path, registry, site)
    return report, {entry["resource_id"]: entry for entry in report["proposals"]}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_package_at_its_recorded_version_gives_its_declared_licence_and_a_hashed_licence_file(tmp_path):
    _, entries = _by_id(tmp_path)
    assert entries["npm:pkg-a:1.0.0"] == {
        "resource_id": "npm:pkg-a:1.0.0", "status": "FOUND_AT_RECORDED_VERSION", "location": "node_modules/pkg-a",
        "declared_licence": "MIT", "licence_source": "package.json",
        "evidence": [{"path": "node_modules/pkg-a/LICENSE", "sha256": _digest(tmp_path/"node_modules/pkg-a/LICENSE")}]}
    nested = entries["npm:pkg-b:1.5.0"]  # the recorded version is installed only below another package
    assert (nested["status"], nested["location"], nested["declared_licence"]) == (
        "FOUND_AT_RECORDED_VERSION", "node_modules/pkg-a/node_modules/pkg-b", "Apache-2.0")
    scoped = entries["npm:@scope/pkg-d:0.1.0"]
    assert (scoped["status"], scoped["declared_licence"], scoped["evidence"]) == ("FOUND_AT_RECORDED_VERSION", "BSD-2-Clause", [])


def test_packages_installed_for_a_workspace_in_its_own_node_modules_are_found(tmp_path):
    _, entries = _by_id(tmp_path)
    workspace = entries["npm:pkg-e:1.0.0"]
    assert (workspace["status"], workspace["location"], workspace["declared_licence"]) == (
        "FOUND_AT_RECORDED_VERSION", "tools/qa/node_modules/pkg-e", "MIT")


def test_python_distributions_match_by_normalised_name_and_read_the_licence_expression(tmp_path):
    _, entries = _by_id(tmp_path)
    found = entries["python:foo-bar:1.2"]
    licence = tmp_path/".venv/Lib/site-packages/Foo_Bar-1.2.dist-info/licenses/LICENSE.txt"
    assert (found["status"], found["declared_licence"], found["licence_source"]) == ("FOUND_AT_RECORDED_VERSION", "BSD-3-Clause", "License-Expression")
    assert found["evidence"] == [{"path": ".venv/Lib/site-packages/Foo_Bar-1.2.dist-info/licenses/LICENSE.txt", "sha256": _digest(licence)}]


def test_another_installed_version_or_a_missing_package_is_reported_and_never_guessed(tmp_path):
    _, entries = _by_id(tmp_path)
    assert entries["python:legacy:1.0"] == {"resource_id": "python:legacy:1.0", "status": "VERSION_DIFFERS",
                                            "installed_versions": ["0.9"], "declared_licence": None, "evidence": []}
    assert entries["npm:pkg-c:3.0.0"] == {"resource_id": "npm:pkg-c:3.0.0", "status": "NOT_INSTALLED", "declared_licence": None, "evidence": []}
    assert entries["medtwin-owned-source"]["status"] == "NOT_A_PACKAGE"
    assert "dataset-x" not in entries


def test_a_classifier_is_used_only_when_no_licence_expression_or_licence_field_names_one(tmp_path):
    assert evidence.python_licence({"License": ["UNKNOWN"], "Classifier": ["License :: OSI Approved :: MIT License"]}) == (
        "MIT License", "Classifier")
    assert evidence.python_licence({"License": ["Apache 2.0"], "Classifier": ["License :: OSI Approved :: MIT License"]}) == (
        "Apache 2.0", "License")
    assert evidence.python_licence({}) == (None, None)


def test_the_proposal_sets_no_approval_field_and_leaves_the_registry_unchanged(tmp_path):
    registry, site = _workspace(tmp_path)
    before = registry.read_bytes()
    report = evidence.propose(tmp_path, registry, site)
    assert registry.read_bytes() == before
    assert report["proposal_only"] is True
    assert all(not APPROVAL_FIELDS & set(entry) for entry in report["proposals"])
    assert report["counts"] == {"FOUND_AT_RECORDED_VERSION": 5, "NOT_A_PACKAGE": 1, "NOT_INSTALLED": 1, "VERSION_DIFFERS": 1}
