# Reproduction

Use the existing Python 3.12 environment and Node 22.12+ dependencies. From the repository root on Windows:

```powershell
npm run check
npm run test:anatomy-assets
.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests -q -rs
.\.venv\Scripts\python.exe -m ml_training.volumetric smoke --work-dir artifacts/synthetic-smoke-NEW
```

The smoke directory must be new. Its generated NIfTI files, checkpoint and metrics are software fixtures, never real-dataset performance. On Linux use the configured Python 3.12 interpreter in place of the Windows executable.

Prepare an inspected local dataset, without acquiring or training it:

```powershell
.\.venv\Scripts\python.exe -m ml_training.totalseg prepare --root <extracted-v2.0.1> --identities <identity.csv> --identity-evidence <identity.json> --organ liver --archive <original-publisher.zip> --output artifacts/NEW-manifest.json --tables-dir artifacts/NEW-tables
```

Identity evidence must bind the CSV SHA-256 to publisher record `10047292`, version `2.0.1`, an authoritative mapping reference and verified patient grouping. CSV columns: `case_id,patient_id,split`; splits are `train,val,test`. Publisher CT and binary organ mask files are read in place. Omit `--archive` for inspection only; training stays blocked. The original archive must match the pinned publisher checksum, and selected extracted files must match its entries. Dataset registry authorization is independently required.

Only after rights, hosted-CI, resource and experiment gates pass:

```powershell
.\.venv\Scripts\python.exe -m ml_training.volumetric train --manifest artifacts/NEW-manifest.json --output-dir artifacts/NEW-run --preprocessing ct-window-resample-v1 --patch-size 64 64 64 --epochs 20 --seed 20261116 --save-predictions
```

New runs refuse nonempty output directories. Explicit resume preserves old checkpoint bytes and execution records in hash-named history files and carries the run identity forward. It never registers or clinically activates a model.

Export actual recorded run/metric rows with an exact manifest binding:

```powershell
.\.venv\Scripts\python.exe -m ml_training.manifest_tables --manifest artifacts/NEW-manifest.json --execution artifacts/NEW-run/execution.json --output artifacts/NEW-run-tables --public
```

The output directory must be new. Public-minimized output still requires privacy/rights review before publication. A preparation-only export has no execution record and leaves processing state unknown; it does not invent a completed run.

After the frontend build finishes, run browser regression in a new disposable state directory:

```powershell
$env:MEDTWIN_E2E_PYTHON = 'D:\project\.venv\Scripts\python.exe'
$env:MEDTWIN_E2E_CHANNEL = 'msedge'
$env:MEDTWIN_E2E_STATE = Join-Path $env:TEMP ('medtwin-review-' + [guid]::NewGuid())
Set-Location tools/browser-qa
npx playwright test
```

CI installs Chromium and does not set the Edge channel or Windows interpreter path. The harness starts an isolated encrypted database, API, worker and preview; it does not use the persistent user database.

The later engineering-playbook changes have their own [source-bound test recorder and chronological baseline commands](../implementation/playbook/README.md). Prior expansion logs remain historical; use new output paths and rerun affected tests after source changes. The playbook completion verifier returns exit 2 while external acceptance gates remain blocked.
