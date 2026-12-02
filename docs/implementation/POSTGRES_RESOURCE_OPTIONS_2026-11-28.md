# PostgreSQL acceptance: resource options for the owner · 28 November 2026

**Status:** blocked by the 6 GiB available-memory floor (owner rule, unchanged). Docker was not started today, because the measured outcome is already known (below). Nothing on this page is authorised yet. Each option needs the owner's decision.

**What is waiting:** 253 PostgreSQL tests, the count the 28 Nov full backend run skipped for lack of `MEDTWIN_TEST_POSTGRES_URL`. That is 235 earlier tests plus 18 new entry-key concurrency and migration variants.

## Measurements

| When | Docker | Available memory (`Win32_OperatingSystem`, `psutil`) |
|---|---|---|
| 27 Nov, before the second attempt | off | 7.6 GiB |
| 27 Nov, Docker on, legacy containers stopped, more than 2 min | WSL VM only | **2.41 GiB** (so the VM holds about 5.2 GiB even with nothing running) |
| 28 Nov 14:10, on mains | off | 7.83 GiB of 23.4 GiB |
| 28 Nov, predicted with Docker on | WSL VM | about 2.6 GiB, under the floor by about 3.4 GiB |

The largest memory users on 28 Nov (working sets):

| Process | Memory | Notes |
|---|---|---|
| Antigravity IDE | 3.7 GB | Hosts this session; must stay open. |
| Chrome | 1.6 GB | |
| Claude | 1.4 GB | |
| ChatGPT | 1.0 GB | |
| Edge | 0.6 GB | |
| NVIDIA Overlay | 0.3 GB | |

## Options (measured or estimated cost, effect and rollback)

| # | Option | Expected available memory during the run | Change it makes | Rollback |
|---|---|---|---|---|
| 1 | The owner closes Chrome, ChatGPT, Edge and NVIDIA Overlay for about 45 min | About 6.1 GiB, **marginal**: it may fall under the floor as the tests start | None (the owner's own action; I may not force-close apps) | Reopen the apps |
| 2 | Docker Desktop Resource Saver or WSL `autoMemoryReclaim` | Does not lower the running VM's baseline enough during a test run | `autoMemoryReclaim` is a `.wslconfig` setting, so a persistent change | Remove the line |
| 3 | WSL memory cap in `%UserProfile%\.wslconfig`, `[wsl2] memory=2GB` | About 5.8 GiB **alone** (still under). About 9 GiB if combined with option 1 | Persistent configuration that affects every WSL distro, including the WSL NLP environments | Delete the lines, then `wsl --shutdown` |
| 4 | **Portable PostgreSQL 16 binaries for tests only**: no installer, no Windows service, data folder under an ignored `.cache` path, started with `pg_ctl` only for the run and stopped after | **About 7.5 GiB** (PostgreSQL uses about 0.1–0.3 GB), clearly above the floor | New executable dependency: one download (about 300 MB unpacked) with a verified checksum | `pg_ctl stop`, then delete that one folder; no registry or service changes |
| 5 | More RAM, or another approved test machine | Not limited | Hardware or environment | Not applicable |

## Recommendation

**Option 4.** It is the only one that clears the floor with margin and changes nothing persistent outside one deletable folder. The tests already take any PostgreSQL URL through `MEDTWIN_TEST_POSTGRES_URL`. The production stack keeps `postgres:16-alpine`, so the same major version (16) would be used.

**What approval needs to state:**

- the exact download source and SHA-256;
- the folder;
- that it is started only by the acceptance script and stopped in its `finally`;
- that it holds synthetic test databases only.

**Option 1** remains available without any installation. It is marginal, so the admission check may still refuse it.

Under every option the existing safeguards stay:

- mains power;
- the 6 GiB check after the database starts;
- synthetic data only;
- never the real research database;
- the legacy `medtwin-completion-20261113` containers stopped only as approved (option A) and always restored.

**Update, 28 Nov evening:** the owner chose option 4. See `POSTGRES_ACCEPTANCE_2026-11-28.md` for the result: 2,867 passed and 0 failed against PostgreSQL 16.16, with all 253 previously skipped tests passing.
