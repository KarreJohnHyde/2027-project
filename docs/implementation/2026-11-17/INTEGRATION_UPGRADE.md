# Integration, model availability and workspace upgrade

Date: 2026-11-17. This milestone follows the [development-phase implementation](DEVELOPMENT_PHASES.md) and the owner's subsequent instruction to eliminate skipped integrations, improve the full stack/UI, and verify the official GitHub target. Read the [ownership and critical-review record](OWNERSHIP_AND_REVIEW.md). The machine receipt is [INTEGRATION_EXECUTION.json](INTEGRATION_EXECUTION.json).

## Implemented

- Real scispaCy, medSpaCy/MedCAT demonstration and RadGraph integrations were executed instead of left behind opt-in skips. A new disposable Docker PostgreSQL instance exercised migrations and two independent API processes; no personal/application database was used.
- EchoNet was restored as an exploratory research entry after actual checkpoint, evaluation and applicability-reference verification. All 16 development videos reproduced the original current-serving results: MAE 6.4510 EF points, RMSE 7.8426, R2 -0.0697. Weights, thresholds and original predictions were preserved. Its negative R2 and one-epoch/small-sample limitations remain explicit; this is reproducibility, not improved or independent clinical accuracy.
- A required-integration runner enables the real integrations, runs **every backend and script test**, records source/log/JUnit hashes and rejects every skip, error, failure, empty result or source change. No test was deleted, disabled or converted to a successful placeholder.
- The model catalogue now reloads based on actual bounded file bytes. Revocations, new registrations and even same-size/same-timestamp updates are visible without restarting the API. Corrupt or oversized registry updates fail closed.
- The API client shares only concurrent registry requests and clears them on authentication changes or completion. Manual refresh always remains a fresh read. Asynchronous views hide prior-source data as soon as their input changes, while retaining same-input refresh behavior and cancellation.
- Workspace search supports Ctrl/Cmd+K, useful page-name ranking, keyboard selection, accessible no-result recovery and mobile navigation. Dialogs trap focus, restore trigger focus, respect nested Escape ownership and lock background scrolling.
- Model discovery supports organ/task/input/name search, research-availability filters, consistent matrix/card filtering, result counts, clear recovery and a shorter page introduction. Model discovery precedes optional experiment history; closed experiment panels do not load or poll their data. A single filtered card uses the available width. Declared architectures are not mislabeled missing when a display alias is absent. The mobile header no longer overflows at a 375-pixel viewport.
- GitHub CI now includes the complete script-test tree and retains JUnit/skip details. Dependabot and a review template were added locally. Contribution guidance records data preservation, full-integration reproduction and the separate review pass.
- A real Docker smoke exposed a Compose `extends` profile merge: the ordinary worker profile also started both split workers. YAML map inheritance now keeps profile lists separate. Native Compose checks verify all three service sets, and the final container run verifies exactly backend/frontend/one worker before the proxy smoke. The check is included in CI.

## Executed verification

The required full Python run passed **1,457 tests, zero failures, zero errors and zero skips** in 459.48 seconds. This includes the previously skipped real PostgreSQL, WSL NLP, RadGraph and EchoNet tests. Eleven existing dependency warnings remain. The full run's source stayed unchanged during execution. Subsequent changes affect frontend/display/browser checks and Compose/CI configuration only; every Python/backend source still matches that completed full run.

A fresh **102-test acceptance run** passed with no skips against the final combined source, including registry-reload and real EchoNet API coverage. Type checking and production-check build passed. JavaScript runtime checks passed nine tests, including declared-method display; asset checks passed three. Twenty-four existing React lint warning lines remain.

The final isolated container run built the current images, started exactly `backend`, `frontend` and `worker`, completed a queued synthetic upload through the worker and verified recorded WebSocket acknowledgements through Nginx. It used a fresh encrypted data volume, generated keys and loopback dynamic ports, and removed its own containers/volume afterward. The source snapshot and Compose hash were unchanged during that run. No production deployment or full disaster-recovery drill is inferred.

The separate critical review identified and fixed stale source views, stale registry caching, modal focus escape, concurrent registry duplication, search relevance, incorrect declared-method display and overlapping worker profiles. Failed intermediate runs remain saved. The final complete browser result and artifact hashes appear in the machine receipt.

## Model execution and scientific limits

