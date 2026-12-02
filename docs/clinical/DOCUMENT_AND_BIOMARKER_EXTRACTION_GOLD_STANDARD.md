# Independent document and biomarker reference contract

This is an annotation protocol, not a claim that a gold-standard dataset exists. The owner-supplied regression files have been inspected during development and cannot be relabelled an unexposed held-out set.

For every permitted original, freeze its SHA-256, document/page identity, full-page render settings and image hash. Independently transcribe readable text and annotate each analyte, exact value/comparator, original unit, specimen, method, collection time, interval and source box. Preserve unreadable/censored states. Do not generate reference labels from MedTwin predictions. Require a distinct reviewer, hash-bound finalized annotation and explicit data-use authority.

`scripts/review_document_annotations.py` validates versioned reference artifacts. `scripts/evaluate_independent_reports.py` verifies source/permission/reference bindings before computing OCR, field or entity agreement. Missing references mean accuracy is unavailable, not zero or success.

Rules and optional NLP outputs remain pending human review. Photographed ECGs are images, not sampled waveforms. Software screenshots and model-dashboard values are secondary artifacts and must not become primary clinical findings. Original evidence and versioned corrections remain separate.

See [the upgrade execution report](../implementation/2026-11-16/ADVANCED_UPGRADE.md) and [the implementation contracts](../implementation/playbook/README.md).
