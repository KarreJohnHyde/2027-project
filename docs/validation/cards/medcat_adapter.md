# Clinical concept-linking terminology adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "medcat_adapter",
  "display_name": "Clinical concept-linking terminology adapter",
  "state": "NOT_CONFIGURED",
  "registry_status": "WEIGHTS_MISSING",
  "processor_only": false,
  "organ": "multi_system",
  "task": "concept_annotation",
  "label_ontology": [],
  "framework": "medcat 2.3.0",
  "adapter": "app.services.clinical_nlp_adapter",
  "modalities": [
    "DOCUMENT"
  ],
  "supported_inputs": [
    "text/plain"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": null,
    "exists": false,
    "sha256": null,
    "declared_sha256": null,
    "matches_declared": false
  },
  "evaluation_report": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "historical_evaluation": {},
  "dataset_version_declared": null,
  "dataset_licence_declared": null,
  "split_manifest": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "quality_assessment": null,
  "limitations": [
    "MedCAT 2.3.0 is installed in WSL and linked into report analysis; it runs on every report when its environment exists.",
    "The only model pack present is MedCAT's example pack: 2 concepts ('Kidney Failure', 'Failure of Kidneys'), never trained. It demonstrates the integration and is not a clinical vocabulary.",
    "Concept linking needs a UMLS or SNOMED CT model pack (licensed vocabularies); point MEDTWIN_MEDCAT_MODEL_PACK at one. Packs are pickled: load trusted ones only.",
    "Linked mentions are separate statements (MODEL_CONCEPT) with rule context; they never replace rule statements. No annotated clinical corpus evaluation."
  ],
  "validation_readiness": null,
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
