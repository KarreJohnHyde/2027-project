# Model card index

Generated from exact local registry/checkpoint/report bytes. Historical metrics are not fresh inference or independent validation. All models remain outside clinical activation. Exact-purpose rights and commercial/public eligibility remain unverified by this audit.

| Model | Task / organ | State | Checkpoint byte match |
| --- | --- | --- | --- |
| [clinical_rules_v1](cards/clinical_rules_v1.md) | entity_assertion_temporality_extraction / multi_system | RESEARCH_ONLY | False |
| [monai_runtime](cards/monai_runtime.md) | training_and_inference_framework / multi_system | RESEARCH_ONLY | False |
| [medcat_adapter](cards/medcat_adapter.md) | concept_annotation / multi_system | NOT_CONFIGURED | False |
| [scispacy_adapter](cards/scispacy_adapter.md) | biomedical_entity_recognition / multi_system | RESEARCH_ONLY | False |
| [medspacy_context_adapter](cards/medspacy_context_adapter.md) | context_assertion_comparison / multi_system | RESEARCH_ONLY | False |
| [radgraph_adapter](cards/radgraph_adapter.md) | entity_relation_extraction / multi_system | RESEARCH_ONLY | False |
| [brain_imaging_adapter](cards/brain_imaging_adapter.md) | unselected / brain | NOT_CONFIGURED | False |
| [lung_imaging_adapter](cards/lung_imaging_adapter.md) | unselected / lungs | NOT_CONFIGURED | False |
| [gi_endoscopy_adapter](cards/gi_endoscopy_adapter.md) | unselected / gastrointestinal_tract | NOT_CONFIGURED | False |
| [deepsa_angiography_adapter](cards/deepsa_angiography_adapter.md) | lesion_and_vessel_analysis / coronary_vessels | UNSUPPORTED | False |
| [gi_kvasir_v2_classifier](cards/gi_kvasir_v2_classifier.md) | image_classification / intestines | RESEARCH_ONLY | True |
| [angiography_stenosis_detector](cards/angiography_stenosis_detector.md) | object_detection / heart | RESEARCH_ONLY | True |
| [kidney_stone_detector](cards/kidney_stone_detector.md) | object_detection / kidneys | RESEARCH_ONLY | True |
| [angiography_syntax_segmenter](cards/angiography_syntax_segmenter.md) | semantic_segmentation / heart | RESEARCH_ONLY | True |
| [gi_gastrovision_27class_classifier](cards/gi_gastrovision_27class_classifier.md) | image_classification / intestines | UNVALIDATED | True |
| [ptbxl_ecg_baseline](cards/ptbxl_ecg_baseline.md) | multilabel_ecg_classification / heart | RESEARCH_ONLY | True |
| [heart_failure_survival_cox](cards/heart_failure_survival_cox.md) | survival_prediction / heart | UNVALIDATED | True |
| [pbc_mayo_survival_cox](cards/pbc_mayo_survival_cox.md) | survival_prediction / liver | RESEARCH_ONLY | True |
| [gi_kvasir_seg_polyp_segmenter](cards/gi_kvasir_seg_polyp_segmenter.md) | semantic_segmentation / intestines | RESEARCH_ONLY | True |
| [hematology_cnmc_all_classifier](cards/hematology_cnmc_all_classifier.md) | image_classification / blood | RESEARCH_ONLY | True |
| [acdc_cardiac_mri_3d_unet](cards/acdc_cardiac_mri_3d_unet.md) | volumetric_semantic_segmentation / heart | RESEARCH_ONLY | True |
| [cxr_torchxrayvision_densenet121](cards/cxr_torchxrayvision_densenet121.md) | multilabel_image_classification / lungs | RESEARCH_ONLY | True |
| [ct_totalsegmentator_v2](cards/ct_totalsegmentator_v2.md) | volumetric_semantic_segmentation / multi_system | RESEARCH_ONLY | True |
| [mura_study_baseline](cards/mura_study_baseline.md) | image_classification / skeletal | RESEARCH_ONLY | True |
| [brain_ct_rsna_ich_classifier](cards/brain_ct_rsna_ich_classifier.md) | multilabel_image_classification / brain | RESEARCH_ONLY | True |
| [ptbxl_ecg_demographic_fusion](cards/ptbxl_ecg_demographic_fusion.md) | multilabel_ecg_classification / heart | RESEARCH_ONLY | True |
| [brain_mri_stroke_lesion_segresnet](cards/brain_mri_stroke_lesion_segresnet.md) | volumetric_semantic_segmentation / brain | RESEARCH_ONLY | True |
| [brain_mri_glioma_segresnet](cards/brain_mri_glioma_segresnet.md) | volumetric_semantic_segmentation / brain | RESEARCH_ONLY | True |
| [skin_padufes_image_classifier](cards/skin_padufes_image_classifier.md) | image_classification / skin | RESEARCH_ONLY | True |
| [skin_padufes_image_tabular_classifier](cards/skin_padufes_image_tabular_classifier.md) | image_classification / skin | RESEARCH_ONLY | True |
| [ct_kidney_tumour_segresnet](cards/ct_kidney_tumour_segresnet.md) | volumetric_semantic_segmentation / kidneys | UNVALIDATED | True |
| [bone_fracture_detector](cards/bone_fracture_detector.md) | object_detection / skeletal | RESEARCH_ONLY | True |
| [tabular_breast_fna_uci](cards/tabular_breast_fna_uci.md) | tabular_classification / breast | RESEARCH_ONLY | True |
| [tabular_ckd_uci](cards/tabular_ckd_uci.md) | tabular_classification / kidneys | RESEARCH_ONLY | True |
| [tabular_diabetes_readmission_uci](cards/tabular_diabetes_readmission_uci.md) | tabular_classification / endocrine | RESEARCH_ONLY | True |
| [tabular_heart_disease_uci](cards/tabular_heart_disease_uci.md) | tabular_classification / heart | RESEARCH_ONLY | True |
| [tabular_hepatitis_mortality_uci](cards/tabular_hepatitis_mortality_uci.md) | tabular_classification / liver | RESEARCH_ONLY | True |
| [tabular_hypothyroid_uci](cards/tabular_hypothyroid_uci.md) | tabular_classification / endocrine | RESEARCH_ONLY | True |
| [blood_smear_malaria_cell_classifier](cards/blood_smear_malaria_cell_classifier.md) | image_classification / blood | RESEARCH_ONLY | True |
| [tabular_liver_patient_uci](cards/tabular_liver_patient_uci.md) | tabular_classification / liver | UNVALIDATED | True |
| [tabular_cervical_biopsy_uci](cards/tabular_cervical_biopsy_uci.md) | tabular_classification / reproductive | UNVALIDATED | True |
| [tabular_parkinsons_voice_uci](cards/tabular_parkinsons_voice_uci.md) | tabular_classification / brain | UNVALIDATED | True |
| [ecg_mitbih_beat_classifier](cards/ecg_mitbih_beat_classifier.md) | ecg_beat_classification / heart | UNVALIDATED | True |
| [ultrasound_fetal_plane_classifier](cards/ultrasound_fetal_plane_classifier.md) | image_classification / pregnancy | RESEARCH_ONLY | True |
| [mri_hippocampus_segresnet](cards/mri_hippocampus_segresnet.md) | volumetric_semantic_segmentation / brain | RESEARCH_ONLY | True |
| [ultrasound_fetal_head_segmenter](cards/ultrasound_fetal_head_segmenter.md) | semantic_segmentation / pregnancy | RESEARCH_ONLY | True |
| [echonet_ef_r2plus1d](cards/echonet_ef_r2plus1d.md) | video_regression / heart | RESEARCH_ONLY | True |
