# CSV, XLSX, clinical structured data and split integrity

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Maintain both document-intake CSV and structured-training CSV semantics; do not change the verified file-version routing or cell provenance. Audit schema, units, labels, timestamps, missingness, duplicates, cohort identity, outliers and leakage. Fit imputation, scaling, encoding and feature selection only on training data. Preserve unusual valid records and source files. Define patient/site/time grouping and official split suitability before model fitting; record uncertainty when identifiers are absent. Handle regression/survival censoring correctly and prohibit using future outcomes as features.

## Done when
Each eligible task has deterministic manifests, train-only transformation receipts, exact group and class counts, reproducible split checks and a fresh held-out policy. Update the canonical train/validation/test ledger. Maintain historical sample counts as historical, not current patient counts.

## Source directive scope (transcript lines 2100–2138)

### 5. CSV AND STRUCTURED DATA CLEANING

Inspect all clinical tabular datasets.

Implement:

- Missing-value analysis.

- Duplicate-record detection.

- Column and datatype validation.

- Label normalization.

- Unit conversion.

- Clinical reference interval handling.

- Outlier investigation.

- Date and timestamp parsing.

- Patient identity grouping.

- Categorical encoding.

- Class imbalance analysis.

- Feature leakage detection.

- Cross-dataset compatibility checks.

- Fit preprocessing transformations on training data only.

- Preserve raw source files.

- Save reproducible processed versions and transformation metadata.

- Do not silently discard clinically valid unusual values.

## Source directive scope (transcript lines 2209–2239)

### 8. TRAIN, VALIDATION AND TEST MANAGEMENT

Create reproducible dataset-specific training, validation and test partitions.

- Prefer official splits when scientifically suitable.

- Otherwise use appropriate patient-grouped, site-grouped, chronological or stratified splitting.

Ensure:

- No patient overlap between independent partitions.

- No duplicate images across partitions.

- No derived augmentations crossing partitions.

- No related image slices crossing partitions.

- No test-set fitting or threshold optimization.

- No preprocessing fitted using held-out test information.

- Immutable test manifests.

- Reproducible random seeds.

- Independent external validation where possible.

Do not automatically enforce one universal 70/15/15 or 80/10/10 split when official splits or clinical study requirements differ.

Create fresh independent evaluation data if existing test sets have been exposed during model development.
