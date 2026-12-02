"""Verifiable provenance for reviews, eligibility annotations and freeze receipts (strict-gate finding R4).

Comparing a reviewer's name with an owner's name cannot show independence: every agent on this machine runs as the
same Windows user and can type any name. This module checks only what the repository can show and reports how strong
that evidence is, instead of a yes/no answer.

Checks, each PASS, FAIL or UNKNOWN:
  artifacts_unchanged    every reviewed file (and every evidence file) still has the SHA-256 the reviewer recorded,
                         so a review never covers a later edit.
  artifacts_committed    the reviewed bytes are in a commit (blob found with `git log --find-object`).
  authorship_from_git    the commits that introduced the reviewed bytes are not attributed to the reviewer, and any
                         attribution they carry names the declared author. Attribution comes from commit trailers, not
                         from the record. A commit without an agent trailer is UNKNOWN unless the reviewer is an agent
                         whose commits always carry one.
  distinct_sessions      author and reviewer declare different session identifiers (self-declared; UNKNOWN if absent).
  reviewed_before_record the record is committed in a strict descendant of every commit that introduced the reviewed
                         bytes.
  owner_signature        an SSH signature (`ssh-keygen -Y verify`, namespace medtwin-review) over the committed record
                         by an allowed principal in a committed allowed-signers file that no agent-attributed commit
                         has changed.

Levels, weakest first:
  SELF_REVIEW            same agent or session on both sides, or git attributes the reviewed bytes to the reviewer.
  UNVERIFIED             any other check failed or could not be shown.
  PROVENANCE_CONSISTENT  every check except owner_signature passes. Identities are still self-declared.
  OWNER_ATTESTED         owner_signature passes, the reviewed bytes are unchanged, committed and older than the record,
                         and no check failed. Only this ties the record to a key the agents do not hold.

Threat model: OWNER_ATTESTED shows that the holder of a listed key signed these exact bytes. A process running as the
owner could still rewrite the trust list, so the trust list's own history is checked: any agent-attributed change to it
fails the signature check. Commits without a trailer (the owner's, and Codex's today) cannot be told apart.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA = "medtwin.review-record.v1"
NAMESPACE = "medtwin-review"
PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"
LEVELS = ("SELF_REVIEW", "UNVERIFIED", "PROVENANCE_CONSISTENT", "OWNER_ATTESTED")

Agent = Literal["claude-code", "codex", "owner", "external-reviewer"]
# Co-Authored-By trailer patterns that attribute a commit to an agent.
TRAILER_AGENTS = {"claude-code": re.compile(r"\bclaude\b", re.I), "codex": re.compile(r"\bcodex\b", re.I)}
# Agents whose every commit carries its trailer, so an unattributed commit cannot be theirs.
ALWAYS_ATTRIBUTED = frozenset({"claude-code"})
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=300)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class Party(Contract):
    agent: Agent
    session: Text | None = None


class Artifact(Contract):
    path: Text
    sha256: Sha256

    @field_validator("path")
    @classmethod
    def _repository_relative(cls, value: str) -> str:
        pure = PurePosixPath(value)
        if "\\" in value or ":" in value or pure.is_absolute() or ".." in pure.parts or value != pure.as_posix():
            raise ValueError("Use a normalized repository-relative POSIX path.")
        return value


class ReviewRecord(Contract):
    schema_version: Literal["medtwin.review-record.v1"]
    review_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,99}$")]
    kind: Literal["SOFTWARE_REVIEW", "ELIGIBILITY_ANNOTATION", "EVALUATION_REVIEW"]
    subject: Text
    author: Party
    reviewer: Party
    reviewed_artifacts: tuple[Artifact, ...] = Field(min_length=1)
    evidence: tuple[Artifact, ...] = ()
    verdict: Literal["PASS", "REQUEST_CHANGES", "NOT_RUN"]
    recorded_at: datetime

    @model_validator(mode="after")
    def _consistent(self) -> "ReviewRecord":
        paths = [item.path for item in self.reviewed_artifacts + self.evidence]
        if len(set(paths)) != len(paths):
            raise ValueError("Each artifact path may appear once.")
        if self.recorded_at.utcoffset() is None:
            raise ValueError("recorded_at needs a UTC offset.")
        return self


@dataclass(frozen=True)
class Verification:
    review_id: str
    level: str
    checks: dict[str, str]
    reasons: tuple[str, ...]

    def as_dict(self) -> dict:
        return {**asdict(self), "reasons": list(self.reasons)}


def _git(root: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", *args],
                          input=stdin, capture_output=True, check=False)


def _out(root: Path, *args: str) -> str | None:
    done = _git(root, *args)
    return done.stdout.decode("utf-8").strip() if done.returncode == 0 else None


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _worktree_blob(root: Path, rel: str) -> str | None:
    """Blob id of the working file after git's clean filters, comparable with committed blobs."""
    return _out(root, "hash-object", "--", rel) if (root / rel).is_file() else None


def _commit_blob(root: Path, commit: str, rel: str) -> str | None:
    return _out(root, "rev-parse", "--verify", "--quiet", f"{commit}:{rel}")


