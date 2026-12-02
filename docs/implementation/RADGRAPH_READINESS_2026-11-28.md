# RadGraph-XL: acquisition and readiness package · 28 November 2026

**Summary:** nothing needs to be downloaded or installed. RadGraph-XL was acquired and installed on 9 November 2026; the adapter's docstring records the owner's approval. The one remaining skipped backend test (`test_radgraph_adapter.py:76`) is skipped only because `MEDTWIN_TEST_RADGRAPH=1` is not set. **Owner decision requested:** approve running that one opt-in test locally.

## What is already present (verified 28 Nov)

| Item | Evidence |
|---|---|
| Implementation | `radgraph 0.1.18`. The upstream package is Stanford-AIMI/radgraph, an AllenNLP-based DyGIE++ model. The local build is `0.1.18+medtwin.tf5.2`, vendored in `_derived/vendor/radgraph-tf5-v2` and patched for transformers 5. Installed in `.venv` and `.venv-security` on 9 Nov (`artifacts/audits/radgraph-tf5-install-2026-11-09.log`). Parity with the earlier build: "Synthetic graphs identical: True", 6 passed (`radgraph-tf5-parity-2026-11-09.*`). |
| Model weights | `radgraph-xl.tar.gz` from Hugging Face `StanfordAIMI/RRG_scorers`, revision `6646433b3ad83a10f6e141db76d0ece44312b236`. Cached in `artifacts/third_party/radgraph/` (842 MB, 8 files, including the extracted model). |
| Integrity | Local archive: 416,179,571 bytes, SHA-256 `fadb5a3454e8996714b609e3105a07e447fa61aa88fffe966b650959475117b6`. This is **identical** to the Hugging Face LFS SHA-256 shown for that revision (checked 28 Nov). No signature is published. |
| Licences | Model repository metadata: "License: mit" (the model card README is empty). GitHub `Stanford-AIMI/radgraph` is labelled MIT. Reported from the pages; the LICENSE body was not read. |
| Training-data rights | The RadGraph annotations are on PhysioNet credentialed datasets (MIMIC-CXR; RadGraph and RadGraph-XL on physionet.org). The weights are distributed by the authors under MIT, but rights for any use beyond research are not established. The adapter already enforces this: `RADGRAPH_NOT_APPROVED_FOR_PRODUCTION`, the registered model-usage gate, `public_commercial_eligibility: NOT_ESTABLISHED`. |
| Loading safety | The archive is extracted with `tarfile.extractall(..., filter="data")`. Weights are loaded with `torch.load(..., weights_only=True)`, so no arbitrary pickle is executed. |
| Privacy | Runs locally on CPU. With `HF_HUB_OFFLINE=1` the Hugging Face client uses the cache only, and no text leaves the machine. The test's input is the **synthetic** demo CT report in `backend/app/data/demo`. |
| Resources (estimate, to be measured) | About 1.5–2.5 GB RAM on CPU (a BERT-base-size encoder plus span heads); no GPU needed; no extra disk |
| Platform | Windows, in the project `.venv` (Python 3.12.10). No WSL needed. |

## Proposed test run (after approval)

**Admission:** mains power, at least 6 GiB available, and no other intensive workload.

```powershell
Set-Location D:\project\backend
$env:MEDTWIN_TEST_RADGRAPH = "1"; $env:HF_HUB_OFFLINE = "1"; $env:TRANSFORMERS_OFFLINE = "1"; $env:CUDA_VISIBLE_DEVICES = "-1"
..\.venv\Scripts\python.exe -m pytest "tests/test_radgraph_adapter.py::test_real_radgraph_on_the_demo_ct_report" -v -p no:cacheprovider
Remove-Item Env:MEDTWIN_TEST_RADGRAPH, Env:HF_HUB_OFFLINE, Env:TRANSFORMERS_OFFLINE, Env:CUDA_VISIBLE_DEVICES
```

**Expected:**

- a `COMPLETED` secondary RadGraph run;
- "hydronephrosis" negated;
- an affirmed calculus;
- every entity offset matching the report text.

**Rollback:** nothing to undo. No install, download or configuration change is involved. The adapter stays off by default (`MEDTWIN_RADGRAPH`) and research-only.

## Not covered

- A RadGraph run on real reports.
- Any evaluation of RadGraph accuracy. There is no annotated MedTwin corpus, and none is implied.
- Any production or commercial use.
