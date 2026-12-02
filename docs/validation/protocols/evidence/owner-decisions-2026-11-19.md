# Owner decisions, 2026-11-19 (recorded verbatim from the chat by Claude Code)

The owner answered three questions in the chat session on 2026-11-19:

1. **Download.** Kvasir-Capsule labelled images (`kvasir-capsule-labeled-images.zip`, 521 MB, datasets.simula.no; research and education terms). Answer: "Yes, download it (Recommended)".
2. **GPU hold.** "GPU training crashed your laptop three times (up to 13 November). Training on CPU is slower but has been safe. How should training run?" Answer: "CPU only, one job at a time (Recommended)".
3. **Training.** "Which models should I train and then test once on their held-out patients? Each gets acceptance criteria fixed before training; results stay research-only and are not registered as working models without review." Answer: liver (MSD Liver), pancreas (MSD Pancreas), kidney tumour replacement (KiTS19), and small-bowel classifier (Kvasir-Capsule).

Earlier in the same message the owner wrote: "proceed eveything that you want to do. and try to download which ar not present and train and test them".

**Research-rights decision for KiTS19.** The owner approves local, non-commercial research training and testing under the dataset's CC BY-NC-SA 4.0 licence, which was re-read from the publisher on 2026-11-17. This decision does not cover:

- commercial use;
- redistribution of the data;
- redistribution or publication of trained weights (share-alike applicability is unreviewed);
- clinical use.

The rights-registry entries for these uses stay `REVIEW_REQUIRED`.

**GPU.** The GPU hold is **not** lifted. Only CPU training with CUDA hidden is approved.
