"""Reproduce and measure database connection-pool pressure under concurrent requests and CPU load (synthetic only).

Starts a throwaway backend exactly as the browser suite does (SQLCipher database and encrypted uploads in a temporary
folder, inline job execution, one seeded synthetic clinician and case) with MEDTWIN_DB_POOL_METRICS=1, uploads and
analyses one synthetic report, then for --duration seconds:
  - --workers threads request every parameter-resolvable GET endpoint of the API (from /openapi.json), as a browser
    opening every page would;
  - one probe signs in every --login-interval seconds and records status and latency;
  - --cpu-burners processes keep the CPU busy (stand-in for training on the same machine).
Writes a JSON report: request latency per route, status counts, sign-in failures and latency, and the server's pool
aggregates (peak checked-out connections, pool timeouts, connection hold time per route). No patient data is used.
  python scripts/db_pool_stress.py --duration 60 --workers 48 --cpu-burners 12 --out artifacts/db-pool/before.json
"""
from __future__ import annotations

import argparse
import base64
import json
import multiprocessing
import os
import random
import secrets
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REPORT = b"SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT\nReport date: 2026-03-14\nSerum creatinine 1.1 mg/dL (0.7 - 1.3)\nNo pleural effusion.\n"
SKIP = ("/system/db-pool", "/auth/", "/export", "/download", "/stream", "/events", "/copilot")


def burn(stop_at: float) -> None:
    value = 0
    while time.time() < stop_at:
        value = (value * 1103515245 + 12345) % 2**31


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 3)


def failure_reasons(report: dict) -> list[str]:
    """Unsupported input refusals are expected; server/transport failures are not."""
    reasons = []
    if report.get("requests", 0) <= 0:
        reasons.append("NO_REQUESTS_MEASURED")
    login = report.get("login", {})
    if login.get("attempts", 0) <= 0 or login.get("failures", 0):
        reasons.append("LOGIN_PROBE_FAILED_OR_MISSING")
    if any(count and (not str(code).isdigit() or int(code) >= 500) for code, count in report.get("status_counts", {}).items()):
        reasons.append("SERVER_OR_TRANSPORT_FAILURE")
    pool = report.get("server_pool", {})
    if "timeouts" not in pool:
        reasons.append("POOL_METRICS_UNAVAILABLE")
    if pool.get("timeouts", 0) or report.get("pool_timeout_log_lines", 0):
        reasons.append("DATABASE_POOL_TIMEOUT")
    return reasons


