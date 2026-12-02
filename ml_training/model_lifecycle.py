"""Governed research-model lifecycle: candidate proposals, gated transitions, human-approved promotion and rollback.

Disabled by default. This module never trains, never changes the serving registry (model_registry/models.json) or any
serving weights, and never reads patient uploads. It records, in a file store outside Git, what a candidate model has been
through and refuses any step whose evidence is missing:

    REGISTERED -> DATA_ELIGIBLE -> BASELINED -> CANDIDATE_TRAINING -> CANDIDATE_VALIDATED -> FROZEN_EVALUATION_PENDING
    -> EVALUATED -> SHADOW_ELIGIBLE -> SHADOW_EVALUATED -> AWAITING_HUMAN_APPROVAL -> RESEARCH_PROMOTED -> MONITORED

with side states RIGHTS_BLOCKED, DATA_BLOCKED, RESOURCE_DEFERRED, TRAINING_FAILED, VALIDATION_FAILED, TEST_FAILED,
SHADOW_FAILED, INSUFFICIENT_EVIDENCE, REVIEW_BLOCKED, ROLLED_BACK and RETIRED.

Guarantees, each covered by scripts/tests/test_model_lifecycle.py:
* the policy defaults to enabled=False and auto_promote=False; candidate training is refused while disabled, and a
  policy asking for automatic promotion is a configuration error;
* every transition checks the allowed edge, the record version (compare-and-swap), its evidence gate and its
  idempotency key, and appends one event to a hash-chained log; a refused transition changes nothing;
* rights must be verified and training on PHI or user uploads is refused before a candidate counts as data-eligible;
* the frozen test is used once: a second evaluation is refused, and a candidate that missed its predeclared
  thresholds cannot become shadow-eligible;
* promotion needs an approval naming this exact candidate, model and candidate SHA-256, from a human actor; an agent
  actor, a mismatched hash or a missing approval is refused. This is a procedural control recorded in the log, not a
  cryptographic signature;
* promotion moves a research champion pointer (in the store, never the serving registry) atomically and keeps the
  previous champion; rollback restores it.

    python -m ml_training.model_lifecycle status --store artifacts/model-lifecycle
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORE = ROOT / "artifacts" / "model-lifecycle"
SERVING_REGISTRY_DIR = ROOT / "model_registry"
DEFAULT_POLICY = {"schema": "medtwin.lifecycle-policy.v1", "enabled": False, "auto_promote": False, "research_only": True}

MAIN = ("REGISTERED", "DATA_ELIGIBLE", "BASELINED", "CANDIDATE_TRAINING", "CANDIDATE_VALIDATED", "FROZEN_EVALUATION_PENDING",
        "EVALUATED", "SHADOW_ELIGIBLE", "SHADOW_EVALUATED", "AWAITING_HUMAN_APPROVAL", "RESEARCH_PROMOTED", "MONITORED")
SIDE = ("RIGHTS_BLOCKED", "DATA_BLOCKED", "RESOURCE_DEFERRED", "TRAINING_FAILED", "VALIDATION_FAILED", "TEST_FAILED",
        "SHADOW_FAILED", "INSUFFICIENT_EVIDENCE", "REVIEW_BLOCKED", "ROLLED_BACK", "RETIRED")
EDGES = {
    "REGISTERED": {"DATA_ELIGIBLE", "RIGHTS_BLOCKED", "DATA_BLOCKED", "RETIRED"},
    "DATA_ELIGIBLE": {"BASELINED", "DATA_BLOCKED", "RETIRED"},
    "BASELINED": {"CANDIDATE_TRAINING", "RESOURCE_DEFERRED", "RETIRED"},
    "RESOURCE_DEFERRED": {"CANDIDATE_TRAINING", "RETIRED"},
    "CANDIDATE_TRAINING": {"CANDIDATE_VALIDATED", "TRAINING_FAILED", "VALIDATION_FAILED"},
    "CANDIDATE_VALIDATED": {"FROZEN_EVALUATION_PENDING", "INSUFFICIENT_EVIDENCE", "RETIRED"},
    "FROZEN_EVALUATION_PENDING": {"EVALUATED", "INSUFFICIENT_EVIDENCE"},
    "EVALUATED": {"SHADOW_ELIGIBLE", "TEST_FAILED", "INSUFFICIENT_EVIDENCE"},
    "SHADOW_ELIGIBLE": {"SHADOW_EVALUATED", "SHADOW_FAILED", "INSUFFICIENT_EVIDENCE"},
    "SHADOW_EVALUATED": {"AWAITING_HUMAN_APPROVAL", "SHADOW_FAILED"},
    "AWAITING_HUMAN_APPROVAL": {"RESEARCH_PROMOTED", "REVIEW_BLOCKED", "RETIRED"},
    "RESEARCH_PROMOTED": {"MONITORED", "ROLLED_BACK"},
    "MONITORED": {"ROLLED_BACK", "RETIRED"},
}
for _state in SIDE:
    EDGES.setdefault(_state, {"RETIRED"} if _state != "RETIRED" else set())


class LifecycleRefused(Exception):
    """A refused step. The code names the gate; nothing was written."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _atomic_write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    os.replace(temporary, path)


