"""Run the CI-equivalent verification of one committed revision and freeze its evidence package (write-once).

Generalises the P0-1 runner of 2026-11-20 (artifacts/evidence/p0-1-2026-11-20/run/p0_1_run.py, kept unchanged) and
fixes what Codex's independent review found in it (docs/implementation/2026-11-20/CODEX_REVIEW_P0-1.md):
  D1  stored uploads are compared by content hash, not size and modification time;
  D2  the checksum file is written last, after the final log line;
  D3  installed packages come from package metadata, and any capture failure is recorded, never an empty list;
  and the development database is read inside one transaction, so its snapshot is consistent across tables.

    python scripts/run_verification_package.py --out artifacts/evidence/<new name> [--set-aside PATH ...]

The tree must be clean apart from the --set-aside paths, which are backed up, stashed for the run and restored
(byte-identical, checked). Results, logs and snapshots go under --out/run; the package is built by
scripts/evidence_packages.py build-current into --out/package. Nothing is pushed and no application data is written.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV_DB = ROOT / "backend/medtwin.db"
UPLOADS = ROOT / "backend/uploads"
CI_SECRET = "ci-only-secret-key-not-for-deployment"
NOT_RUN = [
    {"ci_job": "dependency-security (pip-audit)", "reason": "pip-audit is not installed and queries an online advisory database; needs the owner's approval to download it and send the dependency list"},
    {"ci_job": "frontend: npm audit, pnpm lock and audit", "reason": "online registry and advisory queries; npm ci would also reinstall node_modules"},
    {"ci_job": "docker: compose build, deployment up and smoke", "reason": "builds and starts a disposable deployment beside running containers and pulls base images; configuration and profile checks run instead"},
    {"ci_job": "browser: Playwright Chromium install", "reason": "the locally installed Microsoft Edge channel is used (Chromium headless build not installed)"},
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def database_snapshot(path: Path) -> dict:
    """Per-table multiset of row hashes and the integrity result, read inside one transaction (no values kept)."""
    connection = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True, isolation_level=None)
    try:
        connection.execute("BEGIN")  # one read transaction: every table is read from the same database state
        tables = {}
        for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name NOT LIKE 'sqlite_%' OR name = 'sqlite_sequence') ORDER BY name").fetchall():
            fields = [row[1] for row in connection.execute("PRAGMA table_info(" + quote(name) + ")")]
            tables[name] = Counter(hashlib.sha256(json.dumps(tuple(row), separators=(",", ":"), default=str).encode()).hexdigest()
                                   for row in connection.execute("SELECT " + ",".join(map(quote, fields)) + " FROM " + quote(name)))
        schema = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        schema_sha256 = hashlib.sha256(json.dumps(schema, separators=(",", ":")).encode()).hexdigest()
        integrity = [row[0] for row in connection.execute("PRAGMA integrity_check")]
        integrity = "ok" if integrity == ["ok"] else "failed"
        connection.execute("COMMIT")
    finally:
        connection.close()
    return {"tables": tables, "integrity": integrity, "schema_sha256": schema_sha256}


def compare_databases(before: dict, after: dict) -> dict:
    tables = {}
    for name in sorted(set(before["tables"]) | set(after["tables"])):
        b, a = before["tables"].get(name, Counter()), after["tables"].get(name, Counter())
        tables[name] = {"rows_before": sum(b.values()), "rows_after": sum(a.values()),
                        "rows_no_longer_present": sum((b - a).values()), "rows_new_or_changed": sum((a - b).values())}
    return {"tables": tables, "integrity_before": before["integrity"], "integrity_after": after["integrity"],
            "schema_unchanged": before["schema_sha256"] == after["schema_sha256"],
            "rows_before": sum(t["rows_before"] for t in tables.values()),
            "rows_after": sum(t["rows_after"] for t in tables.values()),
            "rows_no_longer_present": sum(t["rows_no_longer_present"] for t in tables.values()),
            "rows_new_or_changed": sum(t["rows_new_or_changed"] for t in tables.values())}


def uploads_snapshot(directory: Path) -> dict:
    """Relative path -> SHA-256 of the stored bytes (content, not size or timestamps)."""
    if not directory.exists():
        return {}
    return {path.relative_to(directory).as_posix(): sha256_file(path) for path in sorted(directory.rglob("*")) if path.is_file()}


def compare_uploads(before: dict, after: dict) -> dict:
    return {"before": len(before), "after": len(after), "removed": sorted(set(before) - set(after)),
            "content_changed": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
            "added": sorted(set(after) - set(before)), "comparison": "SHA-256 of each stored object's bytes"}


def installed_packages() -> dict:
    """Installed distributions from package metadata; a failure is recorded, never turned into an empty list."""
    try:
        rows = sorted({(dist.metadata["Name"] or "").lower(): dist.version for dist in metadata.distributions() if dist.metadata["Name"]}.items())
    except Exception as exc:  # noqa: BLE001 - recorded in the environment file
        return {"status": "CAPTURE_FAILED", "error": f"{type(exc).__name__}: {exc}", "packages": None}
    if not rows:
        return {"status": "CAPTURE_FAILED", "error": "no distributions found", "packages": None}
    text = "".join(f"{name}=={version}\n" for name, version in rows)
    return {"status": "CAPTURED", "count": len(rows), "sha256_lf": hashlib.sha256(text.encode()).hexdigest(), "packages": text}


def postgres_reachable(url: str, timeout: float = 3.0) -> tuple[bool, str]:
    """TCP reachability of the test database named by a SQLAlchemy URL (host and port only; no credentials logged)."""
    import socket
    from urllib.parse import urlsplit

    parts = urlsplit(url.replace("postgresql+psycopg", "postgresql", 1))
    host, port = parts.hostname or "127.0.0.1", parts.port or 5432
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"{host}:{port} reachable"
    except OSError as exc:
        return False, f"{host}:{port} unreachable ({type(exc).__name__})"


ADMISSION_OUTCOMES = ("ADMIT", "DEFER_LOW_RAM", "DEFER_LOW_DISK", "DEFER_ACTIVE_SUITE", "ERROR_TELEMETRY", "ERROR_CONFIGURATION")
GIB = 2**30


def admission_decision(snapshot: dict, min_available_gib: float, min_free_disk_gib: float) -> dict:
    """Decide from measurements alone whether a full verification run may start. Pure: no I/O, input left unchanged.

    On 2026-11-22 a full run beside GPU polyp and CPU pancreas training left 0.1-0.7 GiB available; the backend's 1 GiB
    admission floor then deferred work, and nine tests failed that pass alone
    (docs/ops/TRAINING_TEST_RESOURCE_COORDINATION.md). Such a run measures the host, not the code.

    snapshot: available_bytes (RAM), output_free_bytes (volume receiving the package), temp_free_bytes (volume holding
    pytest and browser scratch), other_suites (process ids of other verification runs). A value of None means the
    measurement failed. A threshold of 0 switches that check off. A value exactly at a threshold is admitted.
    Missing telemetry for an enabled check fails closed (ERROR_TELEMETRY); it is never read as "enough".
    """
    thresholds = {"min_available_gib": min_available_gib, "min_free_disk_gib": min_free_disk_gib}
    record = {"outcome": None, "reasons": [], "thresholds": thresholds, "snapshot": dict(snapshot)}
    if any(not isinstance(value, (int, float)) or value != value or value < 0 for value in thresholds.values()):
        record.update(outcome="ERROR_CONFIGURATION", reasons=["THRESHOLD_INVALID"])
        return record
    needed = []
    if min_available_gib > 0:
        needed.append("available_bytes")
    if min_free_disk_gib > 0:
        needed += ["output_free_bytes", "temp_free_bytes"]
    missing = [key for key in needed + ["other_suites"] if snapshot.get(key) is None]
    if missing:
        record.update(outcome="ERROR_TELEMETRY", reasons=[f"MISSING_{key.upper()}" for key in missing])
        return record
    if snapshot["other_suites"]:
        record["reasons"].append("ANOTHER_VERIFICATION_RUN_ACTIVE")
    if min_available_gib > 0 and snapshot["available_bytes"] < min_available_gib * GIB:
        record["reasons"].append("AVAILABLE_RAM_BELOW_FLOOR")
    for key in ("output_free_bytes", "temp_free_bytes"):
        if min_free_disk_gib > 0 and snapshot[key] < min_free_disk_gib * GIB:
            record["reasons"].append(f"{key.upper()}_BELOW_FLOOR")
    order = (("ANOTHER_VERIFICATION_RUN_ACTIVE", "DEFER_ACTIVE_SUITE"), ("AVAILABLE_RAM_BELOW_FLOOR", "DEFER_LOW_RAM"),
             ("OUTPUT_FREE_BYTES_BELOW_FLOOR", "DEFER_LOW_DISK"), ("TEMP_FREE_BYTES_BELOW_FLOOR", "DEFER_LOW_DISK"))
    record["outcome"] = next((outcome for reason, outcome in order if reason in record["reasons"]), "ADMIT")
    return record


def measure_admission(output_dir: Path) -> dict:
    """The adapter for admission_decision: each failed measurement becomes None, never a guessed value."""
    import psutil
    import tempfile

    def attempt(read):
        try:
            return read()
        except Exception:  # noqa: BLE001 - recorded as missing telemetry
            return None

    def existing(path: Path) -> Path:
        while not path.exists() and path != path.parent:
            path = path.parent
        return path

    own = {os.getpid(), os.getppid()}  # the venv launcher is this process's parent and shares its command line

    def other_suites():
        found = []
        for process in psutil.process_iter(["pid", "cmdline"]):
            command = " ".join(process.info.get("cmdline") or [])
            if process.info["pid"] not in own and "run_verification_package.py" in command:
                found.append(process.info["pid"])
        return found

    return {"available_bytes": attempt(lambda: int(psutil.virtual_memory().available)),
            "output_free_bytes": attempt(lambda: int(shutil.disk_usage(existing(output_dir)).free)),
            "temp_free_bytes": attempt(lambda: int(shutil.disk_usage(tempfile.gettempdir()).free)),
            "other_suites": attempt(other_suites)}


def describe_admission(record: dict) -> str:
    snap, limits = record["snapshot"], record["thresholds"]

    def gib(value):
        return "unknown" if value is None else f"{value / GIB:.1f} GiB"

    return (f"{record['outcome']} ({', '.join(record['reasons']) or 'all checks passed'}): RAM {gib(snap.get('available_bytes'))} "
            f"available, floor {limits['min_available_gib']:g} GiB; disk {gib(snap.get('output_free_bytes'))} at the output and "
            f"{gib(snap.get('temp_free_bytes'))} at temp, floor {limits['min_free_disk_gib']:g} GiB")


def running_trainers() -> list[dict]:
    """Training processes on this host, by process id and ml_training module only (no other arguments recorded)."""
    import psutil

    found = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        command = process.info.get("cmdline") or []
        modules = [command[index + 1] for index, part in enumerate(command[:-1])
                   if part == "-m" and str(command[index + 1]).startswith("ml_training.")]
        if modules:
            found.append({"pid": process.info["pid"], "module": modules[0]})
    return found


def checkpoint_snapshot(root: Path) -> dict:
    registry = json.loads((root / "model_registry/models.json").read_text(encoding="utf-8"))
    result = {}
    for model in registry["models"]:
        bundle = model.get("artifact_bundle") or {}
        if bundle.get("checkpoint_path"):
            path = root / bundle["checkpoint_path"]
            result[model["model_id"]] = {"recorded_sha256": bundle.get("checkpoint_sha256"), "sha256": sha256_file(path) if path.is_file() else None}
    return result


def preservation_passed(preservation: dict) -> bool:
    database, uploads, checkpoints = (preservation[key] for key in ("database", "uploads", "checkpoints"))
    return (
        database["integrity_before"] == database["integrity_after"] == "ok"
        and database["schema_unchanged"]
        and database["rows_before"] == database["rows_after"]
        and database["rows_no_longer_present"] == database["rows_new_or_changed"] == 0
        and uploads["before"] == uploads["after"]
        and not (uploads["removed"] or uploads["added"] or uploads["content_changed"])
        and checkpoints["registered"] == checkpoints["hash_matches_registry"]
        and not checkpoints["changed_during_run"]
    )


def overall_exit(record: dict, package_result: dict, preservation_ok: bool, restored_ok: bool) -> int:
    passed = record.get("all_passed") and package_result.get("built") and package_result.get("verify_exit") == 0
    return 0 if passed and preservation_ok and restored_ok else 1


def write_checksums(directory: Path, exclude: tuple[str, ...] = ()) -> Path:
    """Write SHA256SUMS for every file under directory. Call it last: nothing may be written after it."""
    target = directory / "SHA256SUMS"
    lines = [f"{sha256_file(path)}  {path.relative_to(directory).as_posix()}\n" for path in sorted(directory.rglob("*"))
             if path.is_file() and path != target and not any(part in exclude for part in path.relative_to(directory).parts)]
    target.write_text("".join(lines), encoding="utf-8")
    return target


class ResourceSampler(threading.Thread):
    """Samples CPU, RAM and disk every interval seconds into resources.jsonl until stopped (observation only)."""

    def __init__(self, path: Path, interval: float = 30.0):
        super().__init__(daemon=True)
        self.path, self.interval, self.stop_event, self.step = path, interval, threading.Event(), None

    def run(self) -> None:
        import psutil
        previous, previous_time = psutil.disk_io_counters(), time.time()
        psutil.cpu_percent(None)
        while not self.stop_event.wait(self.interval):
            current, current_time = psutil.disk_io_counters(), time.time()
            elapsed = max(1e-6, current_time - previous_time)
            memory = psutil.virtual_memory()
            # psutil returns None for disk counters when the platform exposes none; record None rather than crash the thread.
            read_rate = write_rate = None
            if current is not None and previous is not None:
                read_rate = round((current.read_bytes - previous.read_bytes) / 2**20 / elapsed, 2)
                write_rate = round((current.write_bytes - previous.write_bytes) / 2**20 / elapsed, 2)
            sample = {"utc": now(), "step": self.step, "cpu_percent": psutil.cpu_percent(None),
                      "ram_available_gb": round(memory.available / 2**30, 2),
                      "disk_read_mb_s": read_rate, "disk_write_mb_s": write_rate}
            previous, previous_time = current, current_time
            if not self.stop_event.is_set():
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(sample) + "\n")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="New folder; run/ and package/ are written inside it")
    parser.add_argument("--set-aside", action="append", default=[], help="Uncommitted path to stash for the run and restore after")
    parser.add_argument("--postgres-config", type=Path, default=ROOT / ".cache/master-directive-admission-pg.json")
    parser.add_argument("--min-available-gib", type=float, default=6.0,
                        help="Defer below this much available memory (0 switches the check off; the value is logged)")
    parser.add_argument("--min-free-disk-gib", type=float, default=5.0,
                        help="Defer below this much free disk at the output and temp volumes (0 switches it off)")
    args = parser.parse_args(argv)
    out = args.out if args.out.is_absolute() else ROOT / args.out
    run_dir, package = out / "run", out / "package"
    if out.exists():
        raise SystemExit("OUTPUT_EXISTS: a verification package is written once")
    # Admission comes before anything is written, so a deferred run leaves nothing behind and can be retried as is.
    admission = admission_decision(measure_admission(out), args.min_available_gib, args.min_free_disk_gib)
    admission["running_trainers"] = running_trainers()
    if admission["outcome"] != "ADMIT":
        raise SystemExit(f"PREFLIGHT_{admission['outcome']}: {describe_admission(admission)}. A full run under resource pressure "
                         "records host failures, not code results (docs/ops/TRAINING_TEST_RESOURCE_COORDINATION.md). "
                         f"Running trainers: {json.dumps(admission['running_trainers'])}.")
    run_dir.mkdir(parents=True)
    log_path = run_dir / "runner.log"

    def log(message: str) -> None:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{now()} {message}\n")

    head = git("rev-parse", "HEAD").strip()
    changed = sorted(line[3:].strip() for line in git("status", "--porcelain").splitlines() if line.strip())
    if changed != sorted(args.set_aside):
        raise SystemExit(f"UNEXPECTED_LOCAL_CHANGES {changed} (only --set-aside paths may differ from HEAD)")
    if args.postgres_config.is_file():
        # Preflight before anything is set aside: on 2026-11-21 the test database had stopped at a Windows restart and
        # a 30-minute run produced only setup errors (artifacts/evidence/p0-review-fixes-2026-11-21/STOPPED-*.json).
        url = json.loads(args.postgres_config.read_text(encoding="utf-8-sig"))["url"]
        reachable, detail = postgres_reachable(url)
        log(f"preflight postgres: {detail}")
        if not reachable:
            raise SystemExit(f"PREFLIGHT_POSTGRES_UNREACHABLE: {detail}. Start the owned test container first "
                             "(docker start <container from the config>), or move the config aside to run without PostgreSQL.")
    trainers = admission["running_trainers"]
    log(f"admission: {describe_admission(admission)}")
    log(f"running trainers: {json.dumps(trainers)}")
    (run_dir / "admission.json").write_text(json.dumps(admission, indent=2), encoding="utf-8")
    backup, backup_hashes, stash_commit = run_dir / "set-aside-backup", {}, None
    for relative in args.set_aside:
        target = backup / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
        backup_hashes[relative] = sha256_file(target)
    if args.set_aside:
        stash_label = f"verification run {uuid.uuid4().hex}: set-aside paths"
        git("stash", "push", "--include-untracked", "-m", stash_label, "--", *args.set_aside)
        entries = [line.split("\t", 1) for line in git("stash", "list", "--format=%H%x09%gs").splitlines()]
        matches = [commit for commit, message in entries if message.endswith(f": {stash_label}")]
        if len(matches) != 1:
            raise SystemExit("SET_ASIDE_STASH_NOT_IDENTIFIED: byte backups and stash retained")
        stash_commit = matches[0]
        log(f"set-aside stash {stash_commit}")
    sampler = ResourceSampler(run_dir / "resources.jsonl")
    record = {"git_commit": head, "started_at": now(), "steps": [], "not_run": NOT_RUN}
    result = {"built": False, "reason": "NOT_REACHED"}
    preservation_ok, restored_ok = False, stash_commit is None
    python = sys.executable
    try:
        if git("status", "--porcelain").strip():
            raise SystemExit("TREE_NOT_CLEAN_AFTER_SET_ASIDE")
        packages = installed_packages()
        if packages.get("packages"):
            (run_dir / "installed-packages.txt").write_text(packages.pop("packages"), encoding="utf-8")
        else:
            packages.pop("packages", None)
        def tool(command):
            try:
                completed = subprocess.run(command, capture_output=True, text=True, timeout=60)
                return {"exit_code": completed.returncode, "output": (completed.stdout or completed.stderr).strip()[:300]}
            except Exception as exc:  # noqa: BLE001 - recorded
                return {"exit_code": None, "output": f"UNAVAILABLE: {type(exc).__name__}"}
        environment = {"recorded_at": now(), "commit": head, "branch": git("rev-parse", "--abbrev-ref", "HEAD").strip(),
                       "os": platform.platform(), "python": sys.version, "python_executable": python, "installed_packages": packages,
                       "node": tool(["node", "--version"]), "npm": tool(["npm.cmd", "--version"]), "docker": tool(["docker", "--version"]),
                       "gpu": tool(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]),
                       "cuda_during_tests": "hidden (CUDA_VISIBLE_DEVICES=-1)",
                       "running_trainers_at_start": trainers, "admission_outcome": admission["outcome"],
                       "lock_files": {name: sha256_file(ROOT / name) for name in ("package-lock.json", "pnpm-lock.yaml", "backend/requirements.txt",
                                      "backend/requirements-ml.txt", "backend/requirements-dev.txt", "backend/uv.lock", "tools/browser-qa/package-lock.json")
                                      if (ROOT / name).is_file()}}
        (run_dir / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
        db_before, uploads_before, checkpoints_before = database_snapshot(DEV_DB), uploads_snapshot(UPLOADS), checkpoint_snapshot(ROOT)
        log(f"snapshot before: {sum(sum(c.values()) for c in db_before['tables'].values())} rows, {len(uploads_before)} uploads (content-hashed), {len(checkpoints_before)} checkpoints")
        sampler.start()

        def step(name, command, cwd, env=None, timeout=7200):
            sampler.step = name
            log(f"START {name}: {' '.join(command)}")
            started, output = time.perf_counter(), run_dir / f"step-{name}.log"
            try:
                with output.open("w", encoding="utf-8", errors="replace") as handle:
                    exit_code = subprocess.run(command, cwd=cwd, env={**os.environ, **(env or {})}, stdout=handle, stderr=subprocess.STDOUT, timeout=timeout).returncode
            except subprocess.TimeoutExpired:
                exit_code = "TIMEOUT"
            seconds = round(time.perf_counter() - started, 1)
            tail = output.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
            summary = next((line for line in reversed(tail) if " passed" in line or " failed" in line or " error" in line), None)
            log(f"END {name}: exit {exit_code} in {seconds}s")
            record["steps"].append({"name": name, "command": " ".join(command), "cwd": str(cwd), "exit_code": exit_code, "passed": exit_code == 0,
                                    "seconds": seconds, "pytest_summary": summary, "log": output.name, "log_sha256": sha256_file(output)})

        python_env = {"ENVIRONMENT": "test", "SECRET_KEY": CI_SECRET, "DEV_SEED_ENABLED": "false", "CUDA_VISIBLE_DEVICES": "-1"}
        if args.postgres_config.is_file():
            python_env["MEDTWIN_TEST_POSTGRES_URL"] = json.loads(args.postgres_config.read_text(encoding="utf-8-sig"))["url"]
        step("core-python", [python, "-m", "pytest", "backend/tests", "scripts/tests", "-q", "-rs", "-p", "no:cacheprovider",
                             "--junitxml", str(run_dir / "core-python-junit.xml")], ROOT, python_env, timeout=3 * 3600)
        step("frontend-check", ["npm.cmd", "run", "check"], ROOT)
        step("anatomy-assets", ["npm.cmd", "run", "test:anatomy-assets"], ROOT)
        step("runtime", ["npm.cmd", "run", "test:runtime"], ROOT)
        step("surface-bounds", ["node", "--test", "tools/asset-pipeline/surface-bounds.test.mjs"], ROOT)
        step("build-check", ["npm.cmd", "run", "build:check"], ROOT)
        step("browser-regression", ["npx.cmd", "playwright", "test"], ROOT / "tools/browser-qa",
             {"MEDTWIN_E2E_STATE": str(run_dir / "e2e-state"), "MEDTWIN_E2E_PYTHON": python, "MEDTWIN_E2E_CHANNEL": "msedge", "CUDA_VISIBLE_DEVICES": "-1"}, timeout=3600)
        compose_env = {"SECRET_KEY": CI_SECRET}
        step("compose-config", ["docker", "compose", "config", "--quiet"], ROOT, compose_env, timeout=300)
        step("compose-config-hardened", ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.hardened.yml", "config", "--quiet"], ROOT, compose_env, timeout=300)
        step("compose-profiles", ["node", "tools/compose-qa/verify-profiles.mjs"], ROOT, timeout=300)
        sampler.step = "packaging"
        record["all_passed"] = all(item["passed"] for item in record["steps"])
        record["finished_at"] = now()
        (run_dir / "test-record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        dirty = git("status", "--porcelain").strip()
        (run_dir / "tree-after-tests.txt").write_text(dirty + "\n", encoding="utf-8")
        blockers = [{"id": f"NOT-RUN-{index + 1}", "feature": item["ci_job"], "engineering": "NOT_RUN", "scientific": "NOT_APPLICABLE",
                     "clinical": "NOT_APPLICABLE", "remaining_blocker": item["reason"]} for index, item in enumerate(NOT_RUN)]
        (run_dir / "extra-blockers.json").write_text(json.dumps(blockers, indent=2), encoding="utf-8")
        final_head = git("rev-parse", "HEAD").strip()
        if final_head != head:
            result = {"built": False, "reason": "SOURCE_REVISION_CHANGED_DURING_RUN", "head": final_head}
        elif dirty:
            result = {"built": False, "reason": "TREE_DIRTY_AFTER_TESTS", "paths": dirty.splitlines()}
        else:
            build = subprocess.run([python, "scripts/evidence_packages.py", "build-current", "--package", str(package), "--test-record", str(run_dir / "test-record.json"),
                                    "--extra-blockers", str(run_dir / "extra-blockers.json")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
            verify = subprocess.run([python, "scripts/evidence_packages.py", "verify-current", "--package", str(package), "--output", str(run_dir / "verify-current.json")],
                                    cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
            result = {"built": build.returncode == 0, "build_exit": build.returncode, "build_output": (build.stdout + build.stderr)[-2000:],
                      "verify_exit": verify.returncode, "verify_output": (verify.stdout + verify.stderr)[-2000:]}
            if result["built"]:
                built_commit = json.loads((package / "run-manifest.json").read_text(encoding="utf-8"))["commit"]
                result["package_commit"] = built_commit
                if built_commit != head:
                    result["verify_exit"] = 1
                    result["reason"] = "PACKAGE_COMMIT_MISMATCH"
                write_checksums(package)
        (run_dir / "package-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        log(f"package: built={result.get('built')} verify_exit={result.get('verify_exit')}")
        db_after, uploads_after, checkpoints_after = database_snapshot(DEV_DB), uploads_snapshot(UPLOADS), checkpoint_snapshot(ROOT)
        preservation = {"database": compare_databases(db_before, db_after), "uploads": compare_uploads(uploads_before, uploads_after),
                        "checkpoints": {"registered": len(checkpoints_before),
                                        "hash_matches_registry": sum(1 for v in checkpoints_after.values() if v["sha256"] and v["sha256"] == v["recorded_sha256"]),
                                        "changed_during_run": sorted(k for k in checkpoints_before if checkpoints_before[k]["sha256"] != checkpoints_after.get(k, {}).get("sha256"))}}
        preservation_ok = preservation_passed(preservation)
        preservation["passed"] = preservation_ok
        (run_dir / "preservation.json").write_text(json.dumps(preservation, indent=2), encoding="utf-8")
        log("preservation compared")
    finally:
        sampler.stop_event.set()
        if sampler.is_alive():
            sampler.join(timeout=60)  # no sample may be written after the checksums
        if stash_commit is not None:
            # Restore the exact stash even if another process added a newer one.
            # Preserve the stash and separately hashed backup as recovery copies.
            try:
                git("stash", "apply", "--index", stash_commit)
                restored = {relative: sha256_file(ROOT / relative) for relative in args.set_aside}
                restored_ok = restored == backup_hashes
                log("set-aside paths restored: " + ("identical" if restored_ok else "MISMATCH " + json.dumps(restored)))
            except (OSError, subprocess.CalledProcessError) as exc:
                log(f"set-aside restoration failed: {type(exc).__name__}; stash and byte backups retained")
        log("done")
    if sampler.is_alive():
        raise SystemExit("RESOURCE_SAMPLER_DID_NOT_STOP: run was not frozen")
    # Written last, after the final log line (Codex review D2): every file it lists is final.
    exit_code = overall_exit(record, result, preservation_ok, restored_ok)
    (run_dir / "runner-result.json").write_text(json.dumps({
        "git_commit": head, "exit_code": exit_code, "preservation_passed": preservation_ok,
        "set_aside_restored": restored_ok, "package_checksums_sha256": (
            sha256_file(package / "SHA256SUMS") if result["built"] else None
        ),
    }, indent=2) + "\n", encoding="utf-8")
    write_checksums(run_dir, exclude=("e2e-state",))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
