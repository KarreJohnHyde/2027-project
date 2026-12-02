"""Real Windows kernel controls: synthetic processes only, no ML/GPU/data."""
import ctypes as C
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import psutil
import pytest

from app.services.windows_job import WindowsJob, NativeJobError, _BasicLimits, _ExtendedLimits, _Accounting, _CompletionAssociation
from app.services.windows_process import ProcessInfo, StartupInfo, StartupInfoEx, NativeProcessIdentity

MIB=1024**2
WINDOWS=pytest.mark.skipif(os.name!="nt",reason="Windows kernel Job Object integration")
ALLOCATOR="""
import ctypes as C,json
k=C.WinDLL('kernel32',use_last_error=True)
k.VirtualAlloc.restype=C.c_void_p
k.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32,C.c_uint32]
k.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32]
p=k.VirtualAlloc(None,96*1024**2,0x3000,0x04)
print(json.dumps({'allocated':bool(p),'error':C.get_last_error()}),flush=True)
if p:k.VirtualFree(p,0,0x8000)
"""


def child_env():
    allowed={"SYSTEMROOT","WINDIR","PATH","TEMP","TMP","USERPROFILE","APPDATA","LOCALAPPDATA","COMSPEC","PATHEXT"}
    return {**{k:v for k,v in os.environ.items() if k.upper() in allowed},"CUDA_VISIBLE_DEVICES":"-1",
            "PYTHONPATH":str(Path(__file__).resolve().parents[1])}


def run_script(job, script, folder, executable=None):
    out,err=folder/"out.json",folder/"err.txt"
    with out.open("wb") as output,err.open("wb") as errors:
        child=job.spawn([executable or sys.executable,"-c",script],env=child_env(),stdout=output,stderr=errors)
        child.wait(20)
    return child,out.read_bytes(),err.read_bytes()


@pytest.mark.parametrize("value",[0,True,-1,16*MIB,2**100,"4096"])
def test_invalid_ceiling_refuses_before_process_creation(value):
    with pytest.raises(ValueError,match="MEMORY_LIMIT_INVALID"): WindowsJob(value)


@WINDOWS
def test_native_structure_layout_matches_windows_64bit_abi():
    if C.sizeof(C.c_void_p)==8:
        assert [C.sizeof(t) for t in (_BasicLimits,_ExtendedLimits,_Accounting,_CompletionAssociation,ProcessInfo,StartupInfo,StartupInfoEx)] == [64,144,48,16,24,104,112]


@WINDOWS
@pytest.mark.parametrize("limit_mib,expected",[(64,False),(256,True)])
def test_kernel_commit_limit_with_larger_budget_sensitivity_control(tmp_path,limit_mib,expected):
    with WindowsJob(limit_mib*MIB) as job:
        child,output,error=run_script(job,ALLOCATOR,tmp_path)
        assert child.returncode==0,error.decode(errors="replace")
        result=json.loads(output)
        assert result["allocated"] is expected
        if not expected: assert result["error"] in {8,14,1455,1816}
        assert job.wait_quiescent(5)
        actual=job.snapshot()
        assert actual["memory_limit_bytes"]==limit_mib*MIB and actual["memory_limit_enabled"] and actual["kill_on_close"]
        assert actual["active_processes"]==0
    assert job.shutdown_confirmed


@WINDOWS
@pytest.mark.parametrize("limit_mib,expected",[(192,False),(320,True)])
def test_descendants_share_one_commit_budget(tmp_path,limit_mib,expected):
    script="""
import ctypes as C,json,subprocess,sys
k=C.WinDLL('kernel32',use_last_error=True)
k.VirtualAlloc.restype=C.c_void_p
k.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32,C.c_uint32]
k.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32]
p=k.VirtualAlloc(None,112*1024**2,0x3000,0x04)
r=subprocess.run([sys.executable,'-c',CHILD_CODE],capture_output=True,timeout=10)
print(json.dumps({'parent_allocated':bool(p),'child_returncode':r.returncode,'child':json.loads(r.stdout)}),flush=True)
if p:k.VirtualFree(p,0,0x8000)
""".replace("CHILD_CODE",repr(ALLOCATOR.replace("96*1024**2","112*1024**2")))
    with WindowsJob(limit_mib*MIB) as job:
        child,output,error=run_script(job,script,tmp_path)
        assert child.returncode==0,error.decode(errors="replace")
        result=json.loads(output)
        assert result["parent_allocated"] and result["child_returncode"]==0 and result["child"]["allocated"] is expected
        assert job.wait_quiescent(5)
        actual=job.snapshot()
        assert actual["total_processes"]>=2 and actual["active_processes"]==0
        assert actual["reported_peak_member_commit_bytes"]>=112*MIB  # not enforcement proof


