"""Creation-time Job Object membership with explicitly inherited stdio only.

Windows 10/Server 2016+ PROC_THREAD_ATTRIBUTE_JOB_LIST removes the user-mode
create-then-assign gap. No claim is made about undocumented rollback semantics
if the creator disappears inside CreateProcessW. No worker lease is issued here.
Pipes are deliberately unsupported; callers supply log files or inherited stdio.
Inherited stdio may itself be a pipe; EOF waits for every inheriting member.
The dedicated supervisor must not concurrently use unrelated unsafe blanket
handle inheritance. The module lock serializes this module's creation paths.
"""
from __future__ import annotations

import ctypes as C
import os
import subprocess
import threading
from dataclasses import dataclass

DWORD, BOOL, HANDLE, SIZE_T = C.c_uint32, C.c_int32, C.c_void_p, C.c_size_t
PROCESS_CREATION_LOCK = threading.RLock()


class NativeJobError(RuntimeError):
    def __init__(self, operation: str, code: int = 0):
        self.operation, self.win_error = operation, code
        super().__init__(f"WINDOWS_JOB_{operation}:{code}")


def require(condition, operation):
    if not condition: raise NativeJobError(operation, C.get_last_error())


class ProcessInfo(C.Structure):
    _fields_ = [("hProcess",HANDLE),("hThread",HANDLE),("dwProcessId",DWORD),("dwThreadId",DWORD)]


class FileTime(C.Structure):
    _fields_ = [("low", DWORD), ("high", DWORD)]


@dataclass(frozen=True)
class NativeProcessIdentity:
    """Exact kernel creation identity, read through the owned process handle.

    FILETIME ticks are retained as an integer, never rounded through a Unix
    floating-point timestamp. This is ownership metadata, not shutdown proof.
    """
    pid: int
    created_filetime: int


class StartupInfo(C.Structure):
    _fields_ = [("cb",DWORD),("lpReserved",C.c_wchar_p),("lpDesktop",C.c_wchar_p),("lpTitle",C.c_wchar_p),
        *[(name,DWORD) for name in ("dwX","dwY","dwXSize","dwYSize","dwXCountChars","dwYCountChars","dwFillAttribute","dwFlags")],
        ("wShowWindow",C.c_uint16),("cbReserved2",C.c_uint16),("lpReserved2",HANDLE),
        ("hStdInput",HANDLE),("hStdOutput",HANDLE),("hStdError",HANDLE)]


class StartupInfoEx(C.Structure):
    _fields_ = [("StartupInfo",StartupInfo),("lpAttributeList",HANDLE)]


def configure_process_api(api):
    signatures = {
        "InitializeProcThreadAttributeList": (BOOL,[HANDLE,DWORD,DWORD,C.POINTER(SIZE_T)]),
        "UpdateProcThreadAttribute": (BOOL,[HANDLE,DWORD,SIZE_T,HANDLE,SIZE_T,HANDLE,C.POINTER(SIZE_T)]),
        "DeleteProcThreadAttributeList": (None,[HANDLE]),
        "CreateProcessW": (BOOL,[C.c_wchar_p,C.c_wchar_p,HANDLE,HANDLE,BOOL,DWORD,HANDLE,C.c_wchar_p,C.POINTER(StartupInfoEx),C.POINTER(ProcessInfo)]),
        "GetCurrentProcess": (HANDLE,[]),
        "GetStdHandle": (HANDLE,[DWORD]),
        "DuplicateHandle": (BOOL,[HANDLE,HANDLE,HANDLE,C.POINTER(HANDLE),DWORD,BOOL,DWORD]),
        "WaitForSingleObject": (DWORD,[HANDLE,DWORD]),
        "GetExitCodeProcess": (BOOL,[HANDLE,C.POINTER(DWORD)]),
        "GetProcessId": (DWORD,[HANDLE]),
        "GetProcessTimes": (BOOL,[HANDLE,*([C.POINTER(FileTime)]*4)]),
    }
    for name,(result,arguments) in signatures.items():
        function=getattr(api,name); function.restype,function.argtypes=result,arguments


