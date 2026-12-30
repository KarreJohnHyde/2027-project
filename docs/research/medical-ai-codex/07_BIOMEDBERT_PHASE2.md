# BiomedBERT Phase 2 and clinical Transformer research

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Starting point
Phase 1 frozen heads: literature-only held-out F1 NCBI 0.777, BC5CDR 0.817, BioScope cue 0.854, scope token F1 0.922 and exact scope PCS 0.482. Phase 2 synthetic BIO decoder validation is not model training. Preserve Phase 1 and do not reopen its test sets for tuning.

## Execute
Read the draft Phase 2 protocol and existing code (`ml_training/clinical_bert.py`, `biomedbert_phase1.py`, `biomed_corpora.py` and applicable experimental serving contract). Resolve lawful de-identified clinical report development and fresh independent evaluation cohorts, annotation guidelines, task labels, split hashes, comparator alignment, compute budget, candidate freeze and evaluation authorization. Compare rule-based NLP, scispaCy, medSpaCy, RadGraph and appropriate BERT heads/fine-tuning on identical eligible tasks. Record full-encoder vs frozen-head training explicitly. No promotion from literature-only evidence.

## Done when
Approved protocol and cohort bind to code/data hashes; eligible training actually runs and records epochs, losses and candidate hash; independently evaluated spans/assertions/relations are reported with uncertainty and limitations. Main report integration remains gated until evidence and approval support it.

## Source directive scope (transcript lines 3600–3630)

### 6. BiomedBERT Phase 2

Advance beyond the synthetic BIO decoder validation.

Complete the registered protocol preparation, including:

- Eligible clinical report dataset.

- Annotation definitions.

- Patient-separated development partitions.

- Fresh independent evaluation cohort.

- Frozen evaluation metrics.

- Comparator models.

- Training configurations.

- Compute budget.

- Promotion and abstention criteria.

Evaluate appropriate BiomedBERT fine-tuning strategies against the existing rule-based NLP, scispaCy, medSpaCy and RadGraph components.

Cover disease recognition, organ identification, anatomical laterality, negation, uncertainty, severity, temporal context, measurements and medical relationships.

- Once the applicable protocol and cohort approvals are established, execute actual Phase 2 training.

- Do not reuse Phase 1 held-out literature data for tuning.
