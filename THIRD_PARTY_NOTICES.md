# Third-party rights records

MedTwin source, datasets, annotations, pretrained weights and anatomy assets have separate rights. A licence string in a catalogue is a declaration, not an approval for every use.

The versioned inventory is `rights_registry/resources.json`, validated by `backend/app/services/resource_rights.py`. The inventory includes declared terms for locked JavaScript and backend dependencies. All require review and grant no new rights. Existing dataset authorizations and commercial model reviews remain in `dataset_registry/tasks.json` and `model_registry/commercial_review.json`; they are not overwritten by this inventory.

Anatomy source authors, source URLs, individual licences and ShareAlike/non-commercial restrictions remain in `public/anatomy/manifest.json`, `atlas-index.json` and `docs/anatomy/`. The procedural triangle in `tools/browser-qa/fixtures/` is original CC0 software-test geometry; it is not anatomy.

The ignored local top-level Apache-2.0 `LICENSE` belongs to an imported upstream extraction. It is not a MedTwin licence grant. Repository ownership and the choice of a MedTwin licence require a separate owner decision. Do not redistribute code, datasets, annotations, weights or GLBs until their respective rights and notices are verified.

The strict-open audit records the original publisher statements and applicable attribution and share-alike obligations in [the licence evidence manifest](rights_registry/open_licence_evidence.json). It preserves dataset attribution separately from starting-weight rights. The candidate's actual release inventory and publication notices still require approval. [Current review](docs/open-resources/MEDTWIN_FINAL_ACCEPTANCE.md)

The publisher lists CC BY 4.0 for TEZ's TEZ_ROI_AUG v3 kidney-stone detection annotations and veda's bone fracture detection v4 release. Preserve attribution to the named publisher, a link to the licence and a description of modifications when reusing eligible material. Original image provenance, patient privacy and training eligibility remain separately reviewed. [TEZ v3](https://universe.roboflow.com/tez-nwkf5/tez_roi_aug/dataset/3) ? [veda v4](https://universe.roboflow.com/veda/bone-fracture-detection-daoon/dataset/4) ? [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Concept linking uses names from the Mondo Disease Ontology (Monarch Initiative, release 2026-12-01, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), Uberon (release 2026-11-05, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)) and the Human Disease Ontology (University of Maryland School of Medicine, release 2026-11-30, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)). MedTwin filters the names to current human terms and leaves out those listed in the index manifest; the ontology files and the built index are not distributed with this repository.