def start_backend(port: int, state: Path, username: str, password: str) -> subprocess.Popen:
    env = {**os.environ, "ENVIRONMENT": "development", "DATABASE_URL": f"sqlite:///{(state / 'stress.db').as_posix()}",
           "UPLOAD_DIR": str(state / "uploads"), "MEDTWIN_PRIVATE_REFERENCE_DIR": str(state / "private-references"),
           "MEDTWIN_PRIVATE_REFERENCE_KEY_FILE": str(state / "private-reference.key"), "SECRET_KEY": secrets.token_urlsafe(32),
           "MEDTWIN_STORAGE_ENCRYPTION": "required", "MEDTWIN_STORAGE_KEYS": base64.b64encode(os.urandom(32)).decode(),
           "MEDTWIN_DB_ENCRYPTION": "sqlcipher", "MEDTWIN_DB_KEY": secrets.token_hex(32), "MEDTWIN_JOB_EXECUTION": "inline",
           "DEV_SEED_ENABLED": "true", "DEV_SEED_USERNAME": username, "DEV_SEED_PASSWORD": password,
           "DEV_SEED_EMAIL": "stress_clinician@example.invalid", "DEV_SEED_ROLE": "clinician", "DEV_SEED_CASE_ENABLED": "true",
           "RATE_LIMIT_LOGIN_PER_MINUTE": "100000", "RATE_LIMIT_SESSION_PER_MINUTE": "100000", "MEDTWIN_DB_POOL_METRICS": "1",
           "CUDA_VISIBLE_DEVICES": "-1"}
    log = (state / "backend.log").open("w", encoding="utf-8")
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                               cwd=ROOT / "backend", env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(180):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                return process
        except httpx.HTTPError:
            pass
        time.sleep(1)
    process.kill()
    raise SystemExit("backend did not start; see backend.log")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8031)
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--workers", type=int, default=48)
    parser.add_argument("--cpu-burners", type=int, default=min(16, os.cpu_count() or 4))
    parser.add_argument("--login-interval", type=float, default=0.25)
    parser.add_argument("--seed", type=int, default=20261115)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not (1 <= args.duration <= 600 and 1 <= args.workers <= 64 and 0 <= args.cpu_burners <= 16 and 0.1 <= args.login_interval <= 60 and 1024 <= args.port <= 65535):
        parser.error("Use bounded duration (1-600 s), workers (1-64), burners (0-16), login interval (0.1-60 s) and an unprivileged port.")
    if args.out.exists():
        parser.error("Output already exists; use a new evidence path.")
    rng = random.Random(args.seed)
    username, password = f"stress_{secrets.token_hex(3)}", secrets.token_urlsafe(18) + "aA1!"
    with tempfile.TemporaryDirectory(prefix="medtwin-pool-stress-", ignore_cleanup_errors=True) as folder:
        state = Path(folder)
        backend = start_backend(args.port, state, username, password)
        base = f"http://127.0.0.1:{args.port}/api/v1"
        try:
            token = httpx.post(f"{base}/auth/login", data={"username": username, "password": password}, timeout=60).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            case = httpx.post(f"{base}/cases", json={"pseudonymous_id": "POOL-STRESS-SYNTHETIC"}, headers=headers, timeout=60).json()
            upload = httpx.post(f"{base}/cases/{case['id']}/uploads", files={"file": ("synthetic.txt", REPORT, "text/plain")},
                                data={"deidentified": "true", "is_associated": "true"}, headers=headers, timeout=120).json()
            if "id" not in upload:
                raise SystemExit(f"synthetic upload failed: {upload}")
            httpx.post(f"{base}/uploads/{upload['id']}/analysis-jobs", headers=headers, timeout=300)
            spec = httpx.get(f"http://127.0.0.1:{args.port}/openapi.json", timeout=60).json()
            fill = {"case_id": case["id"], "file_id": upload["id"], "upload_id": upload["id"], "id": case["id"]}
            urls = []
            for path, methods in spec["paths"].items():
                if "get" not in methods or any(part in path for part in SKIP):
                    continue
                params = [p.strip("{}") for p in path.split("/") if p.startswith("{")]
                if all(p in fill for p in params):
                    urls.append(path.replace("/api/v1", "").format(**{p: fill[p] for p in params}))
            httpx.get(f"{base}/system/db-pool", params={"reset": "true"}, timeout=60)
            stop_at = time.time() + args.duration
            burners = [multiprocessing.Process(target=burn, args=(stop_at,), daemon=True) for _ in range(args.cpu_burners)]
            for burner in burners:
                burner.start()
            latencies, statuses, logins = defaultdict(list), defaultdict(int), []
            route_errors = defaultdict(lambda: defaultdict(int))
            lock = threading.Lock()

            def worker(seed: int) -> None:
                local = random.Random(seed)
                # Idle keep-alive connections expire before uvicorn's 5 s server timeout, so a reused connection is never one
                # the server is closing at that moment (that race shows up as ReadError and is not a server failure).
                with httpx.Client(base_url=base, headers=headers, timeout=60, limits=httpx.Limits(keepalive_expiry=2.0)) as client:
                    while time.time() < stop_at:
                        url = local.choice(urls)
                        started = time.perf_counter()
                        try:
                            code = client.get(url).status_code
                        except httpx.HTTPError as exc:
                            code = type(exc).__name__
                        with lock:
                            latencies[url.split("?")[0]].append(time.perf_counter() - started)
                            statuses[str(code)] += 1
                            if isinstance(code, str) or code >= 500:
                                route_errors[url.split("?")[0]][str(code)] += 1

            def login_probe() -> None:
                with httpx.Client(base_url=base, timeout=60) as client:
                    while time.time() < stop_at:
                        started = time.perf_counter()
                        try:
                            code = client.post("/auth/login", data={"username": username, "password": password}).status_code
                        except httpx.HTTPError as exc:
                            code = type(exc).__name__
                        logins.append((code, time.perf_counter() - started))
                        time.sleep(args.login_interval)

            threads = [threading.Thread(target=worker, args=(rng.randrange(2**31),)) for _ in range(args.workers)]
            threads.append(threading.Thread(target=login_probe))
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            for burner in burners:
                burner.join(timeout=5)
            pool = httpx.get(f"{base}/system/db-pool", timeout=120).json()
        finally:
            backend.terminate()
            try:
                backend.wait(timeout=20)
            except subprocess.TimeoutExpired:
                backend.kill()
        log_tail = (state / "backend.log").read_text(encoding="utf-8", errors="replace").count("QueuePool limit")
    per_route = sorted(({"route": route, "count": len(values), "p50_s": percentile(values, 0.5), "p95_s": percentile(values, 0.95),
                         "max_s": round(max(values), 3)} for route, values in latencies.items()), key=lambda row: row["p95_s"] or 0, reverse=True)
    login_latency = [seconds for code, seconds in logins]
    report = {"settings": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()}, "endpoints_exercised": len(urls),
              "requests": sum(statuses.values()), "status_counts": dict(statuses),
              "login": {"attempts": len(logins), "failures": sum(1 for code, _ in logins if code != 200),
                        "failure_codes": sorted({str(code) for code, _ in logins if code != 200}),
                        "p50_s": percentile(login_latency, 0.5), "p95_s": percentile(login_latency, 0.95),
                        "max_s": round(max(login_latency), 3) if login_latency else None},
              "pool_timeout_log_lines": log_tail, "server_error_routes": {route: dict(codes) for route, codes in route_errors.items()}, "slowest_routes": per_route[:15], "server_pool": pool}
    report["failure_reasons"] = failure_reasons(report)
    report["status"] = "FAILED" if report["failure_reasons"] else "PASSED_BOUNDED_SYNTHETIC_PROFILE"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    summary = {key: report[key] for key in ("endpoints_exercised", "requests", "status_counts", "login", "pool_timeout_log_lines")}
    summary["max_checked_out"] = pool.get("max_checked_out")
    summary["pool_timeouts"] = pool.get("timeouts")
    summary["top_holders"] = [(r["route"], r["max_s"], r["total_s"]) for r in pool.get("connection_holds_by_route", [])[:6]]
    print(json.dumps(summary, indent=2))
    return 1 if report["failure_reasons"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
