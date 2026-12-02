"""Reproducible research demonstration: worker crash recovery, manual retry, restart persistence and encrypted
backup restoration on disposable state, with source-linked exports compared before and after.

Everything runs on a new temporary directory: a SQLCipher database, an encrypted upload store, generated keys and
a seeded test clinician. Only generated synthetic reports are uploaded (scripts/document_extraction_stress.py
layouts). The real application database, uploads and keys are never read. The API and the worker are separate
processes; "crash" means the worker's whole process tree is terminated while a job runs.

    python scripts/recovery_demonstration.py --output artifacts/NEW-recovery-demonstration

Writes proof.json (checks, timings, hashes) and the source-linked exports before backup and after restore.
The temporary state, keys and backup are deleted at the end unless --keep-state is given.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from document_extraction_stress import DOCUMENTS, write_scan_pdf, write_txt  # noqa: E402

PYTHON = sys.executable


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_hash(value) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def kill_tree(process: subprocess.Popen | None) -> None:
    """The venv interpreter on Windows is a launcher with a child; terminate the whole tree."""
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        process.kill()
    process.wait(timeout=30)


class Stack:
    def __init__(self, base: Path, logs: Path):
        self.base, self.logs = base, logs
        self.state = base / "state"
        self.state.mkdir()
        self.port = free_port()
        self.username = "demo_clinician"
        self.password = secrets.token_urlsafe(18) + "aA1!"  # generated per run; never stored
        self.db_key = secrets.token_hex(32)
        self.storage_key = base64.b64encode(secrets.token_bytes(32)).decode()
        self.backup_keyring = base / "keys" / "backup-keyring.json"  # a separate key, as the runbook requires
        self.backup_keyring.parent.mkdir(parents=True)
        self.backup_keyring.write_text(json.dumps({"keys": {"backup-1": base64.b64encode(secrets.token_bytes(32)).decode()}, "active": "backup-1"}))
        self.api = self.worker = None
        self.starts = 0
        self.token = None

    @property
    def database(self) -> Path:
        return self.state / "medtwin.db"

    @property
    def uploads(self) -> Path:
        return self.state / "uploads"

    def env(self) -> dict:
        env = {key: value for key, value in os.environ.items() if not key.startswith(("MEDTWIN_", "DATABASE_URL", "UPLOAD_DIR", "DEV_SEED", "BLOB_"))}
        env.update(ENVIRONMENT="development", DATABASE_URL=f"sqlite:///{self.database.as_posix()}", UPLOAD_DIR=str(self.uploads),
                   SECRET_KEY=secrets.token_urlsafe(32) if not hasattr(self, "_secret") else self._secret,
                   MEDTWIN_STORAGE_ENCRYPTION="required", MEDTWIN_STORAGE_KEYS=self.storage_key,
                   MEDTWIN_DB_ENCRYPTION="sqlcipher", MEDTWIN_DB_KEY=self.db_key, MEDTWIN_JOB_EXECUTION="worker",
                   MEDTWIN_JOB_LEASE_SECONDS="6", MEDTWIN_PRIVATE_REFERENCE_DIR=str(self.base / "private-references"),
                   MEDTWIN_PRIVATE_REFERENCE_KEY_FILE=str(self.base / "keys" / "private-reference.key"),
                   MEDTWIN_SCISPACY="off", MEDTWIN_CLINICAL_NLP="off", MEDTWIN_RADGRAPH="off", MEDTWIN_OBJECT_STORE="off",
                   DEV_SEED_ENABLED="true", DEV_SEED_USERNAME=self.username, DEV_SEED_PASSWORD=self.password,
                   DEV_SEED_EMAIL="demo_clinician@example.invalid", DEV_SEED_ROLE="clinician", DEV_SEED_CASE_ENABLED="false",
                   RATE_LIMIT_LOGIN_PER_MINUTE="120", RATE_LIMIT_SESSION_PER_MINUTE="2000", CUDA_VISIBLE_DEVICES="-1", PYTHONUTF8="1")
        self._secret = env["SECRET_KEY"]  # one signing key for the stack's lifetime
        return env

    def start_api(self) -> float:
        started = time.monotonic()
        self.starts += 1
        log = (self.logs / f"api-{self.starts}.log").open("wb")
        self.api = subprocess.Popen([PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
                                    cwd=ROOT / "backend", env=self.env(), stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if self.api.poll() is not None:
                raise RuntimeError("API exited during start-up; see its log")
            try:
                if httpx.get(f"http://127.0.0.1:{self.port}/health", timeout=3).status_code == 200:
                    return round(time.monotonic() - started, 2)
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise RuntimeError("API did not become healthy")

    def start_worker(self, name: str) -> float:
        started = time.monotonic()
        log_path = self.logs / f"worker-{name}.log"
        log = log_path.open("wb")
        # The canonical host:pid worker identity, as scripts/dev.ps1, the browser QA stack and docker-compose start it;
        # lost-worker recovery can verify only that identity (a custom --worker-id is deliberately unverifiable).
        self.worker = subprocess.Popen([PYTHON, "-m", "app.worker", "--poll-seconds", "0.5"],
                                       cwd=ROOT / "backend", env=self.env(), stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if self.worker.poll() is not None:
                raise RuntimeError("Worker exited during start-up; see its log")
            if b" started (" in log_path.read_bytes():
                return round(time.monotonic() - started, 2)
            time.sleep(0.3)
        raise RuntimeError("Worker did not start")

    def stop(self) -> None:
        kill_tree(self.worker)
        kill_tree(self.api)
        self.worker = self.api = None

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=f"http://127.0.0.1:{self.port}/api/v1", timeout=120,
                            headers={"Authorization": f"Bearer {self.token}"} if self.token else {})

    def login(self) -> dict:
        response = httpx.post(f"http://127.0.0.1:{self.port}/api/v1/auth/login", json={"username": self.username, "password": self.password}, timeout=60)
        response.raise_for_status()
        self.token = response.json()["access_token"]
        with self.client() as client:
            me = client.get("/auth/me")
            return me.json() if me.status_code == 200 else {}


def call(client: httpx.Client, method: str, path: str, expected=(200, 201, 202), **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code not in expected:
        raise RuntimeError(f"{method} {path}: HTTP {response.status_code}")
    return response


def wait_job(client: httpx.Client, job_id: int, *, statuses=("SUCCEEDED", "FAILED", "CANCELLED"), timeout=300) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = call(client, "GET", f"/jobs/{job_id}").json()
        if job["status"] in statuses:
            return job
        time.sleep(0.25)
    raise RuntimeError(f"Job {job_id} did not reach {statuses} in {timeout} s")


def upload(client: httpx.Client, case_id: int, name: str, data: bytes, mime: str) -> dict:
    return call(client, "POST", f"/cases/{case_id}/uploads", files={"file": (name, data, mime)},
                data={"deidentified": "true", "is_associated": "true"}).json()


def source_linked_export(client: httpx.Client, case_id: int) -> tuple[dict, dict]:
    """The case's evidence with every measurement linked to its source upload, plus the link verification."""
    uploads = call(client, "GET", f"/cases/{case_id}/uploads").json()
    measurements = call(client, "GET", f"/cases/{case_id}/measurements").json()
    findings = call(client, "GET", f"/cases/{case_id}/findings").json()
    jobs = call(client, "GET", f"/cases/{case_id}/jobs").json()
    content = {item["id"]: call(client, "GET", f"/uploads/{item['id']}/content").content for item in uploads}
    by_id = {item["id"]: item for item in uploads}
    links = []
    for m in measurements:
        source = by_id.get(m["source_file_id"])
        raw = content.get(m["source_file_id"], b"")
        text_source = source is not None and source["filename"].endswith(".txt")
        quote = " ".join((m.get("source_span") or "").split())
        links.append({"measurement_id": m["id"], "source_file_id": m["source_file_id"], "source_sha256": source["file_hash"] if source else None,
                      "downloaded_bytes_match_recorded_sha256": source is not None and sha256_bytes(raw) == source["file_hash"],
                      "quote_found_in_source": (quote in " ".join(raw.decode("utf-8", "replace").split())) if text_source else None,
                      "source_page": m.get("source_page"), "has_page_coordinates": m.get("source_bbox") is not None})
    export = {
        "schema_version": "medtwin.source-linked-research-export.v1", "case_id": case_id,
        "uploads": [{key: item[key] for key in ("id", "filename", "file_hash", "file_size_bytes", "mime_type", "modality")} for item in uploads],
        "measurements": [{key: m.get(key) for key in ("id", "source_file_id", "finding_id", "name", "raw_value", "raw_unit", "value", "unit",
                                                      "result_operator", "reference_low", "reference_high", "source_span", "source_span_start",
                                                      "source_span_end", "source_page", "source_bbox", "extraction_method", "review_status")}
                         for m in measurements],
        "findings": [{key: f.get(key) for key in ("id", "label", "category", "review_status", "inference_run_id")} for f in findings],
        "jobs": [{key: j.get(key) for key in ("id", "kind", "status", "attempts", "result_ref", "file_id")} for j in jobs],
        "research_notice": "Synthetic demonstration documents; extraction outputs pending human review; not clinical evidence.",
    }
    verification = {"measurements": len(measurements), "links": len(links),
                    "all_sources_hash_verified": all(link["downloaded_bytes_match_recorded_sha256"] for link in links),
                    "text_quotes_checked": sum(link["quote_found_in_source"] is not None for link in links),
                    "text_quotes_found": sum(bool(link["quote_found_in_source"]) for link in links),
                    "pdf_measurements_with_page_coordinates": sum(link["has_page_coordinates"] for link in links if link["quote_found_in_source"] is None)}
    return export, verification


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--keep-state", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Use a new output directory.")
    if output.is_relative_to(ROOT) and subprocess.run(["git", "check-ignore", "-q", output.relative_to(ROOT).as_posix() + "/x"], cwd=ROOT).returncode != 0:
        parser.error("Inside the repository the output must be git-ignored.")
    output.mkdir(parents=True)
    logs = output / "logs"
    logs.mkdir()
    base = Path(tempfile.mkdtemp(prefix="medtwin-recovery-demo-"))
    stack = Stack(base, logs)
    proof = {"schema_version": "medtwin.recovery-demonstration.v1", "started_at": datetime.now(timezone.utc).isoformat(),
             "scope": "DISPOSABLE_LOCAL_STATE_SYNTHETIC_DOCUMENTS_NOT_OFF_HOST_RECOVERY_OR_CLINICAL_EVIDENCE",
             "code_sha256": {name: sha256_bytes((ROOT / name).read_bytes()) for name in (
                 "scripts/recovery_demonstration.py", "backend/app/services/job_queue.py", "backend/app/services/job_handlers.py",
                 "backend/app/worker.py", "backend/app/services/recovery_bundle.py", "backend/app/routers/queue.py")},
             "checks": [], "timings_seconds": {}}

    def check(name, passed, **evidence):
        proof["checks"].append({"name": name, "passed": bool(passed), **evidence})
        print(json.dumps({"check": name, "passed": bool(passed)}), flush=True)

    documents = base / "documents"
    documents.mkdir()
    try:
        # A. Fresh encrypted stack; synthetic reports analysed by the worker.
        proof["timings_seconds"]["api_start_1"] = stack.start_api()
        proof["timings_seconds"]["worker_start_1"] = stack.start_worker("1")
        user = stack.login()
        with stack.client() as client:
            case_id = call(client, "POST", "/cases", json={"pseudonymous_id": f"RECOVERY-DEMO-{secrets.token_hex(3).upper()}",
                                                             "description": "Synthetic recovery demonstration; no patient data."}).json()["id"]
            for name in ("biochemistry-table", "haematology-table"):
                write_txt(DOCUMENTS[name], documents / f"{name}.txt")
                upload(client, case_id, f"{name}.txt", (documents / f"{name}.txt").read_bytes(), "text/plain")
            processed = call(client, "POST", f"/cases/{case_id}/workflow/process-reports", json={}).json()
            first = [wait_job(client, row["job"]["id"]) for row in processed["results"] if row.get("job")]
            check("worker completes queued report analyses", first and all(job["status"] == "SUCCEEDED" for job in first),
                  jobs=[{"id": j["id"], "status": j["status"], "attempts": j["attempts"]} for j in first])

            # B. Worker crash while a job runs. A registered DIRECT worker's entered job is never re-run automatically:
            # the handler may already have committed a result, and nothing links that result to the job. Once the
            # lease has expired and the dead process is proven gone on this host, a new worker ends the job FAILED
            # (WORKER_LOST_DURING_EXECUTION) instead of leaving it RUNNING, which also frees its capacity slot. One
            # explicit retry then completes it (docs/implementation/2026-11-19/DIRECT_WORKER_LOSS_RECOVERY.md).
            pages = [page for name in DOCUMENTS for page in DOCUMENTS[name]]
            write_scan_pdf(pages, documents / "multi-page-scan.pdf")
            scan = upload(client, case_id, "multi-page-scan.pdf", (documents / "multi-page-scan.pdf").read_bytes(), "application/pdf")
            queued = call(client, "POST", f"/uploads/{scan['id']}/analysis-jobs").json()["queued_job"]
            running = wait_job(client, queued["id"], statuses=("RUNNING", "SUCCEEDED", "FAILED"), timeout=120)
            crashed_at = time.monotonic()
            kill_tree(stack.worker)
            after_kill = call(client, "GET", f"/jobs/{queued['id']}").json()
            check("worker terminated while its job was running", running["status"] == "RUNNING" and after_kill["status"] == "RUNNING",
                  status_when_killed=running["status"], status_after_kill=after_kill["status"])
            proof["timings_seconds"]["worker_start_2"] = stack.start_worker("2")
            lost = wait_job(client, queued["id"], timeout=300)
            proof["timings_seconds"]["crash_to_terminal"] = round(time.monotonic() - crashed_at, 2)
            check("crashed job ended without an automatic re-run once the dead worker was proven gone",
                  lost["status"] == "FAILED" and lost["attempts"] == 1 and lost.get("last_error") == "WORKER_LOST_DURING_EXECUTION",
                  status=lost["status"], attempts=lost["attempts"], last_error=lost.get("last_error"))
            retry_lost = call(client, "POST", f"/jobs/{queued['id']}/retry").json()
            recovered = wait_job(client, retry_lost["job"]["id"], timeout=300)
            proof["timings_seconds"]["crash_to_completion"] = round(time.monotonic() - crashed_at, 2)
            runs = [run for run in call(client, "GET", f"/cases/{case_id}/analysis-jobs").json() if run["upload_id"] == scan["id"]]
            check("explicit retry of the lost job completed once", retry_lost["created"] and recovered["status"] == "SUCCEEDED",
                  retry_job_id=recovered["id"], analysis_runs_for_upload=len(runs), result_run_id=(recovered.get("result_ref") or {}).get("inference_run_id"))
            diagnostics = client.get(f"/jobs/{queued['id']}/diagnostics")
            proof["crashed_job_diagnostics_status"] = diagnostics.status_code

            # C. A cancelled job is retried explicitly; repeating the retry returns the same child.
            kill_tree(stack.worker)
            write_txt(DOCUMENTS["inline-endocrine"], documents / "inline-endocrine.txt")
            extra = upload(client, case_id, "inline-endocrine.txt", (documents / "inline-endocrine.txt").read_bytes(), "text/plain")
            parent = call(client, "POST", f"/uploads/{extra['id']}/analysis-jobs").json()["queued_job"]
            cancelled = call(client, "POST", f"/jobs/{parent['id']}/cancel").json()
            proof["timings_seconds"]["worker_start_3"] = stack.start_worker("3")
            retry_1 = call(client, "POST", f"/jobs/{parent['id']}/retry").json()
            retry_2 = call(client, "POST", f"/jobs/{parent['id']}/retry").json()
            child = wait_job(client, retry_1["job"]["id"])
            parent_after = call(client, "GET", f"/jobs/{parent['id']}").json()
            check("cancelled job retried once, idempotently, and completed",
                  cancelled["status"] == "CANCELLED" and retry_1["created"] and not retry_2["created"]
                  and retry_2["job"]["id"] == retry_1["job"]["id"] and child["status"] == "SUCCEEDED" and parent_after["status"] == "CANCELLED",
                  parent_status=parent_after["status"], child_id=child["id"], second_request_created=retry_2["created"])
            before_restart, verification_1 = source_linked_export(client, case_id)
            check("every exported measurement links to a hash-verified source", verification_1["all_sources_hash_verified"]
                  and verification_1["text_quotes_found"] == verification_1["text_quotes_checked"] and verification_1["measurements"] > 0,
                  **verification_1)

        # D. Full restart: API and worker stopped and started on the same state.
        stack.stop()
        proof["timings_seconds"]["api_start_2"] = stack.start_api()
        proof["timings_seconds"]["worker_start_4"] = stack.start_worker("4")
        user_after_restart = stack.login()
        with stack.client() as client:
            after_restart, _ = source_linked_export(client, case_id)
        check("restart preserves the account and every exported record", canonical_hash(before_restart) == canonical_hash(after_restart)
              and user_after_restart.get("id") == user.get("id"), export_sha256=canonical_hash(after_restart))

        # E. Writers stopped, encrypted backup, simulated loss, restore to a new directory, original mount restored.
        stack.stop()
        bundle = base / "backup" / "recovery.mtrb"
        env = {**os.environ, "MEDTWIN_BACKUP_KEY_FILE": str(stack.backup_keyring), "MEDTWIN_DB_KEY": stack.db_key}
        env.pop("MEDTWIN_DB_KEY_FILE", None)
        started = time.monotonic()
        backup = subprocess.run([PYTHON, str(ROOT / "scripts/recovery_bundle.py"), "backup", "--database", str(stack.database),
                                 "--uploads", str(stack.uploads), "--bundle", str(bundle), "--writers-stopped"],
                                cwd=ROOT, env=env, capture_output=True, text=True)
        proof["timings_seconds"]["backup"] = round(time.monotonic() - started, 2)
        backup_result = json.loads(backup.stdout) if backup.returncode == 0 else {"status": "FAILED", "exit": backup.returncode}
        check("encrypted backup created and verified", backup_result.get("status") == "ENCRYPTED_BACKUP_VERIFIED",
              files=backup_result.get("files"), keys_included=backup_result.get("keys_included"),
              error_tail=None if backup.returncode == 0 else backup.stderr.strip().splitlines()[-1:])
        lost = stack.state.with_name("state-lost")
        stack.state.rename(lost)  # simulated loss of the live state; kept only for comparison
        restored = base / "restored"
        started = time.monotonic()
        restore = subprocess.run([PYTHON, str(ROOT / "scripts/recovery_bundle.py"), "restore", "--bundle", str(bundle), "--destination", str(restored)],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
        proof["timings_seconds"]["restore"] = round(time.monotonic() - started, 2)
        restore_result = json.loads(restore.stdout) if restore.returncode == 0 else {"status": "FAILED", "exit": restore.returncode}
        check("backup restored to a new directory with verified checksums", restore_result.get("status") == "RESTORED_TO_NEW_STAGING_DIRECTORY",
              files=restore_result.get("files"), database_check=restore_result.get("database_check"),
              error_tail=None if restore.returncode == 0 else restore.stderr.strip().splitlines()[-1:])
        stack.state.mkdir()
        (restored / "database.db").rename(stack.database)
        (restored / "uploads").rename(stack.uploads)  # the original managed-store mount, as the restore instructions require
        proof["timings_seconds"]["api_start_3"] = stack.start_api()
        proof["timings_seconds"]["worker_start_5"] = stack.start_worker("5")
        user_after_restore = stack.login()
        with stack.client() as client:
            after_restore, verification_2 = source_linked_export(client, case_id)
            check("restored state reproduces the exported evidence exactly", canonical_hash(after_restore) == canonical_hash(before_restart)
                  and user_after_restore.get("id") == user.get("id") and verification_2["all_sources_hash_verified"],
                  export_sha256=canonical_hash(after_restore), **verification_2)
            write_txt(DOCUMENTS["two-page-panel"], documents / "two-page-panel.txt")
            fresh = upload(client, case_id, "two-page-panel.txt", (documents / "two-page-panel.txt").read_bytes(), "text/plain")
            new_job = wait_job(client, call(client, "POST", f"/uploads/{fresh['id']}/analysis-jobs").json()["queued_job"]["id"])
            check("restored stack accepts and completes new work", new_job["status"] == "SUCCEEDED", job_id=new_job["id"])
        (output / "export-before-backup.json").write_text(json.dumps(before_restart, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (output / "export-after-restore.json").write_text(json.dumps(after_restore, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        proof["export_before_backup_sha256"] = canonical_hash(before_restart)
        proof["export_after_restore_sha256"] = canonical_hash(after_restore)
        proof["backup_bundle_sha256"] = backup_result.get("sha256")
    except Exception as exc:  # recorded; synthetic content only
        proof["error"] = f"{type(exc).__name__}: {exc}"[:500]
    finally:
        stack.stop()
        proof["finished_at"] = datetime.now(timezone.utc).isoformat()
        proof["status"] = "VERIFIED" if proof["checks"] and all(c["passed"] for c in proof["checks"]) and "error" not in proof else "FAILED"
        proof["state_deleted"] = not args.keep_state
        if not args.keep_state:
            shutil.rmtree(base, ignore_errors=True)
        (output / "proof.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": proof["status"], "checks": [(c["name"], c["passed"]) for c in proof["checks"]], "error": proof.get("error")}, indent=1))
    return 0 if proof["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
