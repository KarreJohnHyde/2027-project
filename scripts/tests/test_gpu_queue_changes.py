"""Exercise the Windows queue wait with a simulated competing trainer and an inert launcher."""
import os
import subprocess
import uuid
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Native Windows queue runner")
@pytest.mark.parametrize("operation", ["stop", "remove", "replace"])
def test_owner_change_during_trainer_wait(tmp_path, operation):
    queue = tmp_path / "queue.txt"
    queue.write_text("held.cmd\n", encoding="ascii")
    (tmp_path / "held.cmd").write_text("@exit /b 99\n", encoding="ascii")
    (tmp_path / "new.cmd").write_text("@exit /b 99\n", encoding="ascii")
    runner = Path(__file__).resolve().parents[1] / "ops" / "run_gpu_queue.ps1"
    harness = r"""
$ErrorActionPreference = 'Stop'
$global:waited = $false
function Get-CimInstance {
    if (-not $global:waited) { [pscustomobject]@{CommandLine='simulated trainer'; ProcessId=1} }
}
function Start-Sleep {
    $global:waited = $true
    if ($env:QUEUE_CHANGE -eq 'stop') { [IO.File]::WriteAllText("$env:QUEUE_FILE.stop", '') }
    elseif ($env:QUEUE_CHANGE -eq 'replace') { [IO.File]::WriteAllText($env:QUEUE_FILE, 'new.cmd') }
    else { [IO.File]::WriteAllText($env:QUEUE_FILE, '') }
}
function Start-Process {
    if ($ArgumentList -like '*held.cmd*') { throw 'withdrawn launcher started' }
    [pscustomobject]@{ExitCode=0}
}
& $env:QUEUE_RUNNER -Queue $env:QUEUE_FILE -JobPattern 'simulated trainer' -LegacyMutex $env:QUEUE_MUTEX
"""
    env = dict(os.environ, QUEUE_CHANGE=operation, QUEUE_FILE=str(queue),
               QUEUE_RUNNER=str(runner), QUEUE_MUTEX="Local\\MedTwinQueueTest" + uuid.uuid4().hex)
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", harness],
                            env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    log = Path(str(queue) + ".log").read_text()
    assert "waiting: GPU job" in log
    assert "held.cmd start" not in log
    if operation == "replace":
        assert Path(str(queue) + ".done").read_text().strip() == "new.cmd"
    else:
        assert not Path(str(queue) + ".done").exists()