def _last_commit(root: Path, rel: str) -> str | None:
    return _out(root, "log", "-1", "--format=%H", "--", rel) or None


def _committed_unchanged(root: Path, rel: str) -> str | None:
    """The last commit touching rel, if the working file equals that commit's version."""
    commit = _last_commit(root, rel)
    blob = _worktree_blob(root, rel)
    return commit if commit and blob and blob == _commit_blob(root, commit, rel) else None


def introducing_commits(root: Path, rel: str) -> list[str]:
    """Commits whose tree holds the working file's exact bytes at rel and whose parent did not (newest first)."""
    blob = _worktree_blob(root, rel)
    if not blob:
        return []
    listed = (_out(root, "log", "--format=%H", f"--find-object={blob}", "--", rel) or "").split()
    return [commit for commit in listed if _commit_blob(root, commit, rel) == blob]


def commit_agents(root: Path, commit: str) -> frozenset[str]:
    trailers = _out(root, "log", "-1", "--format=%(trailers:key=Co-Authored-By,valueonly,separator=%x1f)", commit) or ""
    return frozenset(agent for agent, pattern in TRAILER_AGENTS.items() if pattern.search(trailers))


def _is_strict_ancestor(root: Path, older: str, newer: str) -> bool:
    return older != newer and _git(root, "merge-base", "--is-ancestor", older, newer).returncode == 0


def _owner_signature(root: Path, rel: str, record_commit: str | None, allowed_signers: Path | None,
                     principals: frozenset[str]) -> tuple[str, list[str]]:
    signature = root / f"{rel}.sig"
    if not signature.is_file():
        return UNKNOWN, ["NO_OWNER_SIGNATURE"]
    if allowed_signers is None:
        return UNKNOWN, ["NO_TRUST_LIST"]
    keygen = shutil.which("ssh-keygen")
    if keygen is None:
        return UNKNOWN, ["SSH_KEYGEN_UNAVAILABLE"]
    if record_commit is None:
        return UNKNOWN, ["RECORD_NOT_COMMITTED"]
    try:
        trust_rel = allowed_signers.resolve().relative_to(root).as_posix()
    except ValueError:
        return FAIL, ["TRUST_LIST_OUTSIDE_REPOSITORY"]
    if _committed_unchanged(root, trust_rel) is None:
        return FAIL, ["TRUST_LIST_NOT_COMMITTED_OR_MODIFIED"]
    history = (_out(root, "log", "--format=%H", "--", trust_rel) or "").split()
    if any(commit_agents(root, commit) for commit in history):
        return FAIL, ["TRUST_LIST_CHANGED_BY_AGENT"]
    message = _git(root, "cat-file", "blob", f"{record_commit}:{rel}").stdout
    found = subprocess.run([keygen, "-Y", "find-principals", "-s", str(signature), "-f", str(allowed_signers)],
                           capture_output=True, check=False)
    names = sorted(set(found.stdout.decode("utf-8", "replace").split()) & principals) if found.returncode == 0 else []
    if not names:
        return FAIL, ["SIGNER_NOT_ALLOWED"]
    for name in names:
        checked = subprocess.run([keygen, "-Y", "verify", "-f", str(allowed_signers), "-I", name, "-n", NAMESPACE,
                                  "-s", str(signature)], input=message, capture_output=True, check=False)
        if checked.returncode == 0:
            return PASS, []
    return FAIL, ["SIGNATURE_INVALID"]