The read-only checkpoint audit successfully constructed 22 real upload-network checkpoints with **zero checkpoint-loader failures**. This verifies loading, not every input contract or model's diagnostic accuracy. Task-specific upload, ECG, tabular, survival, volumetric, document and other workflows are exercised separately by the Python/browser suites. The complete catalogue includes frameworks, processors, proposed adapters and failed scientific candidates; it is not a list of 47 clinically working models.

The following remain explicit rather than being relabeled successful:

| Entry/scope | Actual requirement |
| --- | --- |
| `ct_kidney_tumour_segresnet` | Existing held-out tumour Dice is zero. Preserve its failed-target block. A replacement needs a predeclared class-aware training/validation protocol and held-out evaluation before promotion. |
| General MedCAT concept linking | Supply an authorized full clinical model pack. The working two-concept example pack is only an integration demonstration. |
| Legacy brain/lung/GI adapter placeholders | Bind appropriate weights, input contracts and evaluations; dedicated trained models already have their own separate entries and are not silently aliased to these scopes. |
| External DeepSA adapter | Appropriate external weights/implementation and source rights are absent. The separate trained angiography models do not establish that external adapter. |
| Clinical operation and universal accuracy | Independent datasets, adjudicated labels, clinical/anatomical review and deployment approvals remain separate from software tests. |

A passing refusal test is not a repaired tumour model. A negative R2 is not evidence of a reliable EF predictor. The owner's PDFs/JPEG remain previously inspected development regression assets, not an untouched clinical test cohort. No new model was trained on those records.

## GitHub verification

Official target: [KarreJohnHyde/2027-project](https://github.com/KarreJohnHyde/2027-project). Connector access verified the repository and default branch. Six committed identity files matched the local checkout: package, app entry, dataset catalogue, global styles, backend requirements and README. Only after those comparisons was `origin` added.

Local HEAD is `df8e8054b2fdac2687df85d5fe1acffe8d1993df`; remote main at inspection was `388cdedde33b24da01e9b2a2285a4023b8e69ebe`. They have **no common ancestor**. No merge, reset, commit, push, force-push or remote-branch change occurred. A future approved synchronization must use an isolated checkout and a reviewed patch against remote history. Existing users/data and the local privacy pre-push guard were preserved.

The remote commit's two Vercel status contexts were successful when inspected. That is evidence about that remote revision only. No hosted CI or deployment was run for these uncommitted local changes, and no deployment approval is implied. Dependabot/template/CI changes remain local until an explicitly approved publication.

## Reproduction

```powershell
# Use a NEW output directory and a specifically disposable PostgreSQL URL in this process environment.
.venv\Scripts\python.exe scripts/verify_all_integrations.py --output artifacts/NEW-required-integrations --disposable-postgres-attested
npm run check
npm run test:runtime
npm run test:anatomy-assets
```

Build before running the complete browser suite in `tools/browser-qa`. The existing configuration uses isolated encrypted application state and a real background worker. `MEDTWIN_E2E_CHANNEL=msedge` selects installed Edge locally. Avoid concurrent heavy GPU audits while measuring browser request deadlines.

`scripts/reverify_echo_model.py --output artifacts/NEW-echo-verification --limit 16` repeats serving checks without training, registering or copying restricted source videos. The read-only `scripts/audit_model_operations.py` utility takes `--load-checkpoints` and a fresh `--output` JSON path; it loads supported real checkpoints and records all other catalogue scopes. Its nonzero exit when blocked scopes remain is intentional; it must not be reported as an all-model success.

All **53 browser tests passed without skips**, including page navigation/accessibility, the three new usability tests, real model execution, native head-CT series, source evidence inspection, device bridge and durable worker workflows. The final acceptance and browser records match the final combined source snapshot. The playbook accepts 22 local software work orders; all 23 full orders retain independent/external gates, so its verifier deliberately exits 2 and `programme_complete` remains false. Source existence alone does not complete the remaining census order.

Final test counts, warnings, source invariants, review findings and artifact hashes are recorded in the machine receipt. Intermediate failed usability runs are retained; their assertions and page-name ranking were corrected and rerun rather than hidden. The final tree privacy scan found no unallowlisted findings; the existing Git-history/privacy release blocker was not erased or waived. No existing personal/application database or upload store was a test target.
