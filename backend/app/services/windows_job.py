"""Windows-native worker containment using an unnamed kernel Job Object.

The ceiling is aggregate *committed virtual memory* for job members, not RSS,
GPU VRAM, WSL VM memory, or remote services. CreateProcess descendants inherit
membership; externally hosted processes (including WSL) do not. No breakaway
flag is enabled. Membership is supplied at creation through JOB_LIST and
verified before the suspended primary thread is resumed. Closing the
supervisor's last job handle kills remaining members.

Completion-port limit notifications are diagnostic only: Windows documents
that their delivery is not guaranteed. The kernel memory ceiling is enforced
independently. Callers must observe active_processes == 0 before releasing a
physical-capacity reservation; a stale heartbeat alone is not that proof.
"""
from __future__ import annotations

import ctypes as C
import os
import threading
import time
from .windows_process import NativeJobError, WindowsChild, ProcessInfo, create_suspended, configure_process_api, PROCESS_CREATION_LOCK

DWORD = C.c_uint32
BOOL = C.c_int32
HANDLE = C.c_void_p
SIZE_T = C.c_size_t
ULONGLONG = C.c_uint64

JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT = 9
JOB_OBJECT_MSG_JOB_MEMORY_LIMIT = 10
CREATE_SUSPENDED = 0x4
CREATE_NO_WINDOW = 0x08000000
WAIT_TIMEOUT = 258
ERROR_NO_MORE_FILES = 18


class _BasicLimits(C.Structure):
    _fields_ = [("PerProcessUserTimeLimit", C.c_int64), ("PerJobUserTimeLimit", C.c_int64),
        ("LimitFlags", DWORD), ("MinimumWorkingSetSize", SIZE_T), ("MaximumWorkingSetSize", SIZE_T),
        ("ActiveProcessLimit", DWORD), ("Affinity", SIZE_T), ("PriorityClass", DWORD), ("SchedulingClass", DWORD)]


