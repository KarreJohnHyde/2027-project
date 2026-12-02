"""Process exit for long training commands: a trainer that has failed must leave, not linger.

On 2026-11-20 the guarded malaria trainer raised a CUDA out-of-memory error and printed its traceback. Its process then
did not exit for more than two hours, using about one CPU core and no GPU, and blocked the GPU queue. Its DataLoader
worker processes had already exited. Where the main process waited is not established (interpreter or CUDA teardown,
or parent-side queue or thread cleanup are all possible); see artifacts/development/malaria-imagenet-gpu-v1/crash-record.json.

These trainers write their results (checkpoints, reports, predictions, candidates) in ordinary execution and register
no shutdown hooks, so skipping interpreter teardown after an unhandled error loses no result writer. State that was
still only in memory (for example best weights not yet saved) was never saved at shutdown either. ``run`` therefore
signals the guard through its session event file, prints the traceback and the diagnostic marker ``MEDTWIN_TRAINER_FATAL_ERROR`` that ml_training.gpu_guard recognises as
fatal-error provenance, flushes the standard streams and ends the process at once with ``os._exit(1)``. ``SystemExit``
(argument errors and deliberate refusals) and normal completion keep the ordinary exit path. A hard exit does not clean
up the process tree; the guard's ownership cleanup still applies.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Callable, NoReturn

FATAL_MARKER = "MEDTWIN_TRAINER_FATAL_ERROR"
FATAL_EVENT_ENV = "MEDTWIN_TRAINER_FATAL_FILE"


def write_fatal_event(exc: BaseException, event_path: str | None) -> None:
    if event_path:
        target = Path(event_path)
        staging = target.with_suffix(f".{os.getpid()}.tmp")
        with staging.open("x", encoding="utf-8") as handle:
            json.dump({"event": FATAL_MARKER, "pid": os.getpid(), "error": type(exc).__name__}, handle)
        staging.replace(target)


def run(main: Callable[[], int | None]) -> NoReturn:
    # The root trainer consumes the endpoint before it starts any workers.
    event_path = os.environ.pop(FATAL_EVENT_ENV, None)
    try:
        code = main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - every unhandled failure, including KeyboardInterrupt, ends the process
        try:
            try:
                write_fatal_event(exc, event_path)
            except BaseException:  # the structured event is advisory; the process must still exit
                pass
            try:
                traceback.print_exc()
            except BaseException:
                pass
            try:
                print(f"{FATAL_MARKER} pid={os.getpid()} error={type(exc).__name__}", file=sys.stderr)
            except BaseException:
                pass
            for stream in (sys.stdout, sys.stderr):
                try:
                    stream.flush()
                except BaseException:
                    pass
        finally:
            os._exit(1)
    raise SystemExit(code)
