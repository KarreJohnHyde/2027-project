# OCR candidate comparison (protocol `ocr-candidate-v1`): results, 20 November 2026

**Verdict: neither candidate is adopted.** MedTwin keeps RapidOCR (`rapidocr-onnxruntime 1.4.4`).

The owner approved downloading both candidates on 20 November. Each runs in its own environment under `.cache/ocr-candidates/` and uses only local weights. Archive sizes matched the declared sizes exactly. Neither was added to the app's dependencies.

## Synthetic comparison (declared before the runs)

Runner: `scripts/ocr_candidate_compare.py`. Fixture and scorer: `scripts/document_extraction_stress.py`. Both runs used the same protocol file (SHA-256 `4774230b0057…`) and the same frozen truth (`2c167ddcda4b…`). Only the OCR page reader differs between the arms.

| Path | RapidOCR (baseline) | EasyOCR 1.7.2 | PaddleOCR 3.3.0, PP-OCRv5 server |
| --- | --- | --- | --- |
| TXT (control, no OCR) | 61 found, 0 wrong | 61, 0 (pass) | 61, 0 (pass) |
| Born-digital PDF (control, no OCR) | 61, 0 | 61, 0 (pass) | 61, 0 (pass) |
| Scanned PDF (OCR) | 60, **1** | 28, 11 (**fail**) | 60, **1** (**fail**) |
| Assertion reversals, every path | 0 | 0 | 0 |
| OCR time, 7 scanned pages (CPU, under training load) | 39 s | not compared | 828 s |

"Found" counts catalogued numeric fields and expected statements (53 + 8 on each path). The acceptance rule needs zero wrong values on every path.

- **EasyOCR** finds fewer than half the scanned fields and gets 11 wrong. It fails clearly.
- **PaddleOCR** gives the same outcome as RapidOCR on all 189 field checks (183 catalogued, 6 uncatalogued). That includes the one wrong value, so it fails the zero-wrong rule as declared. It is about 20 times slower.
- **The shared wrong value:** both engines read the TSH unit "µIU/mL" as "μlU/mL", with a lower-case L for the capital I. MedTwin's unit normaliser already maps that reading to mIU/L. The scorer, which was fixed before the run, checks the unit as printed, so it counts the field as wrong. The scorer was not changed after the result.
- **Shared misses:** oxygen saturation in the clinical note, and urine pH and specific gravity (printed without units).

Reports (write-once): `artifacts/ocr-candidates/easyocr-stress-2026-11-20/report.json` and `artifacts/ocr-candidates/paddle-stress-2026-11-20/report.json`.

### Departures from the protocol's candidate settings (PaddleOCR)

- **Threads:** two CPU threads instead of one. This changes speed, not the reading.
- **Orientation:** the PP-LCNet document-orientation model was downloaded but turned off. Orientation follows the app reader's rule instead: keep the untouched reading when it is mostly horizontal and its character-weighted score is at least 0.85; otherwise try the other quarter turns. The synthetic run read pages upright only (`paddle_adapter:read`). A synthetic smoke test reads 0°, 90°, 180° and 270° correctly.

## Private real-document diagnostic

The synthetic failure rules out adoption under this protocol. One question is still worth answering: does PaddleOCR read the dark photographed printout page (echo and ECG values) that accounts for 10 of the 11 remaining misses on the owner's documents? A counts-only diagnostic ran privately on the redacted copies (finished 22:13). Both readers read every page and fed the same extraction rules, and were scored against the same private transcription. Only counts are recorded here. The text, values and field names stay in `D:\MedTwin_Private`.

| Packet | RapidOCR values (wrong) | PaddleOCR values (wrong) | RapidOCR statements | PaddleOCR statements |
| --- | --- | --- | --- | --- |
| Brain CT report | none printed | none printed | 4/4 | 4/4 |
| Chest/thyroid/labs | 12/12 (0) | 10/12 (0) | 8/8 | 8/8 |
| Colonoscopy/labs | 35/35 (0) | 34/35 (0) | 4/5, 1 flagged uncertain | 4/5, 1 flagged uncertain |
| Neurology/cardiology (dark printout page) | 25/36 (0) | 25/36 (0) | 7/7 | 5/7: 1 missed, **1 wrong polarity asserted as certain** |
| **Total** | **72/83 (0)** | **69/83 (0)** | **23/24 + 1 flagged** | **21/24 + 1 flagged** |

- The RapidOCR arm reproduces the app pipeline's result for these copies exactly (72/83, 23/24), which supports the harness.
- On the neurology/cardiology packet, PaddleOCR found 2 values RapidOCR misses and missed 2 that RapidOCR finds. 9 values are missed by both. The dark printout page remains unread by either engine.
- PaddleOCR produced one unsafe statement error, a finding asserted as certain with the opposite polarity. RapidOCR produced none on these documents.

**Conclusion.** PaddleOCR reads fewer values, recovers almost nothing on the dark page and adds an unsafe polarity error. It is not a fallback either. The remaining misses need another approach: a better photograph or scan of that printout, or a table-structure reader evaluated under a new protocol.
