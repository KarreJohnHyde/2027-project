"""A failed trainer must exit even when teardown would hang (ml_training/process_exit.py)."""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# A non-daemon thread that never finishes stands in for a teardown that never completes: Python waits for such
# threads before the process can exit, as the 2026-11-20 malaria trainer waited after its CUDA error.
HANGING_FAILURE = textwrap.dedent("""
    import sys, threading, time
    sys.path.insert(0, {root!r})
    threading.Thread(target=lambda: time.sleep(600), daemon=False).start()
    def main():
        raise RuntimeError("CUDA error: out of memory (simulated)")
    {call}
""")


def script(tmp_path: Path, call: str) -> Path:
    path = tmp_path / "trainer.py"
    path.write_text(HANGING_FAILURE.format(root=str(ROOT), call=call), encoding="utf-8")
    return path


def test_without_the_wrapper_a_failed_trainer_can_hang(tmp_path):
    process = subprocess.Popen([sys.executable, str(script(tmp_path, "raise SystemExit(main())"))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(timeout=5)
    process.kill()
    process.wait()


def test_with_the_wrapper_a_failed_trainer_prints_its_error_and_exits(tmp_path):
    call = "from ml_training.process_exit import run\nrun(main)"
    completed = subprocess.run([sys.executable, str(script(tmp_path, call))], capture_output=True, text=True, timeout=30)
    assert completed.returncode == 1
    assert "Traceback (most recent call last)" in completed.stderr
    assert "CUDA error: out of memory (simulated)" in completed.stderr
    # The explicit fatal-error provenance ml_training.gpu_guard acts on (Codex round 2, R2-G4), after the traceback.
    marker = [line for line in completed.stderr.splitlines() if line.startswith("MEDTWIN_TRAINER_FATAL_ERROR")]
    assert len(marker) == 1 and "error=RuntimeError" in marker[0]
    assert completed.stderr.index("Traceback") < completed.stderr.index("MEDTWIN_TRAINER_FATAL_ERROR")


def test_the_trainer_marker_matches_the_guard_marker():
    from ml_training import gpu_guard, process_exit

    assert process_exit.FATAL_MARKER.encode() == gpu_guard.FATAL_MARKER


def test_a_handled_error_prints_no_fatal_marker(tmp_path):
    handled = "from ml_training.process_exit import run\ntry:\n    main()\nexcept RuntimeError:\n    pass\nimport os; os._exit(0)"
    completed = subprocess.run([sys.executable, str(script(tmp_path, handled))], capture_output=True, text=True, timeout=30)
    assert "MEDTWIN_TRAINER_FATAL_ERROR" not in completed.stderr


@pytest.mark.parametrize("value, expected", [(0, 0), (None, None), (3, 3)])
def test_normal_completion_keeps_its_exit_code(value, expected):
    from ml_training.process_exit import run

    with pytest.raises(SystemExit) as exit_info:
        run(lambda: value)
    assert exit_info.value.code == expected


def test_deliberate_refusals_keep_the_ordinary_exit():
    from ml_training.process_exit import run

    def refuse():
        raise SystemExit("PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED")

    with pytest.raises(SystemExit) as exit_info:
        run(refuse)
    assert exit_info.value.code == "PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED"

def test_failed_diagnostics_still_publish_the_event_and_hard_exit(tmp_path):
    call = "from ml_training.process_exit import run\nclass Broken:\n    def write(self, value): raise OSError('closed')\n    def flush(self): raise OSError('closed')\nsys.stderr=Broken()\nrun(main)"
    event = tmp_path / "trainer-fatal.json"
    completed = subprocess.run(
        [sys.executable, str(script(tmp_path, call))],
        env={**os.environ, "MEDTWIN_TRAINER_FATAL_FILE": str(event)}, timeout=10,
    )
    assert completed.returncode == 1
    failure = json.loads(event.read_text(encoding="utf-8"))
    assert failure["event"] == "MEDTWIN_TRAINER_FATAL_ERROR" and failure["pid"] > 0 and failure["error"] == "RuntimeError"


def test_multichannel_trainer_reports_an_unhandled_error_to_its_guard(tmp_path):
    pytest.importorskip("monai")
    event = tmp_path / "trainer-fatal.json"
    # A missing synthetic manifest fails before any data loader, model or device is created.
    args = [sys.executable, "-m", "ml_training.volumetric_multichannel", "train",
            "--device", "cpu", "--manifest", str(tmp_path / "absent.json"), "--model-id", "synthetic-check",
            "--channel-names", "MRI", "--output-dir", str(tmp_path / "run")]
    completed = subprocess.run(args, cwd=ROOT, env={**os.environ, "MEDTWIN_TRAINER_FATAL_FILE": str(event)},
                               capture_output=True, timeout=90)
    assert completed.returncode == 1
    failure = json.loads(event.read_text(encoding="utf-8"))
    assert failure["event"] == "MEDTWIN_TRAINER_FATAL_ERROR"
    assert failure["error"] == "FileNotFoundError"
    assert not (tmp_path / "run").exists()