class _IoCounters(C.Structure):
    _fields_ = [(name, ULONGLONG) for name in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtendedLimits(C.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", SIZE_T), ("JobMemoryLimit", SIZE_T), ("PeakProcessMemoryUsed", SIZE_T), ("PeakJobMemoryUsed", SIZE_T)]


class _Accounting(C.Structure):
    _fields_ = [("TotalUserTime", C.c_int64), ("TotalKernelTime", C.c_int64),
        ("ThisPeriodTotalUserTime", C.c_int64), ("ThisPeriodTotalKernelTime", C.c_int64),
        ("TotalPageFaultCount", DWORD), ("TotalProcesses", DWORD), ("ActiveProcesses", DWORD), ("TotalTerminatedProcesses", DWORD)]


class _CompletionAssociation(C.Structure):
    _fields_ = [("CompletionKey", HANDLE), ("CompletionPort", HANDLE)]


def _kernel():
    if os.name != "nt":
        raise NativeJobError("PLATFORM_UNAVAILABLE")
    api = C.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": (HANDLE, [HANDLE, C.c_wchar_p]),
        "SetInformationJobObject": (BOOL, [HANDLE, C.c_int32, HANDLE, DWORD]),
        "QueryInformationJobObject": (BOOL, [HANDLE, C.c_int32, HANDLE, DWORD, C.POINTER(DWORD)]),
        "IsProcessInJob": (BOOL, [HANDLE, HANDLE, C.POINTER(BOOL)]),
        "TerminateJobObject": (BOOL, [HANDLE, DWORD]),
        "CreateIoCompletionPort": (HANDLE, [HANDLE, HANDLE, SIZE_T, DWORD]),
        "GetQueuedCompletionStatus": (BOOL, [HANDLE, C.POINTER(DWORD), C.POINTER(SIZE_T), C.POINTER(HANDLE), DWORD]),
        "GetProcessIdOfThread": (DWORD, [HANDLE]),
        "ResumeThread": (DWORD, [HANDLE]),
        "CloseHandle": (BOOL, [HANDLE]),
    }
    for name, (result, arguments) in signatures.items():
        function = getattr(api, name)
        function.restype, function.argtypes = result, arguments
    configure_process_api(api)
    return api


class WindowsJob:
    """One owned process root and its native descendants; no automatic restart."""
    def __init__(self, memory_limit_bytes: int | None, max_processes: int | None = 64):
        if memory_limit_bytes is not None and (type(memory_limit_bytes) is not int or not 32*1024**2 <= memory_limit_bytes <= min(1024**4, SIZE_T(-1).value)):
            raise ValueError("WINDOWS_JOB_MEMORY_LIMIT_INVALID")
        if max_processes is not None and (type(max_processes) is not int or not 1 <= max_processes <= 1024): raise ValueError("WINDOWS_JOB_PROCESS_LIMIT_INVALID")
        self.api = _kernel()
        self._lock = threading.RLock()
        self._state = "NEW"
        self._closing = False
        self.handle = self.port = None
        self.process = None
        self.memory_limit_bytes = memory_limit_bytes
        self._shutdown_confirmed = False
        try:
            self.handle = self.api.CreateJobObjectW(None, None)
            self._require(bool(self.handle), "CREATE")
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if memory_limit_bytes is not None:
                limits.BasicLimitInformation.LimitFlags |= JOB_OBJECT_LIMIT_JOB_MEMORY
                limits.JobMemoryLimit = memory_limit_bytes
            if max_processes is not None:
                limits.BasicLimitInformation.LimitFlags |= JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                limits.BasicLimitInformation.ActiveProcessLimit = max_processes
            self._require(self.api.SetInformationJobObject(self.handle, 9, C.byref(limits), C.sizeof(limits)), "SET_LIMITS")
            self.port = self.api.CreateIoCompletionPort(HANDLE(-1), None, 0, 1)
            self._require(bool(self.port), "CREATE_COMPLETION_PORT")
            association = _CompletionAssociation(HANDLE(1), self.port)
            self._require(self.api.SetInformationJobObject(self.handle, 7, C.byref(association), C.sizeof(association)), "ASSOCIATE_COMPLETION_PORT")
            actual = self.snapshot()
            if (actual["memory_limit_bytes"] != (memory_limit_bytes or 0)
                    or actual["memory_limit_enabled"] != (memory_limit_bytes is not None)
                    or not actual["kill_on_close"] or actual["active_process_limit"] != max_processes):
                raise NativeJobError("LIMIT_VERIFICATION_FAILED")
        except BaseException as original:
            try:self._close_handles()
            except BaseException as cleanup:original.add_note("Native constructor cleanup failed: "+type(cleanup).__name__)
            raise

    @staticmethod
    def _require(condition, operation):
        if not condition: raise NativeJobError(operation, C.get_last_error())

    def _query(self, kind, structure):
        if not self.handle: raise NativeJobError("HANDLE_CLOSED")
        result = structure()
        self._require(self.api.QueryInformationJobObject(self.handle, kind, C.byref(result), C.sizeof(result), None), "QUERY")
        return result

    def snapshot(self) -> dict:
        with self._lock:
            limits = self._query(9, _ExtendedLimits)
            accounting = self._query(1, _Accounting)
            flags = limits.BasicLimitInformation.LimitFlags
            return {"scope": "WINDOWS_JOB_MEMBER_COMMIT_NOT_RSS_OR_GPU_OR_WSL", "state":self._state,
                "gpu_memory_limited": False, "wsl_memory_limited": False, "external_services_contained": False,
                "memory_limit_bytes": int(limits.JobMemoryLimit), "memory_limit_enabled": bool(flags & JOB_OBJECT_LIMIT_JOB_MEMORY),
                "active_process_limit": int(limits.BasicLimitInformation.ActiveProcessLimit) if flags & JOB_OBJECT_LIMIT_ACTIVE_PROCESS else None,
                "reported_peak_member_commit_bytes": int(limits.PeakJobMemoryUsed),
                "peak_counter_is_not_enforcement_proof": True, "active_processes": int(accounting.ActiveProcesses),
                "total_processes": int(accounting.TotalProcesses), "kill_on_close": bool(flags & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)}

    def spawn(self, command: list[str], *, cwd=None, env=None, stdin=None, stdout=None, stderr=None, before_resume=None, below_normal_priority=False):
        """Create contained and suspended, optionally persist identity, then run.

        before_resume(identity) executes synchronously after membership/thread
        verification and before ResumeThread. It must durably record ownership
        or raise; only a None return is accepted. The hook alone is not evidence
        of a database commit or external-runtime containment. Activation needs
        the supervisor's separately tested transaction and clearance protocol.
        """
        # Consistent global-before-instance lock order prevents cross-instance
        # creation from overlapping inheritable stdio-handle lifetimes.
        with PROCESS_CREATION_LOCK, self._lock:
            if self.process is not None or not self.handle: raise NativeJobError("ROOT_ALREADY_ASSIGNED_OR_CLOSED")
            if not isinstance(command,list) or not command or any(not isinstance(value,str) or "\0" in value for value in command):
                raise ValueError("WINDOWS_JOB_COMMAND_VECTOR_REQUIRED")
            if before_resume is not None and not callable(before_resume):
                raise ValueError("WINDOWS_JOB_BEFORE_RESUME_CALLBACK_REQUIRED")
            self._shutdown_confirmed = False
            self._state = "SPAWNING"
            # Output storage and ownership exist before the native call. The
            # kernel receives the job list as part of creation, not in a second
            # assignment call after process creation has returned.
            info = ProcessInfo()
            self.process = WindowsChild(self.api,info,self._lock)
            try:
                create_suspended(self.api,self.handle,command,info,cwd=cwd,env=env,stdin=stdin,stdout=stdout,stderr=stderr,
                                 below_normal_priority=below_normal_priority)
                member=BOOL()
                self._require(self.api.IsProcessInJob(info.hProcess,self.handle,C.byref(member)),"VERIFY_MEMBERSHIP")
                if not member.value or self.api.GetProcessIdOfThread(info.hThread) != self.process.pid:
                    raise NativeJobError("MEMBERSHIP_OR_PRIMARY_THREAD_NOT_CONFIRMED")
                identity = self.process.identity()
                if before_resume is not None and before_resume(identity) is not None:
                    raise NativeJobError("BEFORE_RESUME_RESULT_INVALID")
                if self.api.ResumeThread(info.hThread) != 1: raise NativeJobError("RESUME_PRIMARY_THREAD",C.get_last_error())
                self._require(self.api.CloseHandle(info.hThread),"CLOSE_PRIMARY_THREAD")
                info.hThread=None
                self._state = "RUNNING"
                return self.process
            except BaseException as original:
                self._state = "STOPPING"
                try:
                    if not self.terminate():original.add_note("Owned native cleanup remains unconfirmed; handles retained")
                except BaseException as cleanup:
                    original.add_note("Owned native cleanup remains unconfirmed: "+type(cleanup).__name__)
                raise

    def poll_event(self, timeout_ms: int = 0):
        if type(timeout_ms) is not int or not 0 <= timeout_ms <= 1000: raise ValueError("WINDOWS_JOB_POLL_BOUND_REQUIRED")
        with self._lock:
            if not self.port: raise NativeJobError("HANDLE_CLOSED")
            message, key, process = DWORD(), SIZE_T(), HANDLE()
            success = self.api.GetQueuedCompletionStatus(self.port, C.byref(message), C.byref(key), C.byref(process), timeout_ms)
            if not success:
                error = C.get_last_error()
                if error == WAIT_TIMEOUT: return None
                raise NativeJobError("POLL_COMPLETION",error)
            return {"message": int(message.value), "member_process_id": process.value,
                    "memory_limit_message": message.value in {JOB_OBJECT_MSG_JOB_MEMORY_LIMIT,JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT}}

    @property
    def shutdown_confirmed(self):
        with self._lock: return self._shutdown_confirmed

    def wait_quiescent(self, timeout: float = 10) -> bool:
        if not 0 <= timeout <= 30: raise ValueError("WINDOWS_JOB_SHUTDOWN_BOUND_REQUIRED")
        deadline = time.monotonic()+timeout
        while True:
            with self._lock:
                if self._state == "SPAWNING": return False
                if not self.handle: return self._shutdown_confirmed
                actual = self.snapshot()
                if self.process is None or not self.process.pid: return False
                if actual["total_processes"] >= 1 and actual["active_processes"] == 0 and self.process.poll() is not None:
                    self._shutdown_confirmed = True
                    self._state = "QUIESCENT"
                    return True
            if time.monotonic() >= deadline: return False
            time.sleep(.02)

    def terminate(self, exit_code: int = 72, timeout: float = 10) -> bool:
        with self._lock:
            if self._state == "SPAWNING": raise NativeJobError("SPAWN_IN_PROGRESS")
            if not self.handle: return self._shutdown_confirmed
            if self.snapshot()["active_processes"]:
                self._require(self.api.TerminateJobObject(self.handle, exit_code), "TERMINATE")
        return self.wait_quiescent(timeout)

    def _close_handles(self):
        errors = []
        for name in ("handle", "port"):
            handle = getattr(self,name,None)
            if handle:
                try:
                    self._require(self.api.CloseHandle(handle),"CLOSE_"+name.upper())
                    setattr(self,name,None)
                except BaseException as error:
                    errors.append(error)
        if errors:
            for error in errors[1:]:
                errors[0].add_note("Independent native handle cleanup failed: "+type(error).__name__)
            raise errors[0]

    def close(self) -> bool:
        with self._lock:
            if self._state == "SPAWNING" or self._closing: raise NativeJobError("LIFECYCLE_OPERATION_IN_PROGRESS")
            if not self.handle:
                # A successful job close followed by failed port close must
                # remain retryable. No new shutdown proof is inferred here.
                self._close_handles()
                self._state = "CLOSED"
                return self._shutdown_confirmed
            self._closing=True
            try:
                empty = (self.process is None or not self.process.exists) and self.snapshot()["total_processes"] == 0
                if empty:
                    self._close_handles(); self._state="CLOSED"
                    return False  # no owned-root shutdown proof was produced
                if not self.terminate(): return False  # keep handles for a later proof attempt
                self.process.close_exited_handles()
                self._close_handles(); self._state="CLOSED"
                return self._shutdown_confirmed
            finally: self._closing=False

    def __enter__(self): return self

    def __exit__(self, kind, error, _traceback):
        try:confirmed=self.close()
        except BaseException as cleanup:
            if error is None:raise
            error.add_note("Native context cleanup failed; handles may remain: "+type(cleanup).__name__)
            return False
        if not confirmed and self.handle:
            if error is not None: error.add_note("Native shutdown unconfirmed; handles retained for retry")
            else: raise NativeJobError("SHUTDOWN_NOT_CONFIRMED_HANDLES_RETAINED")
