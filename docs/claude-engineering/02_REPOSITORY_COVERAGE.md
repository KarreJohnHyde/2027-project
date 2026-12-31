# Entire repository and file-type coverage

A full tree inventory was observed (1,996 tracked blobs). Every group must be mapped to a work package; none may be ignored simply because it is docs, generated or non-code. Re-run locally: remote public snapshot excludes private artifacts, untracked files, Git LFS bodies and working-tree edits.

| Path group | Tracked blobs | Owner / scope |
|---|---:|---|
| root | 38 | instructions, config, lockfiles, legal, build, Blender scripts |
| `.figma/` | 9 | design previews and mappings; check consistency |
| `.github/` | 3 | workflows and release gates |
| `MedTwin_2_Validation_Kit/` | 2 | validation contract |
| `assets/` | 1 | asset metadata; local binaries may be absent |
| `backend/` | 467 | API, schemas, services, worker, tests |
| `benchmarks/` | 11 | protocols, reproducible evaluation |
| `dataset_registry/` | 12 | availability, tasks, provenance |
| `docs/` | 800 | architecture, research, validation, handoffs, historical evidence |
| `evidence/` | 2 | observed run evidence |
| `ml_training/` | 75 | trainers, splits, resume, guard, lifecycle |
| `model_registry/` | 6 | identities, validation, artifacts |
| `public/` | 10 | manifests, static assets and rights |
| `rights_registry/` | 2 | legal / privacy purpose gates |
| `scripts/` | 330 | audit, preparation, QA, release and tests |
| `src/` | 163 | app and UI/UX, client, anatomy |
| `supabase/` | 3 | config/migrations; do not link or alter remote without approval |
| `tools/` | 62 | browser QA, Compose QA, asset pipeline, tooling |

## Build mandatory per-file inventory locally (read-only)
Run at repository root. `git ls-files -z` is the authoritative tracked path list; use NUL-safe handling. Include untracked and ignored *inventory metadata* from `git status --porcelain=v1 -z --untracked-files=all` and approved artifact roots separately; never ingest secrets or patient bytes into an audit report. Record current `git rev-parse HEAD`, `git rev-parse HEAD^{tree}`, branch, `git status --short`, `git worktree list`, `git diff --stat`, `git diff --name-status`, `git ls-files -d` and authorized baseline-to-HEAD `git diff --name-status -M -C <baseline> HEAD`. Never run destructive cleanup.

Generate a local-only `file-audit.jsonl` (one row per path), `module-coverage.md`, `file-audit-summary.md`, `removed-paths.md` and `dependency-edges.jsonl`. Use `git ls-files --stage -z` for index blob IDs; handle submodules, symlinks and LFS pointers without following outside approved roots. Record file path, group, extension, git object ID, size, lifecycle status, inspection method, owner, links, imports/consumers, tests, risks, work package ID, evidence and exact revision. Mark binary `METADATA_ONLY` until a type-appropriate safe check succeeds. Do not hash mutable training files while writers are active; verify completed canonical artifacts against approved manifest.

Suggested inventory bootstrap (Python 3, from repo root; writes under ignored local `.cache/medtwin-audit/`, verify ignore before generating, otherwise use outside repo):
```python
import json, subprocess, pathlib, os
from collections import Counter
paths = subprocess.check_output(['git','ls-files','-z']).split(b'\0')
head = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
out = pathlib.Path('.cache/medtwin-audit'); out.mkdir(parents=True, exist_ok=True)
counts = Counter()
with (out/'file-audit.jsonl').open('w', encoding='utf-8') as f:
    for raw in paths:
        if not raw: continue
        path = os.fsdecode(raw); p = pathlib.Path(path)
        group = path.split('/')[0] if '/' in path else '(root)'
        counts[group] += 1
        f.write(json.dumps({'path':path,'group':group,'extension':p.suffix.lower(),
            'head':head,'present':p.exists() or p.is_symlink(),
            'audit_status':'NOT_INSPECTED','evidence':None},ensure_ascii=True)+'\n')
print(dict(counts))
```
This is a bootstrap, not a full audit or validator. Extend safely to classify each row. No row becomes verified without actual inspection and applicable evidence.

## File-type verification contract
| Class | Required checks |
|---|---|
| Python `.py`, `.pyi` | imports, AST/static checks, typing, exceptions, units, tests, no dead code deletion without consumers/history |
| TS/TSX/JS/MJS/CJS | route/import graph, types, build/lint, event cleanup, browser and client contracts |
| SQL/migrations | schema diff, transactions, isolation, disposable migration/recovery, dialect-specific indexes |
| JSON/JSONL/YAML/TOML/INI | parse, schema, duplicate keys, relative references, version, no secrets, config compatibility |
| CSV/TSV/table | schema, units, missingness, label validity, duplicates, group split; keep sensitive files local |
| Markdown/TXT/docs | claims vs source, links, dated historical evidence, not silent rewriting; maintain citations |
| Docker/CI/config/lockfiles | validate pinned toolchain, lock consistency, safe defaults, permissions, image builds and CI |
| PS1/SH/CMD/BAT | syntax, exit codes, idempotency, quoting, safe path boundaries, dry-run, Windows/WSL behavior |
| PNG/JPEG/BMP/SVG | decode, dimensions, sanitization, metadata/PHI and rights, actual image provenance |
| DICOM/NIfTI/NRRD/MHA/MHD | signature, geometry, orientation, spacing, affine, volume/mask alignment, authorized samples |
| WFDB/EDF/video | header, signal dimensions, leads/timebase, privacy, supported format, bounded decoding |
| PDF/DOCX/HL7/FHIR | bounded parsers, provenance/source spans, de-identification, invalid input refusals |
| GLB/GLTF/BLEND/mesh | manifest/hash, geometry, materials, laterality/units, render, rights, no destructive export |
| PT/PTH/ONNX/weights | trusted provenance, hash, architecture, device and contract; never load untrusted pickle; separate candidates |
| ZIP/archives/LFS/binaries | safe inspect, no path traversal or unbounded extraction, license and hash, missing blob flagged |
| Other extension | discover owner/parser, classify risk, document explicit check or reason not applicable |

All paths need disposition: `INSPECTED`, `VERIFIED`, `METADATA_ONLY`, `GENERATED`, `RESTRICTED`, `MISSING`, `UNAVAILABLE`, `NOT_INSPECTED`, with reason; operational states tracked independently. Grouped files require exact members. Track intentionally deleted, renamed, retired, untracked local, published absent and unknown separately. Do not touch previous active code or archived evidence without review. Complete only when every path has a traceable disposition and critical source review is actually done.
