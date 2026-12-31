# Portable PostgreSQL runner

`scripts/portable_postgres_run.py` runs backend tests against the owner-approved portable PostgreSQL 16.16 cluster in
`.cache/portable-pg16` (approved 28 November 2026 for isolated acceptance testing only). It replaces
`docs/implementation/postgres-portable-2026-11-28/run_pg_portable.ps1` for new runs. The earlier script stays unchanged,
because it is part of that dated evidence.

## Why a successor

The earlier script created its evidence folder only after the memory admission check. When it stopped earlier, for
example with `ADMISSION_REFUSED`, its `finally` block could not write the receipt, and PowerShell showed only "Could not
find a part of the path". Candidate reruns also needed an edited copy of the script to run tests from another checkout.

## What stays the same

- Loopback only (`127.0.0.1`), port 55432, the `medtwin_test` role, synthetic data only, never a Windows service.
- Before any test runs, the server must identify itself as PostgreSQL 16.16 on loopback, using the portable data
  directory. The exact test URL must then reach a database carrying this run's marker.
- Admission requires at least 6 GiB available after the server starts. The runner refuses a lower
  `--minimum-available-gib`, so the floor cannot be lowered from the command line.
- The server is stopped at the end of every run that tried to start it.

## What is new

- The evidence folder is created first. Every run writes `pg-portable-receipt-<id>.json` with its status (`COMPLETED`,
  `REFUSED`, `FAILED` or `INTERRUPTED`) and the phase it reached. An error is recorded with its code and message;
  an unexpected error also keeps its type and traceback.
- The receipt records the exit codes of `pg_ctl start`, `pg_ctl stop` and the test process. The test output stays in
  `backend-pg.log` and `backend-pg.err`; the `pg_ctl` and server logs stay in the same folder.
- On Ctrl+C the runner stops the test process and its children, then stops the server. A hard kill of the runner skips
  this clean-up; stop the cluster with `pg_ctl stop -D .cache/portable-pg16/data` in that case.
- Every clean-up step runs even if an earlier one fails. The steps stop the memory sampler, kill the test process,
  stop processes the tests left running, run `pg_ctl stop`, count server processes, read standby events, scrub, and
  prepare and write the receipt. A failed step is listed in `cleanup_errors`. `cleanup_complete` is false when any step
  failed, `pg_ctl stop` did not exit 0, a server process was left running, or a test process survived.
- Ctrl+C during the clean-up is recorded and never cuts it short, however often it is pressed: no step, and nothing
  between steps, is interrupted. It appears once, as a `clean-up` entry in `cleanup_errors`; if the tests had passed,
  the run exits 130. Each step has its own time limit (the longest, `pg_ctl`, two minutes). To stop the runner anyway,
  end its process (Ctrl+Break in its console, or Task Manager); it then writes no receipt, and the cluster must be
  stopped by hand as above.
- The test password is replaced with `***` in the evidence files, in the receipt (before it is serialized) and in the
  runner's own log output. This covers it as is, URL-encoded and JSON-escaped. `scrubbed_files` names any file in which
  it appeared.
- Each file is scrubbed on its own. A file that cannot be read or rewritten, or whose scrub is interrupted, is listed
  in `unscrubbed_files` with an `UNSCRUBBED_FILES` clean-up error, and the other files are still scrubbed. Treat a
  listed file as possibly holding the password. If `scrub_evidence` is in `cleanup_errors` but no file is listed, the
  scrub stopped before it reached the files: treat every evidence file as possibly holding the password.
- The test process starts suspended and joins a Windows job object before it runs. Every process it starts then
  belongs to the job, at any depth, even after its parent exits. Before the scrub, the clean-up stops every process
  still in the job and records how many it found in `test_descendants_stopped`. If the start fails or is interrupted
  before the runner has the process (for example, it cannot be resumed), the runner stops it, and anything in its job,
  before going on, so no test process is left suspended or running unseen.
- The receipt sets `test_process_survived` in three cases: the test process or one of those processes survived its
  kill; they could not be looked for (`TEST_PROCESS_NOT_IN_A_JOB` when the job could not be created); or the search
  failed. Such a process can still write to its output files after the scrub, so in those cases the files are not
  covered by the redaction.
- The receipt is written to a partial file and then renamed, so a failed write leaves no receipt file, never an
  incomplete or stale one. The printed `RECEIPT:` line then records the failure: `write_receipt` in `cleanup_errors`,
  `cleanup_complete` false, and exit 11 when the tests had passed. A failure while the receipt is being prepared is
  recorded as `prepare_receipt`, and the receipt is prepared again. A Ctrl+C that arrives while the receipt is prepared
  or written makes the runner prepare and write it again, so the file and the printed line both record it. A value
  that JSON cannot encode is written as its text.
- One runner at a time: from preflight until the server is stopped, the runner holds an exclusive lock on
  `.cache/portable-pg16/runner.lock`. A second runner is refused with `ANOTHER_RUNNER_ACTIVE` before it touches the
  server. Windows releases the lock when the runner exits, however it exits.
- `--repository-root` runs the tests from another checkout, for example a candidate worktree.
- Memory is sampled every 30 seconds into `pg-portable-memory.csv`, starting when the tests start. The measure is
  `psutil.virtual_memory().available`, as the receipt states. On this machine it reads within about 3% of, and
  slightly below, the `FreePhysicalMemory` value the earlier script used.
- While the tests run, the runner asks Windows to keep the system and display on (`SetThreadExecutionState`). No
  power setting changes, and the request ends when the runner exits. `--allow-standby` turns it off.
