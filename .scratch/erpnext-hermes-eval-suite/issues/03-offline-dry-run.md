# Offline dry run

Status: resolved
Type: task
Blocked by: 01

## Result

`python evals/run_starter.py --dry-run --out evals/results/offline-dry-run`: 3 PASS, 11 NO_RECORDING, exit 0. Labelled offline everywhere. Evidence in `evals/results/offline-dry-run/`.

The 3 PASS rows are `B-INT-13` and `C-INT-10` (synthetic fixtures; plumbing only) and `C-UNIT-05` (real local run of `redact_pii`). No live value, audit row or tool trace was invented.