def verify_record(root: Path, record_path: Path, *, allowed_signers: Path | None = None,
                  principals: frozenset[str] = frozenset({"owner"})) -> Verification:
    root = root.resolve()
    record_path = record_path.resolve()
    rel = record_path.relative_to(root).as_posix()
    record = ReviewRecord.model_validate_json(record_path.read_bytes())

    def result(level: str, checks: dict[str, str], reasons: list[str]) -> Verification:
        return Verification(record.review_id, level, checks, tuple(reasons))

    if record.author.agent == record.reviewer.agent:
        return result("SELF_REVIEW", {}, ["REVIEWER_IS_AUTHOR"])
    if record.author.session and record.author.session == record.reviewer.session:
        return result("SELF_REVIEW", {}, ["SAME_SESSION"])

    checks: dict[str, str] = {}
    reasons: list[str] = []
    changed = [item.path for item in record.reviewed_artifacts + record.evidence
               if _sha256(root / item.path) != item.sha256]
    checks["artifacts_unchanged"] = FAIL if changed else PASS
    reasons += [f"ARTIFACT_CHANGED_SINCE_REVIEW:{path}" for path in changed]

    introduced = {item.path: introducing_commits(root, item.path) for item in record.reviewed_artifacts}
    if changed:
        # The working bytes are no longer the reviewed bytes, so their history says nothing about the review.
        checks["artifacts_committed"] = checks["authorship_from_git"] = checks["reviewed_before_record"] = UNKNOWN
    else:
        uncommitted = [path for path, commits in introduced.items() if not commits]
        checks["artifacts_committed"] = FAIL if uncommitted else PASS
        reasons += [f"ARTIFACT_NOT_COMMITTED:{path}" for path in uncommitted]
        authorship = UNKNOWN if uncommitted else PASS
        for path, commits in introduced.items():
            for commit in commits:
                agents = commit_agents(root, commit)
                if record.reviewer.agent in agents:
                    return result("SELF_REVIEW", checks, reasons + [f"GIT_ATTRIBUTES_REVIEWED_BYTES_TO_REVIEWER:{path}@{commit[:10]}"])
                if agents and record.author.agent not in agents:
                    authorship = FAIL
                    reasons.append(f"AUTHOR_DIFFERS_FROM_GIT:{path}@{commit[:10]}")
                elif not agents and record.reviewer.agent not in ALWAYS_ATTRIBUTED and authorship == PASS:
                    authorship = UNKNOWN
                    reasons.append(f"AUTHORSHIP_UNATTRIBUTED:{path}@{commit[:10]}")
        checks["authorship_from_git"] = authorship

    sessions = (record.author.session, record.reviewer.session)
    checks["distinct_sessions"] = PASS if all(sessions) else UNKNOWN
    if not all(sessions):
        reasons.append("SESSION_NOT_DECLARED")

    record_commit = _committed_unchanged(root, rel)
    if record_commit is None:
        reasons.append("RECORD_NOT_COMMITTED_OR_MODIFIED")
        checks["reviewed_before_record"] = UNKNOWN
    elif checks["artifacts_committed"] == PASS:
        late = [commit for commits in introduced.values() for commit in commits
                if not _is_strict_ancestor(root, commit, record_commit)]
        checks["reviewed_before_record"] = FAIL if late else PASS
        reasons += [f"RECORD_NOT_AFTER_REVIEWED_BYTES:{commit[:10]}" for commit in late]
    elif "reviewed_before_record" not in checks:
        checks["reviewed_before_record"] = UNKNOWN

    checks["owner_signature"], signature_reasons = _owner_signature(root, rel, record_commit, allowed_signers, principals)
    reasons += signature_reasons

    core = ("artifacts_unchanged", "artifacts_committed", "authorship_from_git", "distinct_sessions", "reviewed_before_record")
    if FAIL in checks.values():
        level = "UNVERIFIED"
    elif checks["owner_signature"] == PASS and all(
            checks[name] == PASS for name in ("artifacts_unchanged", "artifacts_committed", "reviewed_before_record")):
        level = "OWNER_ATTESTED"
    elif all(checks[name] == PASS for name in core):
        level = "PROVENANCE_CONSISTENT"
    else:
        level = "UNVERIFIED"
    return result(level, checks, reasons)


def receipt_findings(root: Path, receipt_path: Path) -> list[str]:
    """Problems visible in a freeze receipt's git history: deleted, re-frozen, changed or never committed."""
    root = root.resolve()
    rel = receipt_path.resolve().relative_to(root).as_posix()
    commits = (_out(root, "log", "--format=%H", "--", rel) or "").split()
    frozen = set()
    for commit in commits:
        shown = _git(root, "show", f"{commit}:{rel}")
        if shown.returncode == 0:
            try:
                frozen.add(json.loads(shown.stdout).get("protocol_sha256"))
            except (ValueError, AttributeError):
                frozen.add("UNREADABLE")
    findings = []
    exists = (root / rel).is_file()
    if commits and not exists:
        findings.append("RECEIPT_DELETED_AFTER_COMMIT")
    if exists and not commits:
        findings.append("RECEIPT_NOT_COMMITTED")
    if len(frozen) > 1:
        findings.append("RECEIPT_REFROZEN_IN_HISTORY")
    if exists and commits and _committed_unchanged(root, rel) is None:
        findings.append("RECEIPT_CHANGED_SINCE_COMMIT")
    return findings


def _main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[3]
    parser = argparse.ArgumentParser(prog="review_provenance", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="verify one review record")
    verify.add_argument("record", type=Path)
    verify.add_argument("--allowed-signers", type=Path)
    verify.add_argument("--principal", action="append", default=None)
    canonical = commands.add_parser("canonical", help="write the committed record bytes that the owner signs")
    canonical.add_argument("record", type=Path)
    canonical.add_argument("out", type=Path)
    receipt = commands.add_parser("receipt", help="list freeze-receipt history findings")
    receipt.add_argument("receipt", type=Path)
    args = parser.parse_args(argv)
    if args.command == "verify":
        found = verify_record(root, args.record, allowed_signers=args.allowed_signers,
                              principals=frozenset(args.principal or ["owner"]))
        print(json.dumps(found.as_dict(), indent=2))
        return 0 if found.level in ("PROVENANCE_CONSISTENT", "OWNER_ATTESTED") else 1
    if args.command == "canonical":
        rel = args.record.resolve().relative_to(root).as_posix()
        commit = _committed_unchanged(root, rel)
        if commit is None:
            print("Commit the record unchanged before signing it.", file=sys.stderr)
            return 2
        args.out.write_bytes(_git(root, "cat-file", "blob", f"{commit}:{rel}").stdout)
        return 0
    findings = receipt_findings(root, args.receipt)
    print(json.dumps(findings))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