- The receipt lists every Modern Standby entry and exit (System log, Kernel-Power events 506 and 507) since the run
  started, and sets `standby_during_run`. A result from a run that the machine slept through is not a clean result.
- Coverage is not collected. Use the earlier script's coverage options only through a new, separate run.

## Why standby matters

Modern Standby suspends every process while wall-clock time keeps running. A test with its own runtime budget can then
fail although nothing is wrong with the code. On 5 December 2026,
`test_supervised_use_authority.py::test_committed_authority_change_is_refused_before_source_use` failed twice, in two
different cases. The child process has a 45-second budget; the failed cases took 98.9 s and 106.4 s, while their
neighbours took about 2 s. Each failure fell exactly inside a standby period in the System log (18:48:37–18:50:23 and
20:10:21–20:12:09, India Standard Time). Free memory was 10.4 GiB at the start of the second failure, so memory
pressure did not cause it. The single case alone passed 3 of 3 times in 2.3–2.8 s. The laptop entered standby
24 times between 18:30 and 20:30 while nobody used it.

## Usage

Create no folder by hand; the runner creates it. Every run needs a new or empty folder: the runner refuses a folder that
already holds files, so earlier evidence is never overwritten (`EVIDENCE_DIRECTORY_NOT_FRESH`, receipt printed only).

```powershell
# Named tests, from this checkout
.venv\Scripts\python.exe scripts\portable_postgres_run.py --evidence-directory .cache\verify\<name> tests/test_postgres_smoke.py

# Named tests, from another checkout (paths are relative to its backend folder)
.venv\Scripts\python.exe scripts\portable_postgres_run.py --evidence-directory .cache\verify\<name> --repository-root <checkout> tests/test_a.py

# The private acceptance suite for an exact candidate
.venv\Scripts\python.exe scripts\portable_postgres_run.py --evidence-directory .cache\verify\<fresh-name> --candidate <40-character commit>
```

Exit codes: the test process's exit code when the tests ran and the clean-up was complete; 10 for a refusal (for
example `NOT_ON_MAINS`, `PORT_IN_USE`, `ANOTHER_RUNNER_ACTIVE`, `ADMISSION_REFUSED`, `PG_START_FAILED`); 11 for an
unexpected runner error, and also when the tests passed but the clean-up was not complete; 130 when interrupted. The
receipt keeps `test_exit` and `exit_code` apart and, not the exit code alone, says which. A Ctrl+C during the clean-up
of a passing run also gives 130. A standby during the run is recorded but does not change the exit code. Standby
usually makes timed tests fail, but it is not proof against a false pass (for example, an expiry test whose lifetime is
wrongly long could pass after a long suspension), so read any run with `standby_during_run` true with that in mind.

## Verification

`scripts/tests/test_portable_postgres_run.py` (41 tests) replaces every host operation with a fake, except one test
that takes the real cluster lock twice in a temporary folder and two Windows-only tests that start a real suspended
process. It covers:

- refusals before start, each recorded in a new evidence folder;
- admission refusal after start, with the server stopped;
- refusal of a floor below 6 GiB, a short candidate id and a narrowed candidate run;
- refusal of a folder that already holds evidence, in both modes, leaving the earlier files unchanged;
- the test exit code and output;
- password scrubbing;
- interruption;
- an unexpected error with its traceback;
- a failed `pg_ctl start`;
- the command for each mode;
- the keep-awake request, held only while the tests run, and `--allow-standby`;
- standby events recorded beside the test result;
- memory sampling;
- a failed process kill that still stops the server, scrubs the evidence and writes the receipt, recording
  `test_process_survived`;
- passing tests followed by a failed or non-zero `pg_ctl stop`, or a server process left running, exiting 11;
- a password containing a quote and a backslash, kept out of the receipt, the log output and a JSON log line;
- the cluster lock: a second runner refused, the lock held until the server stops, and the real lock refusing a
  second holder until the first lets go;
- a second Ctrl+C during clean-up, an evidence file that cannot be scrubbed while the others still are, and a
  receipt file that cannot be written;
- an interrupt while one file is scrubbed or while the receipt is prepared, a Ctrl+C that waits for the step it
  arrives in, processes the tests left running stopped before the scrub, and one that survives its kill;
- repeated Ctrl+C during the clean-up, a Ctrl+C while the receipt is written, a receipt value JSON cannot encode,
  and a test process whose start fails (resume refused, or Ctrl+C while it joins the job), which is stopped rather
  than left behind.

Codex's independent review on 5 December 2026 found the clean-up, exit-code, redaction and locking gaps covered by
the groups from "a failed process kill" to the cluster lock. Claude Code recorded those ten tests as failing before
the change; Codex could not attest that history, because the earlier uncommitted revision was not available to it.
Codex's second review on 6 December 2026 found the gaps in the last group. Those three tests were run against the
committed runner (`7f8795d999`): the interrupted clean-up aborted the test session, and the scrub and receipt tests
failed. Eight deliberate breakages of the earlier version were each caught by at least one test. Codex's third
review (6 December) found the gaps in the next group, and its fourth (also 6 December) those in the last; each of those
tests failed against the runner it replaced, for the reason it names. The fresh-folder rule was added after
a run on 5 December 2026 wrote into an existing evidence folder and replaced four files of an earlier run; that test
failed before the rule existed.

Live runs on 5 December 2026:

- The first live run refused admission (5.38 GiB available after start). It still wrote its receipt, confirmed the
  server identity, stopped the server (exit 0) and left no PostgreSQL process.
- `test_supervised_use_authority.py` from a candidate checkout passed 210 of 210 with the machine kept awake and no
  standby event in the receipt. Two earlier runs that included this file without keep-awake each failed one case
  inside a standby period (see "Why standby matters").
