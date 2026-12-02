"""Dispatch-time headroom check, not a reservation or a process memory ceiling.

Use host available memory and visible Linux memory-controller headroom. Neither
can predict a job's future peak or replace OS limits and process supervision.
No paths, exception messages, job payloads or identifiers enter telemetry.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import re
import sys

import psutil

MIB = 1024 ** 2
PLATFORM = sys.platform
MAX_SNAPSHOT_AGE_SECONDS = 1.0


def configured_floor_mib() -> int | None:
    try:
        value = int(os.getenv("MEDTWIN_MIN_AVAILABLE_MEMORY_MIB", "1024"))
        if value < 0: raise ValueError
        return value
    except ValueError:
        return None  # invalid is not the operator's explicit zero/disabled choice


MIN_AVAILABLE_MEMORY_MIB = configured_floor_mib()


def _nonnegative(text: str) -> int:
    if not text.strip().isdigit(): raise ValueError("INVALID_MEMORY_COUNTER")
    return int(text.strip())


def _unescape_mount(value: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)


def cgroup_headroom(proc: Path = Path("/proc")) -> tuple[list[int], list[str]]:
    """Resolve this process's v1/v2 memberships and all visible ancestors.

    Unresolvable or unreadable membership fails closed rather than treating
    host-wide RAM as container RAM. An unlimited leaf cannot override a parent.
    Hidden ancestors outside the mount/namespace cannot be measured here.
    """
    memberships = []
    for line in (proc / "self/cgroup").read_text().splitlines():
        hierarchy, controllers, group = line.split(":", 2)
        if hierarchy == "0" and not controllers: memberships.append(("cgroup2", group))
        elif "memory" in controllers.split(","): memberships.append(("cgroup", group))
    mounts = []
    for line in (proc / "self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        fields, extra = left.split(), right.split()
        if len(fields) < 6 or len(extra) < 3: raise ValueError("INVALID_MOUNT_METADATA")
        if extra[0] == "cgroup2" or (extra[0] == "cgroup" and "memory" in extra[2].split(",")):
            mounts.append((extra[0], PurePosixPath(_unescape_mount(fields[3])), Path(_unescape_mount(fields[4]))))
    budgets, scopes = [], []
    for kind, group_text in memberships:
        group = PurePosixPath(group_text)
        if not group.is_absolute() or ".." in group.parts: raise ValueError("UNRESOLVED_MEMORY_MEMBERSHIP")
        resolved = []
        for fs, root, mount in mounts:
            if fs != kind: continue
            if group.is_relative_to(root): relative = group.relative_to(root)
            elif group == PurePosixPath("/"): relative = PurePosixPath(".")  # namespaced root
            else: continue
            mount = mount.resolve(strict=True)
            leaf = (mount / str(relative)).resolve(strict=True)
            if not leaf.is_relative_to(mount): raise ValueError("MEMORY_MEMBERSHIP_OUTSIDE_MOUNT")
            # A bind mount whose root differs from the membership can be unrelated.
            # For the namespaced-root case, verify this process is actually in it.
            if not group.is_relative_to(root):
                pids = (leaf / "cgroup.procs").read_text().split()
                if str(os.getpid()) not in pids: continue
            resolved.append((leaf, mount))
        if not resolved: raise ValueError("MEMORY_MEMBERSHIP_NOT_VISIBLE")
        for leaf, mount in resolved:
            node = leaf
            while True:
                maximum = node / ("memory.max" if kind == "cgroup2" else "memory.limit_in_bytes")
                usage = node / ("memory.current" if kind == "cgroup2" else "memory.usage_in_bytes")
                try: limit_text = maximum.read_text().strip()
                except FileNotFoundError:
                    if usage.exists(): raise ValueError("INCOMPLETE_MEMORY_COUNTERS")
                    # Root or controller-disabled node: its visible ancestors
                    # can still enforce limits. Other I/O faults are not ignored.
                else:
                    used = _nonnegative(usage.read_text())
                    # Follow Docker's working-set convention: inactive file cache
                    # is reclaimable and must not permanently stall a warm queue.
                    # This remains an estimate, not immediately allocatable RAM.
                    stats = dict(line.split() for line in (node / "memory.stat").read_text().splitlines())
                    key = "inactive_file" if kind == "cgroup2" else "total_inactive_file"
                    inactive = _nonnegative(stats.get(key, "0"))
                    working_set = max(0, used - min(inactive, used))
                    if kind != "cgroup2" or limit_text != "max":
                        budgets.append(max(0, _nonnegative(limit_text) - working_set))
                if node == mount: break
                node = node.parent
        scopes.append("VISIBLE_CGROUP_V2" if kind == "cgroup2" else "VISIBLE_CGROUP_V1")
    return budgets, scopes


def check() -> dict:
    floor = MIN_AVAILABLE_MEMORY_MIB
    result = {"enabled": floor != 0, "minimum_available_mib": floor,
        "scope": "DISPATCH_TIME_SNAPSHOT_NOT_A_MEMORY_RESERVATION",
        "cgroup_headroom_estimate": "LIMIT_MINUS_USAGE_EXCLUDING_INACTIVE_FILE_CACHE",
        "maximum_dispatch_snapshot_age_seconds": MAX_SNAPSHOT_AGE_SECONDS,
        "process_memory_limit_enforced": False, "hidden_cgroup_ancestors_measured": False}
    if floor is None:
        return {**result, "allowed": False, "reason_code": "MEMORY_ADMISSION_CONFIG_INVALID"}
    if floor == 0:
        return {**result, "allowed": True, "reason_code": "MEMORY_ADMISSION_DISABLED_BY_OPERATOR"}
    try:
        memory = psutil.virtual_memory()
        if type(memory.available) is not int or not 0 <= memory.available <= memory.total:
            raise ValueError("INVALID_HOST_MEMORY_COUNTER")
        budgets, scopes = cgroup_headroom() if PLATFORM.startswith("linux") else ([], [])
        available = min([memory.available, *budgets])
        allowed = available >= floor * MIB
        return {**result, "allowed": allowed, "reason_code": "MEMORY_HEADROOM_AVAILABLE" if allowed else "MEMORY_HEADROOM_LOW",
            "effective_available_mib": available // MIB, "measurement_sources": ["HOST_AVAILABLE", *scopes]}
    except Exception as exc:
        return {**result, "allowed": False, "reason_code": "MEMORY_HEADROOM_UNAVAILABLE", "error_type": type(exc).__name__}