class WindowsChild:
    """Minimal owned native process handle; all operations share the job lock."""
    def __init__(self, api, info: ProcessInfo, lock: threading.RLock):
        self.api,self.info,self.lock = api,info,lock
        self.returncode = None

    @property
    def pid(self): return int(self.info.dwProcessId)

    @property
    def exists(self): return bool(self.info.hProcess and self.pid)

    def identity(self) -> NativeProcessIdentity:
        with self.lock:
            if not self.exists: raise NativeJobError("PROCESS_IDENTITY_HANDLE_REQUIRED")
            actual_pid = self.api.GetProcessId(self.info.hProcess)
            if actual_pid != self.pid: raise NativeJobError("PROCESS_IDENTITY_PID_MISMATCH")
            created, exited, kernel, user = (FileTime() for _ in range(4))
            require(self.api.GetProcessTimes(self.info.hProcess,C.byref(created),C.byref(exited),
                                            C.byref(kernel),C.byref(user)),"PROCESS_CREATION_TIME")
            ticks = (int(created.high) << 32) | int(created.low)
            if ticks <= 0: raise NativeJobError("PROCESS_CREATION_TIME_INVALID")
            return NativeProcessIdentity(int(actual_pid), ticks)

    def poll(self):
        with self.lock:
            if self.returncode is not None: return self.returncode
            if not self.exists: return None
            result=self.api.WaitForSingleObject(self.info.hProcess,0)
            if result == 258: return None
            if result != 0: raise NativeJobError("WAIT_PROCESS",C.get_last_error())
            code=DWORD()
            require(self.api.GetExitCodeProcess(self.info.hProcess,C.byref(code)),"PROCESS_EXIT_CODE")
            self.returncode=int(code.value)
            return self.returncode

    def wait(self, timeout: float = 10):
        if not 0 <= timeout <= 60: raise ValueError("WINDOWS_CHILD_WAIT_BOUND_REQUIRED")
        with self.lock:
            if self.returncode is not None: return self.returncode
            if not self.exists: raise NativeJobError("PROCESS_NOT_CREATED")
            duplicate=HANDLE()
            current=self.api.GetCurrentProcess()
            require(self.api.DuplicateHandle(current,self.info.hProcess,current,C.byref(duplicate),0,False,0x2),"DUPLICATE_WAIT_HANDLE")
        # A blocking wait must not prevent another thread from terminating the
        # job. The duplicated handle retains the original process identity.
        try:
            result=self.api.WaitForSingleObject(duplicate,int(timeout*1000))
            if result == 258: raise subprocess.TimeoutExpired("owned-windows-child",timeout)
            if result != 0: raise NativeJobError("WAIT_PROCESS",C.get_last_error())
            return self.poll()
        finally: self.api.CloseHandle(duplicate)

    def close_exited_handles(self):
        with self.lock:
            if self.exists and self.poll() is None: raise NativeJobError("PROCESS_STILL_ACTIVE")
            for name in ("hThread","hProcess"):
                handle=getattr(self.info,name)
                if handle:
                    require(self.api.CloseHandle(handle),"CLOSE_CHILD_HANDLE")
                    setattr(self.info,name,None)


def current_process_identity() -> NativeProcessIdentity:
    """Current process identity through its kernel pseudo-handle, never PID reopen."""
    if os.name != "nt":raise NativeJobError("PLATFORM_UNAVAILABLE")
    api=C.WinDLL("kernel32",use_last_error=True)
    configure_process_api(api)
    info=ProcessInfo(hProcess=api.GetCurrentProcess(),dwProcessId=os.getpid())
    return WindowsChild(api,info,threading.RLock()).identity()


def _stdio(api, target, standard, duplicates):
    import msvcrt
    null_fd=None
    try:
        if target == subprocess.PIPE: raise ValueError("WINDOWS_JOB_PIPE_UNSUPPORTED_USE_LOG_FILE")
        if target == subprocess.DEVNULL:
            null_fd=os.open(os.devnull,os.O_RDONLY if standard == -10 else os.O_WRONLY)
            original=msvcrt.get_osfhandle(null_fd)
        elif target is None:
            original=api.GetStdHandle(DWORD(standard).value)
            if original in (None,0,HANDLE(-1).value):
                null_fd=os.open(os.devnull,os.O_RDONLY if standard == -10 else os.O_WRONLY)
                original=msvcrt.get_osfhandle(null_fd)
        else:
            original=msvcrt.get_osfhandle(target if isinstance(target,int) else target.fileno())
        duplicate=HANDLE()
        current=api.GetCurrentProcess()
        require(api.DuplicateHandle(current,original,current,C.byref(duplicate),0,True,0x2),"DUPLICATE_STDIO")
        duplicates.append(duplicate.value)
        return duplicate.value
    finally:
        if null_fd is not None: os.close(null_fd)


