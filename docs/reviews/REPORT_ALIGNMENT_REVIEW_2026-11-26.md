# Independent review: report-to-model alignment (26 November 2026)

**Verdict: PASS, with one observation for the interface.**

| | |
|---|---|
| Reviewer | Claude Code, a separate session from the author (Codex). This is a software review, not a clinical validation. |
| Reviewed | `backend/app/services/report_alignment.py` (uncommitted, SHA-256 `b471b1d535b8…`) and its graph builder `universal_evidence.build_graph`. |
| Against | V11 section 8: reports from different patients, different examinations or incompatible dates must never count as corroboration. |
| Changes made | None to the author's files. |
| Probes | `docs/reviews/report_alignment_review_probes.py`: 18 passed. Extended the same day to 37; all pass (see below). |

**Reproduce** from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m pytest ..\docs\reviews\report_alignment_review_probes.py -p no:cacheprovider -o addopts=
```

## What holds

- **Patients.** The graph is built for one case; every query filters on `case_id`, and an examination ID is attached only if that examination belongs to the case. A report from another patient cannot enter.
- **Examinations and dates.** A pair needs the same examination ID on both sides. A statement or finding without one is never paired. Probe: another examination produces no pair.
- **Source independence.** A report and a finding from the same file are never paired.
- **Report qualifiers.** A statement is never paired when:
  - it names a side or a narrower anatomical site, which a whole-image label cannot confirm;
  - it is historical, about a family member, or uncertain;
  - it or the finding is withdrawn, or the statement is under correction;
  - it does not come from a report;
  - it is not a finding or condition, or names a different entity.

  Each condition has its own probe.
- **Direction.** An affirmed report with a positive model output is concordant. A negated report with a positive output is flagged `REVIEW_DISCORDANCE`. A chest finding below the operating point with a negated report is concordant.
- **Robustness.** Report label case does not matter. The comparison limit is reported as truncated, not silently cut.

## Observation (low)

For the GI classifier and the fracture detector, `native_claims` creates a comparison only from a positive model output. When a report affirms a polyp or a fracture and the model output is negative, no comparison appears, so a possible miss is never flagged for review. Not comparing negative outputs is defensible: the fracture detector's recorded recall is 0.22, so its silence is weak evidence. The interface should state that model-negative results are not compared for these models, rather than showing nothing.

Status at 09:20 UTC: still open. The fix belongs in the author's uncommitted interface files, which this reviewer does not edit. The probe `test_gi_and_fracture_compare_positive_outputs_only` now pins the service behaviour that the interface note must describe.

## Extension: 19 more probes (owner asked to extend the alignment tests)

Same file and the same synthetic nodes; the service file is unchanged (SHA-256 `b471b1d535b8…`). All 37 pass.

| Area | What the new probes check |
|---|---|
| Claim parsing | A chest output gives no claim when it is weak, has no weak flag, has a non-boolean operating-point flag, or has a NaN, out-of-range or boolean score. The same holds for an unmapped label or a non-record entry. A wrong model ID, a wrong output type, a non-list finding set, an infinite GI probability, a non-polyp GI class or a non-fracture detection class also gives none. |
| Term matching | Every mapped comparison term (chest, GI, fracture) is already case-folded. Statement keys are case-folded, so an uppercase term would silently never pair. |
| Positive-only GI and fracture | A negated polyp report with a GI "polyps" output is flagged for review. A non-polyp GI class, or a fracture output with only below-threshold boxes, gives no pair, never a concordant one. The fracture score is the largest valid above-threshold score: invalid boxes and scores are ignored. |
| Statement eligibility | No pair when the assertion is neither affirmed nor negated, when there is no quote, for another anatomy system, when the system was dropped by a site or entity correction, or for a procedure. |
| Pairing | A definite condition pairs. Two statements pair separately, each with its own direction. |
| Limits and views | A zero limit reports truncation only when a pair exists. The current view withholds embedded report snapshots without changing the stored inference output. |