def read_chained_log(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def append_chained_event(path: Path, event: dict) -> dict:
    """Appends one event to a JSON-lines log in which each event carries the SHA-256 of the one before it."""
    previous = read_chained_log(path)
    event = {**event, "sequence": len(previous) + 1, "previous_event_sha256": previous[-1]["event_sha256"] if previous else None}
    event["event_sha256"] = _sha(_canonical({key: value for key, value in event.items() if key != "event_sha256"}))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(_canonical(event) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return event


def chained_log_intact(path: Path) -> bool:
    previous = None
    for event in read_chained_log(path):
        body = {key: value for key, value in event.items() if key != "event_sha256"}
        if event.get("previous_event_sha256") != previous or _sha(_canonical(body)) != event.get("event_sha256"):
            return False
        previous = event["event_sha256"]
    return True


class LifecycleStore:
    def __init__(self, directory: Path = DEFAULT_STORE):
        directory = Path(directory).resolve()
        if directory == SERVING_REGISTRY_DIR or directory.is_relative_to(SERVING_REGISTRY_DIR):
            raise LifecycleRefused("STORE_INSIDE_SERVING_REGISTRY", str(directory))
        self.directory = directory

    # ---- files -------------------------------------------------------------------------------------------------
    def _record_path(self, candidate_id: str) -> Path:
        if not candidate_id or not all(c.isalnum() or c in "-_." for c in candidate_id) or len(candidate_id) > 96:
            raise LifecycleRefused("CANDIDATE_ID_INVALID", candidate_id)
        return self.directory / "candidates" / f"{candidate_id}.json"

    def policy(self) -> dict:
        path = self.directory / "policy.json"
        policy = {**DEFAULT_POLICY, **(json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {})}
        if policy.get("auto_promote") is not False:
            raise LifecycleRefused("POLICY_AUTO_PROMOTE_NOT_PERMITTED", "promotion always needs an explicit human approval")
        if policy.get("research_only") is not True:
            raise LifecycleRefused("POLICY_RESEARCH_ONLY_REQUIRED")
        return policy

    def record(self, candidate_id: str) -> dict:
        path = self._record_path(candidate_id)
        if not path.is_file():
            raise LifecycleRefused("CANDIDATE_UNKNOWN", candidate_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def events(self) -> list[dict]:
        return read_chained_log(self.directory / "events.jsonl")

    def champion(self, model_id: str) -> dict | None:
        path = self.directory / "champions" / f"{model_id}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def _append_event(self, event: dict) -> dict:
        return append_chained_event(self.directory / "events.jsonl", event)

    def verify_chain(self) -> bool:
        return chained_log_intact(self.directory / "events.jsonl")

    # ---- operations ----------------------------------------------------------------------------------------------
    def propose(self, candidate_id: str, *, model_id: str, base_checkpoint_sha256: str, actor: str, reason: str) -> dict:
        """A proposal is metadata only and is allowed while the pipeline is disabled; nothing trains."""
        self.policy()
        path = self._record_path(candidate_id)
        if path.exists():
            raise LifecycleRefused("CANDIDATE_EXISTS", candidate_id)
        if not _is_sha256(base_checkpoint_sha256):
            raise LifecycleRefused("BASE_CHECKPOINT_SHA256_REQUIRED")
        record = {"schema": "medtwin.lifecycle-candidate.v1", "candidate_id": candidate_id, "model_id": model_id, "state": "REGISTERED",
                  "version": 1, "base_checkpoint_sha256": base_checkpoint_sha256, "evidence": {}, "idempotency": {},
                  "frozen_test_used": False, "research_only": True, "champion_pointer_changed": False, "created_utc": _now()}
        _atomic_write(path, record)
        self._append_event({"utc": record["created_utc"], "candidate_id": candidate_id, "from": None, "to": "REGISTERED", "actor": actor,
                            "reason": reason, "record_version": 1})
        return record

    def _gate(self, record: dict, target: str, evidence: dict, actor: str) -> None:
        """Evidence each target state requires. Raises LifecycleRefused; never edits anything."""
        merged = {**record["evidence"], **evidence}
        if target == "DATA_ELIGIBLE":
            if merged.get("rights_verified") is not True or not merged.get("rights_ids"):
                raise LifecycleRefused("RIGHTS_NOT_VERIFIED", "record per-archive and per-annotation rights first")
            if merged.get("phi_training_allowed") is not False or merged.get("uses_user_uploads") is not False:
                raise LifecycleRefused("PHI_OR_UPLOAD_TRAINING_NOT_PERMITTED")
            for key in ("train_manifest_sha256", "validation_manifest_sha256", "test_manifest_sha256"):
                if not _is_sha256(merged.get(key)):
                    raise LifecycleRefused("SPLIT_MANIFEST_HASHES_REQUIRED", key)
            if merged.get("patient_disjoint") is not True:
                raise LifecycleRefused("PATIENT_DISJOINT_SPLIT_REQUIRED")
        elif target == "BASELINED":
            if not merged.get("predeclared_metrics") or not merged.get("baseline_metrics"):
                raise LifecycleRefused("PREDECLARED_AND_BASELINE_METRICS_REQUIRED")
        elif target == "CANDIDATE_TRAINING":
            if self.policy()["enabled"] is not True:
                raise LifecycleRefused("PIPELINE_DISABLED", "set enabled=true in the store policy to allow candidate training")
            if not merged.get("training_approval_id"):
                raise LifecycleRefused("TRAINING_APPROVAL_REQUIRED", "a new training run needs the operator's approval and budget")
            if merged.get("resource_admission") != "ADMIT":
                raise LifecycleRefused("RESOURCE_ADMISSION_REQUIRED")
        elif target == "CANDIDATE_VALIDATED":
            if not _is_sha256(merged.get("candidate_sha256")) or not merged.get("validation_metrics"):
                raise LifecycleRefused("CANDIDATE_HASH_AND_VALIDATION_METRICS_REQUIRED")
        elif target == "EVALUATED":
            if record["frozen_test_used"]:
                raise LifecycleRefused("FROZEN_TEST_ALREADY_USED", "the frozen test is evaluated once")
            if not merged.get("test_metrics"):
                raise LifecycleRefused("TEST_METRICS_REQUIRED")
        elif target == "SHADOW_ELIGIBLE":
            if merged.get("predeclared_thresholds_met") is not True:
                raise LifecycleRefused("PREDECLARED_THRESHOLDS_NOT_MET", "record TEST_FAILED instead")
        elif target == "SHADOW_EVALUATED":
            if merged.get("shadow_status") != "COMPLETED" or merged.get("shadow_influenced_users") is not False:
                raise LifecycleRefused("SHADOW_EVIDENCE_REQUIRED")
        elif target == "RESEARCH_PROMOTED":
            approval = evidence.get("approval") or {}
            if not approval:
                raise LifecycleRefused("HUMAN_APPROVAL_REQUIRED")
            approver = str(approval.get("actor", ""))
            if not approver.startswith("human:"):
                raise LifecycleRefused("APPROVAL_MUST_COME_FROM_A_HUMAN", approver or "no actor")
            expected = {"candidate_id": record["candidate_id"], "model_id": record["model_id"], "candidate_sha256": merged.get("candidate_sha256"),
                        "decision": "APPROVE_RESEARCH_PROMOTION"}
            if any(approval.get(key) != value for key, value in expected.items()):
                raise LifecycleRefused("APPROVAL_DOES_NOT_MATCH_THIS_CANDIDATE")

    def transition(self, candidate_id: str, target: str, *, expected_version: int, actor: str, reason: str, idempotency_key: str,
                   evidence: dict | None = None) -> dict:
        evidence = dict(evidence or {})
        record = self.record(candidate_id)
        request_sha = _sha(_canonical({"target": target, "evidence": evidence, "actor": actor}))
        seen = record["idempotency"].get(idempotency_key)
        if seen is not None:
            if seen["request_sha256"] != request_sha:
                raise LifecycleRefused("IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_REQUEST", idempotency_key)
            return record  # the same request again: no second transition, no second event
        if target not in MAIN + SIDE:
            raise LifecycleRefused("STATE_UNKNOWN", target)
        if target not in EDGES.get(record["state"], set()):
            raise LifecycleRefused("TRANSITION_NOT_ALLOWED", f"{record['state']} -> {target}")
        if record["version"] != expected_version:
            raise LifecycleRefused("STALE_VERSION", f"expected {expected_version}, record is at {record['version']}")
        self._gate(record, target, evidence, actor)
        champion_before = self.champion(record["model_id"])
        updated = json.loads(json.dumps(record))
        updated["evidence"].update({key: value for key, value in evidence.items() if key != "approval"})
        if target == "EVALUATED":
            updated["frozen_test_used"] = True
        updated.update(state=target, version=record["version"] + 1, updated_utc=_now())
        updated["idempotency"][idempotency_key] = {"request_sha256": request_sha, "version": updated["version"]}
        pointer_moved = False
        try:
            if target == "RESEARCH_PROMOTED":
                updated["approval"] = evidence["approval"]
                self._set_champion(updated, champion_before)
                pointer_moved = updated["champion_pointer_changed"] = True
            if target == "ROLLED_BACK":
                self._restore_champion(updated)
                pointer_moved = True
            _atomic_write(self._record_path(candidate_id), updated)
        except BaseException:
            # Two files change on promotion and rollback: if the record cannot be written, the pointer goes back.
            if pointer_moved:
                self._put_champion(record["model_id"], champion_before)
            raise
        self._append_event({"utc": updated["updated_utc"], "candidate_id": candidate_id, "from": record["state"], "to": target, "actor": actor,
                            "reason": reason, "record_version": updated["version"], "idempotency_key": idempotency_key, "request_sha256": request_sha})
        return updated

    def _set_champion(self, record: dict, previous: dict | None) -> None:
        pointer = {"schema": "medtwin.research-champion.v1", "model_id": record["model_id"], "candidate_id": record["candidate_id"],
                   "checkpoint_sha256": record["evidence"]["candidate_sha256"], "set_utc": _now(), "research_only": True,
                   "serving_registry_changed": False, "previous": previous}
        _atomic_write(self.directory / "champions" / f"{record['model_id']}.json", pointer)

    def _put_champion(self, model_id: str, value: dict | None) -> None:
        path = self.directory / "champions" / f"{model_id}.json"
        if value is None:
            if path.exists():
                path.unlink()  # no earlier research champion: back to no pointer, as before promotion
        else:
            _atomic_write(path, value)

    def _restore_champion(self, record: dict) -> None:
        current = self.champion(record["model_id"])
        if current is None or current.get("candidate_id") != record["candidate_id"]:
            raise LifecycleRefused("ROLLBACK_TARGET_IS_NOT_THE_CURRENT_CHAMPION")
        self._put_champion(record["model_id"], current.get("previous"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("status", "verify-log"))
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    args = parser.parse_args(argv)
    store = LifecycleStore(args.store)
    if args.command == "verify-log":
        print(json.dumps({"events": len(store.events()), "chain_intact": store.verify_chain()}))
        return 0 if store.verify_chain() else 1
    candidates = sorted((store.directory / "candidates").glob("*.json")) if (store.directory / "candidates").is_dir() else []
    print(json.dumps({"policy": store.policy(), "candidates": [{"candidate_id": path.stem, "state": json.loads(path.read_text(encoding="utf-8"))["state"]}
                                                                for path in candidates], "events": len(store.events()),
                      "chain_intact": store.verify_chain()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