def create_suspended(api, job_handle, command, info: ProcessInfo, *, cwd, env, stdout, stderr, stdin=None, below_normal_priority=False):
    with PROCESS_CREATION_LOCK:
        return _create_suspended(api,job_handle,command,info,cwd=cwd,env=env,stdout=stdout,stderr=stderr,stdin=stdin,
                                 below_normal_priority=below_normal_priority)


def _create_suspended(api, job_handle, command, info: ProcessInfo, *, cwd, env, stdout, stderr, stdin=None, below_normal_priority=False):
    """Populate an already registered info structure during the native call."""
    if not isinstance(env,dict) or any(not isinstance(k,str) or not isinstance(v,str) or "\0" in k+v or "=" in k for k,v in env.items()):
        raise ValueError("WINDOWS_JOB_EXPLICIT_ENVIRONMENT_REQUIRED")
    if len({key.casefold() for key in env}) != len(env): raise ValueError("WINDOWS_JOB_DUPLICATE_ENVIRONMENT_KEYS")
    if any(value == subprocess.PIPE for value in (stdin,stdout,stderr)): raise ValueError("WINDOWS_JOB_PIPE_UNSUPPORTED_USE_LOG_FILE")
    if not os.path.isabs(command[0]): raise ValueError("WINDOWS_JOB_ABSOLUTE_EXECUTABLE_REQUIRED")
    duplicates=[]
    attributes=None
    initialized=False
    try:
        startup=StartupInfoEx(); startup.StartupInfo.cb=C.sizeof(startup); startup.StartupInfo.dwFlags=0x100
        startup.StartupInfo.hStdInput=_stdio(api,subprocess.DEVNULL if stdin is None else stdin,-10,duplicates)
        startup.StartupInfo.hStdOutput=_stdio(api,stdout,-11,duplicates)
        startup.StartupInfo.hStdError=startup.StartupInfo.hStdOutput if stderr == subprocess.STDOUT else _stdio(api,stderr,-12,duplicates)
        size=SIZE_T()
        api.InitializeProcThreadAttributeList(None,2,0,C.byref(size))
        if not 1 <= size.value <= 65536: raise NativeJobError("ATTRIBUTE_BUFFER_SIZE_INVALID")
        attributes=C.create_string_buffer(size.value)
        require(api.InitializeProcThreadAttributeList(attributes,2,0,C.byref(size)),"INITIALIZE_ATTRIBUTES")
        initialized=True
        handles=(HANDLE*len(duplicates))(*duplicates)
        jobs=(HANDLE*1)(job_handle)
        require(api.UpdateProcThreadAttribute(attributes,0,0x00020002,C.byref(handles),C.sizeof(handles),None,None),"STDIO_HANDLE_LIST")
        require(api.UpdateProcThreadAttribute(attributes,0,0x0002000D,C.byref(jobs),C.sizeof(jobs),None,None),"CREATION_JOB_LIST")
        startup.lpAttributeList=C.cast(attributes,HANDLE)
        environment=C.create_unicode_buffer("\0".join(f"{key}={env[key]}" for key in sorted(env,key=str.casefold))+"\0\0")
        line=C.create_unicode_buffer(subprocess.list2cmdline(command))
        flags = 0x00080000 | 0x00000400 | 0x00000004 | 0x08000000
        if below_normal_priority:
            flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
        require(api.CreateProcessW(command[0],line,None,None,True,flags,
            environment,str(cwd) if cwd is not None else None,C.byref(startup),C.byref(info)),"CREATE_CONTAINED_PROCESS")
    finally:
        if initialized: api.DeleteProcThreadAttributeList(attributes)
        for handle in duplicates: api.CloseHandle(handle)
