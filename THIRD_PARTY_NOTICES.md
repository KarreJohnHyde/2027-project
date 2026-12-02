# Third-party rights records

MedTwin source, datasets, annotations, pretrained weights and anatomy assets have separate rights. A licence string in a catalogue is a declaration, not an approval for every use.

The versioned inventory is `rights_registry/resources.json`, validated by `backend/app/services/resource_rights.py`. The expanded inventory has 544 records, including declared terms for locked JavaScript and backend dependencies. All require review and grant no new rights. Existing dataset authorizations and commercial model reviews remain in `dataset_registry/tasks.json` and `model_registry/commercial_review.json`; they are not overwritten by this inventory.

Anatomy source authors, source URLs, individual licences and ShareAlike/non-commercial restrictions remain in `public/anatomy/manifest.json`, `atlas-index.json` and `docs/anatomy/`. The procedural triangle in `tools/browser-qa/fixtures/` is original CC0 software-test geometry; it is not anatomy.

The ignored local top-level Apache-2.0 `LICENSE` belongs to an imported upstream extraction. It is not a MedTwin licence grant. Repository ownership and the choice of a MedTwin licence require a separate owner decision. Do not redistribute code, datasets, annotations, weights or GLBs until their respective rights and notices are verified.
