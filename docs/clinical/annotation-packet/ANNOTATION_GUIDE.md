# Annotation guide (medtwin.review-document-annotation.v1)

Record what the page prints, exactly. When in doubt, mark the value unreadable and explain why. Do not correct, convert, calculate or complete anything.

## Page

| Element | Rule |
| --- | --- |
| `readability` | `READABLE` when a human can transcribe the page. Use `UNREADABLE` with an `unreadable_reason` for blurred, cropped or illegible pages. An unreadable page has no text, fields or entities. |
| `gold_text` | Transcribe the full page in reading order, one printed line per line. Keep the printed spelling, case, punctuation and symbols (`µ`, `°`, `≤`). Do not add text that is not printed. Write identifiers already removed by the de-identification copy exactly as the copy shows them. |
| Software screenshots, dashboards and model outputs | Do not annotate them as fields. They are secondary artifacts and cannot be primary reference values. Note them in the page's `unreadable_reason` only if the whole page is a screenshot. |

## Fields: every printed numeric result (exhaustive)

Annotate every numeric laboratory or measurement result on the page, not only those you expect MedTwin to read. Exhaustiveness is attested in the inventory (`target_annotations_complete`).

| Attribute | Rule |
| --- | --- |
| `analyte` | The test as printed, normalized to its common name (for example `creatinine`, `hemoglobin`, `cholesterol/HDL ratio`). Each printed occurrence is its own field, including the same test printed twice. Use the list in the appendix; for anything not on it, write the printed name. |
| `value_state` | `READABLE`, `UNREADABLE` (with `unreadable_reason`) or `NOT_REPORTED` (a row printed without a result, such as "pending"). |
| `value` | The printed number as a decimal string with its printed precision (`1.10` stays `1.10`). Remove thousands separators (`7,800` becomes `7800`) and note this in the field. Never put a comparator in the value. |
| `comparator` | `<`, `<=`, `>`, `>=` when printed with the result (`< 0.5`). Otherwise null. |
| `unit` | Exactly as printed (`mg/dL`, `lakhs/cumm`, `µIU/mL`). Null when none is printed (ratios, INR). Do not convert, and do not copy the unit of a neighbouring row. |
| `reference_interval` | `{low, high, text}` from the printed interval for this row; `text` keeps the original (`< 200`, `4,000 - 11,000`). For one-sided intervals, leave the other bound null. Use null when the row prints none, and never fill it from general knowledge. |
| `specimen` | When printed for the row or its section (`Serum`, `Whole blood`, `Urine`). Otherwise null. |
| `collection_date`, `report_date` | ISO dates when printed unambiguously. Use null for an ambiguous format (`07/03/2026`) and record the reason. |
| `assertion` / `negation` / `temporality` | For numeric results, normally `CERTAIN` / `AFFIRMED` / `CURRENT`. Use `HISTORICAL` for previous values printed as such. |
| `source_bbox` | Pixel box `[left, top, right, bottom]` on the rendered page image, covering the test name and printed result. Use the same convention for every field; the tools tolerate value-only versus whole-row boxes. |

Printed flags (`H`, `L`, `*`) belong to the row. Record them in the field's free-text note; the reference format has no flag attribute yet (see the evaluator audit).

## Entities: clinical statements

Annotate findings and diagnoses stated in the text, on the page's transcription, with character offsets.

- **label:** an uppercase category.
- **negation:** `AFFIRMED` or `NEGATED`. For example, "No evidence of pleural effusion" is `NEGATED`.
- **assertion:** `CERTAIN`, `UNCERTAIN` ("possible", "suspected") or `HYPOTHETICAL` ("rule out", "to exclude").
- **temporality:** `CURRENT` or `HISTORICAL` ("history of").

Qualitative laboratory results ("Protein Nil", "Ketones Absent") are entities with `NEGATED` for nil, absent or negative.

## Appendix: common analyte names

Use these names when the printed test matches them.

- **Chemistry:** glucose, creatinine, urea, blood urea nitrogen, sodium, potassium, chloride, calcium, magnesium, phosphate, uric acid.
- **Lipids:** total cholesterol, HDL cholesterol, LDL cholesterol, VLDL cholesterol, triglycerides, cholesterol/HDL ratio.
- **Liver and pancreas:** ALT, AST, alkaline phosphatase, GGT, total bilirubin, direct bilirubin, indirect bilirubin, albumin, total protein, lipase, amylase.
- **Haematology:** hemoglobin, hematocrit, RBC count, WBC count, platelet count, MCV, MCH, MCHC, RDW, neutrophils percent, lymphocytes percent, ESR.
- **Thyroid and diabetes:** HbA1c, TSH, free T3, free T4.
- **Vitamins and iron:** vitamin D (25-OH), vitamin B12, ferritin.
- **Kidney and cardiac:** eGFR, CRP, troponin I or T, NT-proBNP.
- **Coagulation:** INR.
- **Vital signs:** heart rate, blood pressure (systolic and diastolic as two fields), SpO2, temperature, weight, height.