@WINDOWS
def test_creation_job_list_failure_never_executes_user_code(tmp_path,monkeypatch):
    marker=tmp_path/"must-not-execute.txt"
    with WindowsJob(128*MIB) as job:
        original=job.api.UpdateProcThreadAttribute
        def reject_job_list(*args):
            if args[2]==0x0002000D: return False
            return original(*args)
        monkeypatch.setattr(job.api,"UpdateProcThreadAttribute",reject_job_list)
        with pytest.raises(NativeJobError,match="CREATION_JOB_LIST"):
            job.spawn([sys.executable,"-c","from pathlib import Path; Path("+repr(str(marker))+").write_text('unexpected')"],
                      env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert not marker.exists() and not job.process.exists and not job.shutdown_confirmed
        assert job.snapshot()["total_processes"]==0


@WINDOWS
def test_idle_zero_is_not_owned_shutdown_proof_and_cannot_become_sticky():
    with WindowsJob(128*MIB) as job:
        assert not job.wait_quiescent(0) and not job.shutdown_confirmed
        child=job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert child.poll() is None and not job.shutdown_confirmed
        assert job.terminate(72,5) and job.shutdown_confirmed
    unused=WindowsJob(128*MIB)
    assert unused.close() is False and not unused.shutdown_confirmed


@WINDOWS
def test_reentrant_creation_window_cannot_confirm_or_close(tmp_path,monkeypatch):
    with WindowsJob(128*MIB) as job:
        original=job.api.CreateProcessW
        observed=[]
        def inspect_creation(*args):
            observed.append(job.wait_quiescent(0))
            assert not job.shutdown_confirmed
            with pytest.raises(NativeJobError,match="IN_PROGRESS"): job.close()
            result=original(*args)
            observed.append(job.wait_quiescent(0))
            assert not job.shutdown_confirmed
            return result
        monkeypatch.setattr(job.api,"CreateProcessW",inspect_creation)
        child,_,error=run_script(job,"print('ready')",tmp_path)
        assert child.returncode==0,error.decode(errors="replace")
        assert observed==[False,False] and job.wait_quiescent(5)


@WINDOWS
def test_failed_resume_or_interrupt_after_creation_cleans_owned_root(tmp_path,monkeypatch):
    marker=tmp_path/"must-not-run.txt"
    script="from pathlib import Path;Path("+repr(str(marker))+").write_text('unexpected')"
    with WindowsJob(128*MIB) as job:
        monkeypatch.setattr(job.api,"ResumeThread",lambda *_:0xFFFFFFFF)
        with pytest.raises(NativeJobError,match="RESUME_PRIMARY_THREAD"):
            job.spawn([sys.executable,"-c",script],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert not marker.exists() and job.shutdown_confirmed and job.process.poll() is not None
    with WindowsJob(128*MIB) as interrupted:
        original=interrupted.api.CreateProcessW
        def interrupt(*args):
            original(*args)
            raise KeyboardInterrupt()
        monkeypatch.setattr(interrupted.api,"CreateProcessW",interrupt)
        with pytest.raises(KeyboardInterrupt):
            interrupted.spawn([sys.executable,"-c",script],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert not marker.exists() and interrupted.shutdown_confirmed and interrupted.process.poll() is not None


@WINDOWS
def test_unconfirmed_close_keeps_handles_for_later_proof(monkeypatch):
    job=WindowsJob(128*MIB)
    try:
        job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        original=job.terminate; handle,port=job.handle,job.port
        with monkeypatch.context() as patch:
            patch.setattr(job,"terminate",lambda *args,**kwargs:False)
            assert job.close() is False and not job.shutdown_confirmed
            assert job.handle==handle and job.port==port and job.snapshot()["active_processes"]>0
        assert job.terminate==original and job.close() and job.shutdown_confirmed
    finally: job.close()


@WINDOWS
def test_concurrent_close_waits_for_creation_instead_of_closing_creation_handles(monkeypatch):
    job=WindowsJob(128*MIB)
    created,release,closed=threading.Event(),threading.Event(),threading.Event()
    errors=[]; results=[]
    original=job.api.CreateProcessW
    def pause_after_creation(*args):
        result=original(*args); created.set()
        if not release.wait(10): raise TimeoutError("CONTROLLED_CREATION_WINDOW_TIMEOUT")
        return result
    monkeypatch.setattr(job.api,"CreateProcessW",pause_after_creation)
    def spawn():
        try: job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except BaseException as exc: errors.append(type(exc).__name__)
    def close():
        try: results.append(job.close())
        except BaseException as exc: errors.append(type(exc).__name__)
        finally: closed.set()
    starter=threading.Thread(target=spawn); closer=threading.Thread(target=close)
    try:
        starter.start(); assert created.wait(10)
        closer.start(); assert not closed.wait(.1)
        release.set(); starter.join(10); closer.join(10)
        assert not starter.is_alive() and not closer.is_alive() and not errors
        assert results==[True] and job.shutdown_confirmed and job.process.poll() is not None
    finally:
        release.set(); starter.join(10)
        if closer.ident is not None: closer.join(10)
        job.close()


@WINDOWS
def test_root_exit_does_not_hide_live_descendants(tmp_path):
    marker=tmp_path/"leaf-ready.txt"
    leaf="from pathlib import Path;import time;Path("+repr(str(marker))+").write_text('ready');time.sleep(30)"
    parent="import subprocess,sys;subprocess.Popen([sys.executable,'-c',"+repr(leaf)+"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
    with WindowsJob(256*MIB) as job:
        child=job.spawn([sys.executable,"-c",parent],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert child.wait(10)==0
        deadline=time.monotonic()+10
        while not marker.exists():
            assert time.monotonic()<deadline
            time.sleep(.02)
        assert job.snapshot()["active_processes"]>=1 and not job.wait_quiescent(0)
        assert job.terminate(timeout=5) and job.shutdown_confirmed


@WINDOWS
def test_abrupt_supervisor_exit_kills_members_without_python_cleanup(tmp_path):
    marker=tmp_path/"members.json"
    controller="""
from pathlib import Path
import json,os,sys,time,subprocess,psutil
from app.services.windows_job import WindowsJob
job=WindowsJob(128*1024**2)
child=job.spawn([sys.executable,'-c','import time;time.sleep(30)'],env=dict(os.environ),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
deadline=time.monotonic()+10
while job.snapshot()['active_processes']<2:
    if time.monotonic()>deadline:raise RuntimeError('SYNTHETIC_START_TIMEOUT')
    time.sleep(.02)
parent=psutil.Process(child.pid)
Path(MARKER).write_text(json.dumps([{'pid':p.pid,'created':p.create_time()} for p in [parent,*parent.children(recursive=True)]]))
os._exit(29)
""".replace("MARKER",repr(str(marker)))
    # The outer envelope is kept open until the inner cleanup is asserted.
    with WindowsJob(256*MIB) as outer:
        child,_,error=run_script(outer,controller,tmp_path)
        assert child.returncode==29,error.decode(errors="replace")
        members=json.loads(marker.read_text()); deadline=time.monotonic()+10
        while True:
            alive=[]
            for member in members:
                try:
                    process=psutil.Process(member["pid"])
                    if process.create_time()==member["created"] and process.is_running():alive.append(process)
                except psutil.NoSuchProcess:pass
            if not alive:break
            assert time.monotonic()<deadline
            time.sleep(.02)
        assert outer.wait_quiescent(5)


@WINDOWS
def test_job_and_port_handles_are_not_inheritable_and_decoder_is_diagnostic_only():
    with WindowsJob(128*MIB) as job:
        get=job.api.GetHandleInformation; get.restype=C.c_int32; get.argtypes=[C.c_void_p,C.POINTER(C.c_uint32)]
        for handle in (job.handle,job.port):
            flags=C.c_uint32();assert get(handle,C.byref(flags)) and not flags.value&1
        assert job.poll_event(0) is None
        post=job.api.PostQueuedCompletionStatus;post.restype=C.c_int32;post.argtypes=[C.c_void_p,C.c_uint32,C.c_size_t,C.c_void_p]
        assert post(job.port,10,1,C.c_void_p(1234))
        assert job.poll_event(0)=={"message":10,"member_process_id":1234,"memory_limit_message":True}


@WINDOWS
@pytest.mark.parametrize("environment",[None,{"PATH":"a","Path":"b"},{"X":"bad\0value"}])
def test_environment_validation_refuses_before_native_creation(environment,monkeypatch):
    with WindowsJob(128*MIB) as job:
        calls=[]
        monkeypatch.setattr(job.api,"CreateProcessW",lambda *args:calls.append(args))
        with pytest.raises(ValueError,match="ENVIRONMENT"):
            job.spawn([sys.executable,"-c","print('must-not-run')"],env=environment,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert not calls and not job.shutdown_confirmed and not job.process.exists


@WINDOWS
@pytest.mark.parametrize("limit,expected_failure",[(1,True),(8,False)])
def test_active_process_ceiling_with_larger_budget_sensitivity_control(tmp_path,limit,expected_failure):
    script="""
import subprocess,sys,json
try:
    child=subprocess.run([sys.executable,'-c','print(1)'],capture_output=True,timeout=5)
    failed=child.returncode!=0
except OSError:
    failed=True
print(json.dumps({'child_creation_failed':failed}),flush=True)
"""
    with WindowsJob(256*MIB,max_processes=limit) as job:
        # Use the actual interpreter image for this stdlib-only control rather
        # than assuming a venv redirector adds a particular number of roots.
        child,output,error=run_script(job,script,tmp_path,executable=psutil.Process().exe())
        assert child.returncode==0,error.decode(errors="replace")
        assert json.loads(output)["child_creation_failed"] is expected_failure
        assert job.snapshot()["active_process_limit"]==limit and job.wait_quiescent(5)


@WINDOWS
def test_blocking_child_wait_does_not_block_concurrent_termination(monkeypatch):
    with WindowsJob(128*MIB) as job:
        child=job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        original=job.api.WaitForSingleObject
        waiting=threading.Event(); results=[]; errors=[]
        def observed_wait(handle,milliseconds):
            if milliseconds>0: waiting.set()
            return original(handle,milliseconds)
        monkeypatch.setattr(job.api,"WaitForSingleObject",observed_wait)
        def wait():
            try:results.append(child.wait(10))
            except BaseException as exc:errors.append(type(exc).__name__)
        thread=threading.Thread(target=wait)
        try:
            thread.start(); assert waiting.wait(5)
            started=time.monotonic()
            assert job.terminate(timeout=3)
            assert time.monotonic()-started<5
            thread.join(5)
            assert not thread.is_alive() and not errors and results==[72]
        finally:
            job.terminate(timeout=5);thread.join(5)


@WINDOWS
def test_failed_job_handle_close_can_retry_after_root_handle_was_closed(monkeypatch):
    job=WindowsJob(128*MIB)
    try:
        job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        original=job.api.CloseHandle; retained=job.handle; failed=[]
        def fail_once(handle):
            if handle==retained and not failed:
                failed.append(True);C.set_last_error(5);return False
            return original(handle)
        with monkeypatch.context() as patch:
            patch.setattr(job.api,"CloseHandle",fail_once)
            with pytest.raises(NativeJobError,match="CLOSE_HANDLE"):job.close()
            assert job.handle==retained and job.process.returncode is not None and not job.process.exists
        assert job.close() and job.shutdown_confirmed and job.handle is None
    finally:job.close()


@WINDOWS
def test_context_cleanup_error_does_not_mask_original_fault(monkeypatch):
    job=WindowsJob(128*MIB)
    try:
        with monkeypatch.context() as patch:
            with pytest.raises(ValueError,match="original-control-fault") as raised:
                with job:
                    job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    def fail(*args,**kwargs):raise NativeJobError("INJECTED_TERMINATION_FAILURE")
                    patch.setattr(job,"terminate",fail)
                    raise ValueError("original-control-fault")
            assert any("Native context cleanup failed" in note for note in raised.value.__notes__)
            assert not job.shutdown_confirmed and job.handle and job.snapshot()["active_processes"]>0
    finally:assert job.close()


@WINDOWS
def test_constructor_cleanup_error_does_not_mask_original_fault(monkeypatch):
    from types import SimpleNamespace
    api=SimpleNamespace(CreateJobObjectW=lambda *_:123,SetInformationJobObject=lambda *_:False,CloseHandle=lambda *_:False)
    monkeypatch.setattr("app.services.windows_job._kernel",lambda:api)
    with pytest.raises(NativeJobError,match="SET_LIMITS") as raised:WindowsJob(128*MIB)
    assert any("constructor cleanup failed" in note for note in raised.value.__notes__)


@WINDOWS
def test_requested_pipes_fail_explicitly_before_process_creation():
    with WindowsJob(128*MIB) as job:
        with pytest.raises(ValueError,match="PIPE_UNSUPPORTED"):
            job.spawn([sys.executable,"-c","print(1)"],env=child_env(),stdout=subprocess.PIPE)
        assert not job.process.exists and not job.shutdown_confirmed


@WINDOWS
def test_owned_identity_is_committed_before_primary_thread_runs(tmp_path):
    import sqlite3
    from dataclasses import FrozenInstanceError
    database, marker = tmp_path/"ownership.db", tmp_path/"executed.json"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE owned_root (pid INTEGER, created_filetime INTEGER)")
    script = """
import ctypes as C,json,os,sqlite3
from pathlib import Path
from app.services.windows_process import FileTime
api=C.WinDLL('kernel32',use_last_error=True)
api.GetCurrentProcess.restype=C.c_void_p
api.GetProcessTimes.argtypes=[C.c_void_p,*([C.POINTER(FileTime)]*4)]
values=[FileTime() for _ in range(4)]
assert api.GetProcessTimes(api.GetCurrentProcess(),*[C.byref(value) for value in values])
created=(values[0].high<<32)|values[0].low
with sqlite3.connect(DATABASE) as db:
    actual=db.execute('SELECT pid,created_filetime FROM owned_root').fetchone()
assert actual==(os.getpid(),created)
Path(MARKER).write_text(json.dumps({'ownership_visible_before_execution':True}))
""".replace("DATABASE",repr(str(database))).replace("MARKER",repr(str(marker)))
    with WindowsJob(256*MIB) as job:
        observed=[]
        def persist(identity):
            assert isinstance(identity,NativeProcessIdentity) and identity.created_filetime>0
            assert identity == job.process.identity() and job.process.poll() is None
            assert not marker.exists() and not job.wait_quiescent(0) and not job.shutdown_confirmed
            with pytest.raises(NativeJobError,match="IN_PROGRESS"):job.close()
            with pytest.raises(FrozenInstanceError):identity.pid=0
            with sqlite3.connect(database) as db:
                db.execute("INSERT INTO owned_root VALUES (?,?)",(identity.pid,identity.created_filetime))
            observed.append(identity)
        # The venv executable may be a redirector that starts another Python
        # process. Use the interpreter image for this root/self-identity control.
        with (tmp_path/"child-errors.txt").open("wb") as errors:
            child=job.spawn([psutil.Process().exe(),"-c",script],env=child_env(),stdout=subprocess.DEVNULL,
                            stderr=errors,before_resume=persist)
            code=child.wait(10)
        assert code==0,(tmp_path/"child-errors.txt").read_text(errors="replace")
        assert len(observed)==1 and observed[0].pid==child.pid
        assert json.loads(marker.read_text())["ownership_visible_before_execution"]
        assert job.wait_quiescent(5)


@WINDOWS
@pytest.mark.parametrize("fault",["write_failure","false_result","true_result","time_query","pid_mismatch"])
def test_identity_or_persistence_fault_cannot_resume_user_code(tmp_path,monkeypatch,fault):
    marker=tmp_path/"must-not-execute.txt"
    script="from pathlib import Path;Path("+repr(str(marker))+").write_text('unexpected')"
    with WindowsJob(128*MIB) as job:
        resumes=[]
        original=job.api.ResumeThread
        def resume(*args):resumes.append(True);return original(*args)
        monkeypatch.setattr(job.api,"ResumeThread",resume)
        def persist(_identity):
            if fault=="write_failure":raise RuntimeError("SYNTHETIC_COMMIT_FAILURE")
            if fault=="false_result":return False
            if fault=="true_result":return True
        if fault=="time_query":monkeypatch.setattr(job.api,"GetProcessTimes",lambda *_:False)
        if fault=="pid_mismatch":monkeypatch.setattr(job.api,"GetProcessId",lambda *_:0)
        with pytest.raises((NativeJobError,RuntimeError)):
            job.spawn([sys.executable,"-c",script],env=child_env(),stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL,before_resume=persist)
        assert not resumes and not marker.exists() and job.shutdown_confirmed
        assert job.process.poll() is not None and job.snapshot()["active_processes"]==0


@WINDOWS
def test_invalid_callback_fails_before_creation(monkeypatch):
    with WindowsJob(128*MIB) as job:
        created=[]
        monkeypatch.setattr(job.api,"CreateProcessW",lambda *_:created.append(True))
        with pytest.raises(ValueError,match="CALLBACK_REQUIRED"):
            job.spawn([sys.executable,"-c","print(1)"],env=child_env(),before_resume=True)
        assert not created and job.process is None


@WINDOWS
@pytest.mark.parametrize("started",[False,True])
def test_failed_port_close_retries_after_job_handle_was_closed(monkeypatch,started):
    job=WindowsJob(128*MIB)
    if started:
        job.spawn([sys.executable,"-c","import time;time.sleep(30)"],env=child_env(),
                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    original,port=job.api.CloseHandle,job.port
    try:
        with monkeypatch.context() as patch:
            def fail_port(handle):
                if handle==port:C.set_last_error(5);return False
                return original(handle)
            patch.setattr(job.api,"CloseHandle",fail_port)
            with pytest.raises(NativeJobError,match="CLOSE_PORT"):job.close()
            assert job.handle is None and job.port==port and job.shutdown_confirmed is started
        assert job.close() is started and job.port is None and job.handle is None
        assert job.close() is started
    finally:job.close()


@WINDOWS
def test_constructor_attempts_independent_port_cleanup_when_job_close_fails(monkeypatch):
    from types import SimpleNamespace
    closed=[]
    api=SimpleNamespace(CreateJobObjectW=lambda *_:123,CreateIoCompletionPort=lambda *_:456,
        SetInformationJobObject=lambda _job,kind,*_:kind!=7,
        CloseHandle=lambda handle:closed.append(handle) or handle!=123)
    monkeypatch.setattr("app.services.windows_job._kernel",lambda:api)
    with pytest.raises(NativeJobError,match="ASSOCIATE_COMPLETION_PORT") as raised:WindowsJob(128*MIB)
    assert closed==[123,456]
    assert any("constructor cleanup failed" in note for note in raised.value.__notes__)


@WINDOWS
def test_interrupt_during_binding_keeps_original_and_never_executes(tmp_path):
    marker=tmp_path/"must-not-execute.txt"
    def interrupt(_identity):raise KeyboardInterrupt("SYNTHETIC_BINDING_INTERRUPT")
    with WindowsJob(128*MIB) as job:
        with pytest.raises(KeyboardInterrupt,match="SYNTHETIC_BINDING_INTERRUPT"):
            job.spawn([sys.executable,"-c","from pathlib import Path;Path("+repr(str(marker))+").touch()"],
                env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,before_resume=interrupt)
        assert not marker.exists() and job.shutdown_confirmed and job.process.poll() is not None


@WINDOWS
def test_unconfirmed_binding_cleanup_is_explicit_and_handles_remain_owned(tmp_path,monkeypatch):
    marker=tmp_path/"must-not-execute.txt"
    def fail(_identity):raise RuntimeError("SYNTHETIC_BINDING_FAILURE")
    with WindowsJob(128*MIB) as job:
        with monkeypatch.context() as patch:
            patch.setattr(job,"terminate",lambda *args,**kwargs:False)
            with pytest.raises(RuntimeError,match="SYNTHETIC_BINDING_FAILURE") as raised:
                job.spawn([sys.executable,"-c","from pathlib import Path;Path("+repr(str(marker))+").touch()"],
                    env=child_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,before_resume=fail)
            assert any("unconfirmed" in note for note in raised.value.__notes__)
            assert not job.shutdown_confirmed and job.handle and job.process.poll() is None and not marker.exists()
        assert job.terminate(timeout=5) and job.shutdown_confirmed and not marker.exists()
