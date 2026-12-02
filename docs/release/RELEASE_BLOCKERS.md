# Release blockers

Local code implementation continues under the owner's follow-up instruction. Training, clinical claims, legal grants and publication still require their own evidence.

1. Independent review and a fresh successful hosted CI run on the exact sanitized repair/expansion SHA.
2. Source ownership and a selected MedTwin code licence; reviewed third-party data/annotation/weight/asset permissions and notices.
3. Approved acquisition/storage and authoritative patient mapping for the exact TotalSegmentator dataset. Archive/file checks and registry authorization must pass before training.
4. Adequate extraction/preprocessing/checkpoint storage and compute. The previous free-space observation did not establish capacity for the full experiment.
5. Real held-out experiments, independent paired/longitudinal cohorts and any clinical/regulatory validation required for the intended claims.
6. Sanitized publication history, binary privacy review, current dependency/container security checks and independently controlled off-host recovery.

`scripts/research_release.py audit` reports these technical blockers without copying artifacts. `bundle` requires a new external directory, tracked committed source, explicit allowlisted file hashes, redistribution rights, tree/history scans and all six hosted CI jobs on the source SHA. It does not publish. Failure leaves no bundle marked ready; partial copied output is labelled incomplete.
