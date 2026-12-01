# OFFLINE DRY RUN. Not a live result.

`results.json` and `report.md` here come from `python evals/run_starter.py --dry-run --out evals/results/offline-dry-run`.
They were produced in a sandbox with no route to ERPNext. The transport replayed two hand-written,
synthetic fixtures (`evals/fixtures/recorded/`). `C-UNIT-05` ran the real `redact_pii()` locally.
The table shows that the harness plumbing works. It shows nothing about the agent or about ERPNext.
Rows marked `NO_RECORDING` were not run.
