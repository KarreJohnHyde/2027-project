# Dataset and component rights matrix

This is a reconciliation of the existing dataset inventory, not a new licence approval or rescan. Dataset entries can be stale or missing. Exact byte/purpose/annotation/encoder/weight permissions require documented review before new training or deployment. No licence is inferred from a download, public availability or a package licence label.

Source: `dataset_registry/datasets.json`, SHA-256 `3f678ea76e79080326e861519fcac90b068fbd920f0b80c73e748df5e697d795`; original generated date: `2026-10-23T16:52:10.373728+00:00`.

| Dataset ID | Declared domain / task | Declared licence state | Existing integration state | Master review |
| --- | --- | --- | --- | --- |
| 2d-segmentation-dataset | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| behsof | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| benchmarks | unknown / unknown | unknown | NOT_A_MEDICAL_DATASET | REVIEW_REQUIRED |
| brain-stroke-ct-dataset | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| cerebrovascular-lesions | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| data | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| dataset | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| dyed-lifted-polyps | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| dyed-resection-margins | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| esophagitis | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| external-test | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| gastrovision | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| kvasir-dataset-v2 | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| lungcancerdataset | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| mri-tumor-detection-dataset-training-and-testing | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| normal-cecum | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| normal-pylorus | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| normal-z-line | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| polyps | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| segmentations | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| split-data | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| st000001 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| test | mixed_or_unknown; kidney-stone declared only for images/labels subset / mixed_root; object_detection declared only for images/labels subset | DECLARED_CC_BY_4_0_FOR_SCOPED_ROBOFLOW_SUBSET | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| testing | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| train | mixed_or_unknown; kidney-stone declared only for images/labels subset / mixed_root; object_detection declared only for images/labels subset | DECLARED_CC_BY_4_0_FOR_SCOPED_ROBOFLOW_SUBSET | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| training | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| ulcerative-colitis | unknown / unknown | unknown | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| valid | mixed_or_unknown; kidney-stone declared only for images/labels subset / mixed_root; object_detection declared only for images/labels subset | DECLARED_CC_BY_4_0_FOR_SCOPED_ROBOFLOW_SUBSET | DISCOVERED_CATALOG_ONLY | REVIEW_REQUIRED |
| volume-pt1 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| volume-pt2 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| volume-pt3 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| volume-pt4 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |
| volume-pt5 | unknown / unknown | unknown | MOVED_OUT_UNLICENSED | REVIEW_REQUIRED |

## Exact-operation evidence still required

Bind source version and cryptographic identity, original publisher/terms, annotations and label rights, pretrained encoders/weights, research/training/commercial/redistribution/deployment scope, privacy/linkage constraints, reviewer/date and hashed review evidence. Review code and anatomy asset rights separately. A licence name does not prove permitted use in the intended context.

As of 3 December 2026, `rights_registry/resources.json` contains 551 inventory resources, all `REVIEW_REQUIRED`. The earlier 544-resource figure describes a prior inventory. Existing per-model declared terms and historical evaluations remain in the [model passports](MODEL_CARD_INDEX.md). These preserve historical evidence without granting new training rights.

KiTS19 replacement: `PENDING_RIGHTS_REVIEW` and `BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW`. MedCAT: `MEDCAT_MODEL_PACK_UNAVAILABLE`. Longitudinal cohort: `LONGITUDINAL_DATASET_UNAVAILABLE`. Preserve all original records/weights; run only authorized preparation, CPU structural/unit checks and mocked pipeline tests while those holds remain. Hardware telemetry, proposed budgets and synthetic fixtures cannot authorize training.
