# Windows symbolic-link tests: owner procedure · 28 November 2026

**What these tests check.** That an upload read through a symbolic link is refused, both inside and outside the managed upload folder (`upload_store.require_managed_object`). The tests:

- `backend/tests/test_managed_upload_reads.py::test_symbolic_link_is_refused_even_when_it_points_inside` (line 52)
- `backend/tests/test_managed_upload_reads.py::test_symbolic_link_escaping_the_root_is_refused` (line 65)

**Why they skip.** Creating a symbolic link on Windows needs `SeCreateSymbolicLinkPrivilege`. Checked 28 Nov: the working account does not hold it (`whoami /priv`), the session is not elevated, and Developer Mode is off. Linux or WSL symlinks would test different filesystem semantics, so they are not a substitute.

**Minimum owner action.** Run only these two tests, once, from an elevated PowerShell. Administrators already hold the privilege, so no account, policy or Developer Mode change is needed.

1. Start menu → "Windows PowerShell" → **Run as administrator**.
2. Run:
   ```powershell
   Set-Location D:\project\backend
   ..\.venv\Scripts\python.exe -m pytest "tests/test_managed_upload_reads.py::test_symbolic_link_is_refused_even_when_it_points_inside" "tests/test_managed_upload_reads.py::test_symbolic_link_escaping_the_root_is_refused" -v -p no:cacheprovider
   ```
3. Close the elevated window. Report the two result lines (PASSED, FAILED or SKIPPED) to Claude Code.

**Scope and safety:**

- Only these two tests run. No server, worker or medical application starts.
- The tests write synthetic bytes (`SYNTHETIC ONLY`, `NOT AN UPLOAD`) into pytest's temporary folders, and pytest removes those folders.
- The suite's `conftest.py` points the application at a temporary SQLite database. It refuses to run against `backend/medtwin.db`.
- Nothing is installed, and no permission persists after the window closes.

**If you prefer not to elevate:** the two tests remain recorded as skipped, not passed.
