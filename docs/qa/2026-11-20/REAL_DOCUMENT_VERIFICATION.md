# Real-document verification and fixes, 20 November 2026

The owner asked for MedTwin to be run on their own medical documents (four PDF packets and several photographs) to check that everything works, fix what does not, and improve the interface. This record covers what was run, what was wrong, what changed and what is still open.

**Privacy.** Only redacted copies were processed, in an isolated QA stack with a throwaway database. Redacted copies, the per-value comparison and every API response stay in `D:\MedTwin_Private` and are not synced or committed. This record has counts and field names only: no values, text, names or images. The thyroid ultrasound print was withdrawn because automatic redaction left identifiers in its frame headers. Packets are named by content.

**Reference.** Claude Code transcribed the printed values from the redacted pages before the run. This is the same agent's reading, not an independent human annotation, so the numbers below are a software check on real documents, not a validated accuracy estimate.

## Results

| Document | Pipeline result | Printed values found (wrong) | Statements checked |
| --- | --- | --- | --- |
| Brain CT report, 5 pages | Succeeded | none printed | 4/4 |
| Chest CT, thyroid and abdominal ultrasound, lipid and renal labs, 5 pages | Succeeded | 12/12 (0) | 8/8 |
| Colonoscopy, histopathology and labs, 17 pages | Succeeded | 34/35 (0) | 4/5, plus 1 flagged for review (see below) |
| Neurology and cardiology notes, labs, ECG and echo, 15 pages | Succeeded | 24/36 (0) | 7/7 |
| ENT endoscopy report, phone photo | Succeeded through the new photo-as-report path | none printed | not scored |
| Chest X-ray film, phone photo | Report reading failed correctly (no text after redaction). Image routing for a chest X-ray abstained; no prediction | — | — |

- **Values:** 70 of 83 found, none wrong, versus 65 found at the start of the day. Two of the 13 misses were blacked out by the redaction, so 70 of the 81 values present in the processed copies were found (see below). There are no conflicting values for any analyte apart from two blood-pressure pairs from different visits.
- **Statements:** 23 of 24 correct. The remaining one ("no evidence of dysplasia", where OCR garbled the "no") is now reported as uncertain and sent for review. Before the fix it was asserted as present with certainty.
- **Secondary NLP:** scispaCy and medSpaCy ran on every document. RadGraph-XL ran on the three imaging-report packets and was not applicable to the others. On the brain CT report, medSpaCy ConText agreed with the rules on all 16 comparable statements for each context attribute.
- **Photographs as images:** the ENT photo declared as endoscopy gave an ambiguous model selection, and the chest film declared as a chest X-ray abstained. Neither produced a prediction.

## Defects found and fixed

| # | Defect | Fix | Evidence |
| --- | --- | --- | --- |
| 1 | **Unsafe polarity:** garbled OCR before "evidence of dysplasia" hid the negation. The rules and scispaCy both asserted dysplasia as present with certainty. | New shared `ocr_context_review` in `nlp_processor.py`. It is used by the rules, scispaCy/MedCAT and RadGraph. An affirmed, certain reading with unreadable OCR (15 or more letters, not a word and not splittable into words) in the 80 characters before it becomes `UNCERTAIN` with cue `OCR_UNREADABLE_CONTEXT`. The existing `OCR_FRAGMENT` check now also covers secondary models. Only certainty changes, never polarity. | `test_garbled_ocr_before_an_affirmed_finding_needs_review`, `test_readable_context_and_long_real_words_keep_their_reading`, `test_secondary_model_statements_get_the_same_ocr_review` |
| 2 | A phone photo of a report (PNG/JPEG/BMP) was always stored as an image, so its text was never read, although Document-only intake accepted it. | `read_as=REPORT` upload option. The original bytes are kept, OCR reads the upright photo, and the page-image view shows it with identifier lines painted out. Upload Center: Document-only reads photos as reports; Combined offers a per-photo choice. New versions of a photographed report keep the reading. Idempotency is per intake. | `tests/test_report_photo_intake.py` (7 tests); the ENT photo above |
| 3 | `TotalCholesterolHDLRatio` (glued label with a flag asterisk) was missed. | The ratio label's slash is optional. | `test_glued_ratio_label_with_a_flag_is_read` |
| 4 | `mgldl` (OCR reading the slash of mg/dl as "l") was missed for 19 analytes. | Every mg/dL unit pattern accepts it, and `mgldl` normalises to mg/dL. | `test_mg_dl_with_its_slash_read_as_l_is_mg_dl` |
| 5 | The RBC unit `milioncells/UL` was missed. | `mill?ion` in the RBC unit and its normaliser. | `test_a_misspelled_million_cells_unit_is_the_rbc_count_unit` |
| 6 | `Tnglycerides` ("Tri" read as "Tn") was missed. | The optional letter in the triglyceride alias. | `test_triglycerides_read_as_tn_with_a_glued_flag_and_unit` |
| 7 | A wrapped MCHC label read out of order, "Concentration (MCHC) Mean Corpuscular Haemoglobin … g/dL", was missed. MCH needs pg, so nothing was assigned. | An MCHC alias for that order. MCH is unchanged. | `test_a_wrapped_mchc_label_read_out_of_order_is_mchc_not_mch` |

