# Owner decision: SYNTAX protocol amendment 6 (27 November 2026)

**Protocol:** `arcade-syntax-class-imbalance-v1`, stage 1 under amendment 5 (owner's Option 1).
**Recorded by:** Claude Code at 06:45 UTC from the owner's answer in chat.

## What happened

- A3 (weighted cross-entropy plus class-aware sampling, seed 20261122) was admitted at 19:18:53 UTC on 26 November.
  - Its projection was 21.6 minutes; it needed 24.8 and 186.0 remained.
- The owner powered the PC off at 19:19:31 UTC (System event 1074, from Explorer.EXE).
  - The user session logged off at 19:19:38. The PC slept at 19:19:39 and resumed from hibernate at 06:21:43 UTC on 27 November.
  - The launcher, guard and trainer ended with the session.
- A3 had run for 36 seconds. It had written its config, source snapshot, split manifest and reference-mask cache.
  - It completed no epoch and computed no validation; no select-half prediction exists.
  - It opened no confirmation half and no test split.
- The ledger counts the interrupted attempt as run 5 of 5 (guard minutes used: 114.6 of 300).
  - Amendment 5 lists the five runs as "the aborted A0, A0, A1, A2, A3".
  - A rerun from scratch is therefore a sixth run. The trainer cannot resume without `resume.pt`, and it refuses an existing output folder.

## Question put to the owner

The owner chose among three options:
- rerun A3 as run 6;
- close stage 1 without A3;
- hold everything.

**Answer: "Rerun A3 as run 6".**

## Amendment 6, as approved

1. **Run cap:** one replacement run, for A3 only. The run cap becomes 6, and the sixth run is usable only by A3.
2. **Unchanged:** the 300-minute cap, the 1.15 admission multiplier and the per-arm admission rule.
3. **Identical inputs:** the replacement uses the same command, seed, trainer and protocol bytes as A1 and A2:
   - `ml_training/segment.py` SHA-256 `ccdc22f1def70bf77cf1c06793990e3e0550f1ed7f570c1e2132a308bf0381a8`;
   - protocol file SHA-256 `fff4c88e04cabae8e3a228e13f810cc31f629f6c52d95866621599e6df5de91c`;
   - samples manifest SHA-256 `02e870913595492ef2591a249c227e1376a3ae404ef8b477725f870d5fe8602a`.
4. **Interrupted folder:** renamed to `A3-s20261122-interrupted-shutdown`. It is kept unchanged apart from the rename, with its `interruption-record.json`, and still counts toward runs and minutes.
5. **Protocol record:** to keep the protocol bytes identical for the replacement run, amendment 6 is merged into the protocol's `amendments` list only after A3 finishes. Until then, this file and `ml_training/syntax_stage_selection.py` (`A3_INTERRUPTED_FOLDER`, `stage1_max_runs`) are the record.
6. **Unchanged rules:**
   - the selection rule (`stage1-decide`: floored target-segment primary, strictly above A0);
   - single-seed exploratory labelling;
   - the sealed confirmation half;
   - no automatic promotion.

## Not authorised by this decision

- A further run of any arm.
- Stage 2.
- Any loader or trainer change.
- Opening the confirmation half or the test split.
- Promotion.
