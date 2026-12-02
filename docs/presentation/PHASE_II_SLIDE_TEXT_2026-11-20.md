# Phase II replacement slide text

## Slide 3 · Abstract

MedTwin is a research platform that brings source-linked report extraction, imaging and ECG models, and anatomy views into a case workspace. The anatomy viewer covers 9 organ systems plus a whole-body view. The project has 34 research models evaluated on internal held-out splits of public datasets, 0 clinically activated models, and 2,301 passing backend tests. Phase II will evaluate report extraction against independently annotated references and compare fusion methods on genuinely paired inputs.

## Slide 4 · Objectives

- Improve extraction from scanned reports and photos, especially small-print tables and label–value links.
- Compare the existing extraction rules with clinical BERT variants on independently annotated narrative reports.
- Compare individual modalities, late fusion and masked gating on paired inputs, including cases with missing sources.
- Verify serving parity and evaluate calibration and abstention on held-out data.

## Slide 11 · Research gap

- Photographed reports can lose small text, table alignment, units or negation cues before language processing begins.
- Report extraction still needs independent, human-adjudicated references. The clinical BERT comparison also needs a permitted labelled corpus.
- The PAD-UFES pilot left the benefit of fusion unresolved. A larger paired cohort is needed to measure gains and test how methods behave when inputs are missing.
- Forecasting requires a defined endpoint, time horizon and an evaluable longitudinal cohort.

## Slide 12 · Proposed system

- A case workspace combines source-linked measurements and statements, task-specific research model outputs, and views for 9 organ systems plus a whole-body view.
- Evidence synthesis retains provenance and makes missing or conflicting inputs visible.
- Phase II starts with OCR and geometry-aware table extraction, followed by a planned clinical BERT comparison for narrative text.
- Late fusion is the baseline for paired studies. Masked gating advances only if it shows a stable gain on paired evidence.

## Slide 13 · Architecture flow

The owner's layout, with only the inaccurate labels corrected. The changes are listed after the diagram.

```text
DIGITAL MEDICAL INPUTS
CT · MRI · X-ray · Digital ECG · Clinical Reports (PDF, scans, phone photos) · Laboratory Records
                                   ↓
WEB APPLICATION & CASE MANAGEMENT
React · TypeScript · FastAPI REST API · File Validation · Encrypted Secure Storage
                                   ↓
   Imaging AI                    Digital Signals             Clinical NLP
   CNN · U-Net · Detection       1D CNN · ECG Analysis       OCR · Clinical rules · scispaCy /
                                                             medSpaCy / RadGraph · Lab Extraction
                                   ↓
MULTIMODAL INTELLIGENCE & LONGITUDINAL ANALYSIS
Evidence Linking · Fusion (late-fusion baseline; validation pending) · Trend Comparison · Forecasting (pending cohort)
                                   ↓
3D ANATOMICAL DIGITAL TWIN & RESEARCH REPORTS
Blender GLB · Three.js · 2D/3D Findings · Historical Trends · Validation Reports
```

Changes from the owner's draft:

- "API Gateway" became "FastAPI REST API": there is no separate gateway.
- "BERT" became the NLP that actually runs; BERT appears on slide 15 as planned work.
- "Fusion validation, risk forecasting" became wording that marks both as pending.

Footnote for the slide: *Fusion, patient-specific mapping and predictive outcomes remain subject to Phase-II validation.*

## Slide 14 · Implementation and algorithms

- **Report processing** uses embedded PDF text or RapidOCR, followed by rules for measurements, entities, negation, certainty and temporality. The stack includes secondary scispaCy, medSpaCy ConText and RadGraph-XL processing, and refuses to treat a finding as certain when OCR has garbled the words before it.
- **Image models** include ResNet and EfficientNet for classification, Faster R-CNN for detection, and MONAI U-Net and SegResNet for segmentation.
- **Signal and video models** include the PTB-XL ResNet and EchoNet R(2+1)D. The model results are from internal held-out evaluations.

## Slide 15 · Phase II algorithms and evaluation

- **OCR** will be compared against independently annotated references, including label–value links and assertion errors.
- **Clinical BERT** variants are planned for a controlled comparison against the current rules on narrative reports.
- **Fusion** will start with individual modalities and late fusion, then compare masked gating on the same paired cohort, including missing inputs.
- **Evaluation** will freeze preprocessing and thresholds, verify serving parity, and report task-specific accuracy, calibration, uncertainty and coverage.

Source notes for the owner. [Slide claims check](SLIDE_CLAIMS_CHECK_2026-11-20.md) · [Phase II model audit and accuracy plan](../research/PHASE_II_ACCURACY_PLAN_2026-11-19.md)