The synthetic stress benchmark is unchanged after every fix: TXT and born-digital PDF 53/53, scanned PDF 51/53, and 8/8 statements on each path (`artifacts/document-extraction-stress-2026-11-20-r2`).

## Not fixed, with reasons

Follow-up experiments on the private copies printed only counts, pixel statistics and digit-masked text. They tested a 450-DPI re-read, recognition score thresholds of 0.3 and 0.15, contrast enhancement and rotation.

| Missed field | Cause | Why left |
| --- | --- | --- |
| Platelet count (neurology packet), haematocrit (colonoscopy packet) | **Redaction artifact.** The 15 November redaction blacked out these value cells: 146 fully black pixel columns in the platelet row and a black band over the haematocrit row. A redaction rule probably mistook an Indian-format count, or the row's "Male/Female" reference text, for an identifier | Not an extraction error: the values are absent from the copies MedTwin read. The redaction tool over-redacts such rows; a future redaction should be checked for this |
| 6 echo dimensions (aortic root, LA, LVIDd, LVIDs, IVSd, LVPWd) and fractional shortening; 4 ECG intervals (optional) | Printed on a dark photographed printout page. OCR finds 0–5 fragments in every rotation, at 450 DPI and after autocontrast or equalisation | Beyond the current OCR engine; it needs a stronger printout or table OCR model, a separate change |
| ESR | The value cell is not detected. There is no redaction there, and a lower recognition threshold adds no box | OCR detection |
| Absolute neutrophil and lymphocyte counts | No unit printed or read next to the value | MedTwin never invents a unit |
| Basophils % | OCR read "%" as "y" | Mapping a letter to "%" is not safe in general |

Excluding the two redacted cells, MedTwin found **70 of the 81 values present in the processed copies (86%), none wrong**.

### Restored copies (owner-approved, evening of 20 November)

The over-redacted cells were restored from the originals by a private tool. A cell was restored only if:

- its text was a lab value, reference range, lab label or unit;
- its row began with a known lab test name;
- the row held no identifier cue.

Four cells were restored: the haematocrit label, value and unit, and the platelet value. Every other box stayed black: 12, 114 and 81 boxes in the three packets. The owner and Claude Code both checked the restored strips.

The first rebuild re-rendered every page at 200 DPI as JPEG. That lost two values that had been read before, and it changed the OCR of the garbled dysplasia line so that the finding was asserted again. That build was discarded. The final build copies unchanged pages byte for byte and patches only the two affected pages, losslessly at native resolution. Results:

| Packet | Values found (wrong) | Statements |
| --- | --- | --- |
| Chest/thyroid/labs | 12/12 (0) | 8/8 |
| Colonoscopy/labs | 35/35 (0) | 4/5, with dysplasia flagged for review, not asserted |
| Neurology/cardiology | 25/36 (0) | 7/7 |

**Overall: 72 of 83 values, none wrong; 23 of 24 statements correct and 1 safely flagged.** The 11 remaining misses are the dark printout page, the ESR value cell, the two unit-less counts and the basophil "%".

## Interface fixes from the screenshot review

The route and phone walkthrough (`tools/browser-qa/walkthrough.mjs`, synthetic-only stack) passed with 17/17 routes rendered at desktop and phone width, 0 console errors, 0 page errors and 0 failed requests. Reviewing the screenshots found the following:

| Defect | Fix |
| --- | --- |
| Acronyms lower-cased throughout ("Ecg evidence", "Head ct …") by `humanize` | `humanize` keeps a fixed acronym list and spellings (X-ray, NIfTI, HbA1c); `src/lib/format.test.ts` |
| Multimodal page: "The uploads are available…" shown when the case has no uploads | Separate empty-case message with a link to add evidence |
| Several file pickers rendered as the browser default at body size (paired, temporal and document benchmarks, longitudinal intake, versions, research lab) | One `input[type=file]` base style in `src/index.css` using the theme tokens |
| Upload Center: the intake hint touched the drop zone | Spacing |
| Biomarker page: "?" where a "·" separator was intended (encoding damage) | Character restored; a scan of `src` found no other case |

## Other fixes today

- **Managed-storage reads:** stored-object reads are confined to `UPLOAD_DIR`. Twelve test files kept fixture uploads outside it and were moved into a per-test managed folder (`managed_upload_dir` in `conftest.py`) without weakening any assertion. The executor counterfactual now swaps in another managed object, so it still shows what the source guard stops.
- **Training queues:** the queues stopped at 20:13:46 on 19 November because of a Windows sign-out. This was not a crash. They were relaunched at 16:14 on 20 November at the owner's request (below-normal priority, CPU only, one job at a time). Liver resumed from epoch 25/50.
- **Development app:** it had also stopped at the sign-out. It was restarted on the new code with all 833 database rows unchanged (`artifacts/implementation-2026-11-20/restart-after-signout`).
- **Editor:** Antigravity IDE showed "Default interpreter path … could not be resolved". Its Python extensions are the universal builds, which lack the native environment locator `pet.exe`. The Microsoft-signed `python-env-tools` folder from the local VS Code Windows build was copied into both extensions. That `pet` resolves `.venv` (Python 3.12.10). The fix needs a window reload, and an extension update to another universal build would undo it.
