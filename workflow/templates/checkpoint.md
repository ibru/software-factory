# Checkpoint — <TASK_ID> <P0n-Sm>

Written by `factory checkpoint`. The newest entry is first. A fresh session reads the top entry and acts on **Next**.

## 2026-12-03T14:22:10Z · step: fixing
- **Done:** applied combined_review_round1 items C-1, C-2, S-1 (commits a1b2c3d, d4e5f6a)
- **State of the tree:** clean; tests green except `test_rounding_half_even` (expected, fixing next)
- **Next:** S-2 — switch `loss.py` rounding to `Decimal.quantize(ROUND_HALF_EVEN)`; then rerun `make test`
- **Watch out:** I-1 depends on `side == CLOSE` detection in `validate.py:41`; don't touch its signature
