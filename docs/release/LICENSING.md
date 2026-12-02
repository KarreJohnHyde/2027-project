# Licensing and rights gates

The MedTwin code ownership/licence decision is unresolved. The ignored local Apache-2.0 file came from an upstream extraction and is not adopted as MedTwin's licence. `NOTICE` and `THIRD_PARTY_NOTICES.md` grant no new legal permissions. The owner must determine the code they can license and select the intended terms before a repository-wide grant is added.

Code, datasets, annotations, weights and anatomy have separate records in `rights_registry/resources.json`. The initial expanded inventory contains 544 review-required entries; no new approvals were manufactured. Schema: `rights_registry/resources.schema.json`. Generator: `scripts/build_rights_inventory.py --output <new-path>`; it refuses to overwrite a previous inventory.

`resource_rights.py` validates operation-specific permissions, resource hashes, reviewed evidence-file hashes, attribution and restriction states. New explicit model rights bindings require code/data/annotation/weight components and a checkpoint-bound requirement. Display metadata cannot clear a non-commercial or unverified review. Existing dataset authorization and commercial model-review gates remain authoritative for legacy entries.

Redistribution requires a separate rights decision. Known asset attribution, ShareAlike, non-commercial and no-redistribution terms remain in their original manifests. Download availability, internal evaluation, a public repository and a ready checkpoint are not permission to redistribute a resource or deploy it commercially.
