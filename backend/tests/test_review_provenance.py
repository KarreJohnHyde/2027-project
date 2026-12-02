"""Strict-gate finding R4: independence must come from verifiable provenance, not from comparing names."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.services.review_provenance import FAIL, PASS, UNKNOWN, ReviewRecord, receipt_findings, verify_record

CLAUDE = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
CODEX = "Co-Authored-By: Codex <codex@openai.invalid>"
GATE = "gate.py"
RECORD = "reviews/gate-review.json"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True)
    return done.stdout.decode().strip()


def commit(repo: Path, message: str, files: dict[str, bytes] | None = None, trailer: str | None = None,
           remove: tuple[str, ...] = ()) -> str:
    for rel, data in (files or {}).items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        git(repo, "add", "--", rel)
    for rel in remove:
        git(repo, "rm", "-q", "--", rel)
    git(repo, "commit", "-q", "--allow-empty", "-m", message, *(["-m", trailer] if trailer else []))
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    for key, value in (("user.name", "test"), ("user.email", "test@example.invalid"), ("core.autocrlf", "false")):
        git(root, "config", key, value)
    return root


def record(gate_bytes: bytes, *, author="codex", reviewer="claude-code", sessions=("codex-1", "claude-1"), **extra) -> bytes:
    body = {"schema_version": "medtwin.review-record.v1", "review_id": "gate-review", "kind": "SOFTWARE_REVIEW",
            "subject": "strict gate", "author": {"agent": author, "session": sessions[0]},
            "reviewer": {"agent": reviewer, "session": sessions[1]},
            "reviewed_artifacts": [{"path": GATE, "sha256": hashlib.sha256(gate_bytes).hexdigest()}],
            "verdict": "PASS", "recorded_at": "2026-11-26T14:00:00Z", **extra}
    return json.dumps(body, indent=2).encode()


def verify(repo, **kwargs):
    return verify_record(repo, repo / RECORD, **kwargs)


def test_claude_reviewing_unattributed_bytes_committed_later_is_provenance_consistent(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    found = verify(repo)
    assert found.level == "PROVENANCE_CONSISTENT", found
    assert found.checks["owner_signature"] == UNKNOWN and "NO_OWNER_SIGNATURE" in found.reasons


def test_same_agent_on_both_sides_is_self_review(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n", author="codex", reviewer="codex")})
    assert verify(repo).level == "SELF_REVIEW"


def test_same_session_on_both_sides_is_self_review(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n", sessions=("s-1", "s-1"))}, CLAUDE)
    assert verify(repo).reasons == ("SAME_SESSION",)


def test_git_attributing_the_reviewed_bytes_to_the_reviewer_is_self_review_whatever_the_record_says(repo):
    commit(repo, "gate written by the reviewer", {GATE: b"v3\n"}, CLAUDE)
    commit(repo, "review", {RECORD: record(b"v3\n", author="codex", reviewer="claude-code")}, CLAUDE)
    found = verify(repo)
    assert found.level == "SELF_REVIEW"
    assert found.reasons[-1].startswith("GIT_ATTRIBUTES_REVIEWED_BYTES_TO_REVIEWER:gate.py@")


def test_git_naming_a_different_author_fails(repo):
    commit(repo, "gate", {GATE: b"v3\n"}, CODEX)
    commit(repo, "review", {RECORD: record(b"v3\n", author="owner")}, CLAUDE)
    found = verify(repo)
    assert found.level == "UNVERIFIED" and found.checks["authorship_from_git"] == FAIL


def test_an_edit_after_the_review_makes_it_stale(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    commit(repo, "later edit", {GATE: b"v4\n"})
    found = verify(repo)
    assert found.level == "UNVERIFIED"
    assert found.checks["artifacts_unchanged"] == FAIL and "ARTIFACT_CHANGED_SINCE_REVIEW:gate.py" in found.reasons
    assert found.checks["authorship_from_git"] == UNKNOWN


def test_reviewed_bytes_that_were_never_committed_are_unverified(repo):
    (repo / GATE).write_bytes(b"v3\n")
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    found = verify(repo)
    assert found.level == "UNVERIFIED" and "ARTIFACT_NOT_COMMITTED:gate.py" in found.reasons


def test_record_committed_together_with_the_reviewed_bytes_fails_ordering(repo):
    commit(repo, "gate and review at once", {GATE: b"v3\n", RECORD: record(b"v3\n")})
    found = verify(repo)
    assert found.checks["reviewed_before_record"] == FAIL and found.level == "UNVERIFIED"


def test_an_uncommitted_or_edited_record_cannot_be_consistent(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    (repo / "reviews").mkdir()
    (repo / RECORD).write_bytes(record(b"v3\n"))
    found = verify(repo)
    assert found.level == "UNVERIFIED" and "RECORD_NOT_COMMITTED_OR_MODIFIED" in found.reasons


def test_codex_reviewing_unattributed_bytes_cannot_show_independence_without_a_signature(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n", author="owner", reviewer="codex")})
    found = verify(repo)
    assert found.level == "UNVERIFIED" and found.checks["authorship_from_git"] == UNKNOWN


def test_undeclared_sessions_keep_the_review_unverified(repo):
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n", sessions=(None, "claude-1"))}, CLAUDE)
    found = verify(repo)
    assert found.checks["distinct_sessions"] == UNKNOWN and found.level == "UNVERIFIED"


def test_stale_evidence_files_also_fail(repo):
    commit(repo, "gate and probes", {GATE: b"v3\n", "probes.py": b"p1\n"})
    evidence = [{"path": "probes.py", "sha256": hashlib.sha256(b"p0\n").hexdigest()}]
    commit(repo, "review", {RECORD: record(b"v3\n", evidence=evidence)}, CLAUDE)
    assert "ARTIFACT_CHANGED_SINCE_REVIEW:probes.py" in verify(repo).reasons


@pytest.mark.parametrize("bad", [
    {"reviewed_artifacts": []},
    {"reviewed_artifacts": [{"path": "../outside.py", "sha256": "0" * 64}]},
    {"reviewed_artifacts": [{"path": "C:/abs.py", "sha256": "0" * 64}]},
    {"reviewed_artifacts": [{"path": "gate.py", "sha256": "ABC"}]},
    {"recorded_at": "2026-11-26T14:00:00"},
    {"unexpected": True},
])
def test_malformed_records_are_refused(bad):
    with pytest.raises(ValidationError):
        ReviewRecord.model_validate_json(record(b"v3\n", **bad))


keygen = shutil.which("ssh-keygen")


@pytest.fixture
def owner_key(tmp_path):
    if keygen is None:
        pytest.skip("ssh-keygen is not installed")
    key = tmp_path / "owner_key"
    subprocess.run([keygen, "-q", "-t", "ed25519", "-N", "", "-C", "owner", "-f", str(key)], check=True, capture_output=True)
    return key


def sign(repo: Path, key: Path) -> None:
    message = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"HEAD:{RECORD}"], capture_output=True, check=True).stdout
    staged = repo.parent / "to-sign.json"
    staged.write_bytes(message)
    subprocess.run([keygen, "-Y", "sign", "-f", str(key), "-n", "medtwin-review", str(staged)], check=True, capture_output=True)
    shutil.copyfile(f"{staged}.sig", repo / f"{RECORD}.sig")


def trust_list(key: Path, principal: str = "owner") -> bytes:
    return f"{principal} {key.with_suffix('.pub').read_text().split(' ')[0]} {key.with_suffix('.pub').read_text().split(' ')[1]}\n".encode()


def test_owner_signature_over_the_committed_record_attests_it(repo, owner_key):
    commit(repo, "owner trust list", {"allowed_signers": trust_list(owner_key)})
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n", author="owner", reviewer="codex", sessions=(None, None))})
    sign(repo, owner_key)
    found = verify(repo, allowed_signers=repo / "allowed_signers")
    assert found.checks["owner_signature"] == PASS
    assert found.level == "OWNER_ATTESTED", found


def test_a_record_edited_after_signing_is_not_attested(repo, owner_key):
    commit(repo, "owner trust list", {"allowed_signers": trust_list(owner_key)})
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    sign(repo, owner_key)
    commit(repo, "tampered verdict", {RECORD: record(b"v3\n", verdict="REQUEST_CHANGES")}, CLAUDE)
    found = verify(repo, allowed_signers=repo / "allowed_signers")
    assert found.checks["owner_signature"] == FAIL and "SIGNATURE_INVALID" in found.reasons
    assert found.level == "UNVERIFIED"


def test_a_signer_outside_the_allowed_principals_is_refused(repo, owner_key):
    commit(repo, "trust list", {"allowed_signers": trust_list(owner_key, principal="someone")})
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    sign(repo, owner_key)
    found = verify(repo, allowed_signers=repo / "allowed_signers")
    assert found.reasons[-1] == "SIGNER_NOT_ALLOWED"


def test_a_trust_list_changed_by_an_agent_commit_is_refused(repo, owner_key):
    commit(repo, "trust list", {"allowed_signers": trust_list(owner_key)}, CLAUDE)
    commit(repo, "gate", {GATE: b"v3\n"})
    commit(repo, "review", {RECORD: record(b"v3\n")}, CLAUDE)
    sign(repo, owner_key)
    found = verify(repo, allowed_signers=repo / "allowed_signers")
    assert "TRUST_LIST_CHANGED_BY_AGENT" in found.reasons and found.level == "UNVERIFIED"


def receipt(protocol: str) -> bytes:
    return json.dumps({"schema_version": "medtwin.strict-target-freeze.v1", "protocol_sha256": protocol}).encode()


def test_a_single_committed_receipt_has_no_findings(repo):
    commit(repo, "freeze", {"receipts/scope.json": receipt("a" * 64)})
    assert receipt_findings(repo, repo / "receipts/scope.json") == []


def test_deleting_or_refreezing_a_committed_receipt_is_detected(repo):
    commit(repo, "freeze", {"receipts/scope.json": receipt("a" * 64)})
    commit(repo, "delete", remove=("receipts/scope.json",))
    assert receipt_findings(repo, repo / "receipts/scope.json") == ["RECEIPT_DELETED_AFTER_COMMIT"]
    commit(repo, "refreeze", {"receipts/scope.json": receipt("b" * 64)})
    assert receipt_findings(repo, repo / "receipts/scope.json") == ["RECEIPT_REFROZEN_IN_HISTORY"]


def test_an_uncommitted_or_edited_receipt_is_reported(repo):
    path = repo / "receipts/scope.json"
    path.parent.mkdir()
    path.write_bytes(receipt("a" * 64))
    assert receipt_findings(repo, path) == ["RECEIPT_NOT_COMMITTED"]
    commit(repo, "freeze", {"receipts/scope.json": receipt("a" * 64)})
    path.write_bytes(receipt("c" * 64))
    assert receipt_findings(repo, path) == ["RECEIPT_CHANGED_SINCE_COMMIT"]
