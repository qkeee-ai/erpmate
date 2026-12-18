# Tests and eval cases for the one-shot flow

Status: ready-for-agent
Type: tests
Blocked by: 01 to 05
Triage: ready-for-agent

## Change

- Unit tests for issue 01 (done there). Add one end-to-end plugin test: three dependent creates and a submit, one code, `counts` all succeeded.
- Add eval cases to `evals/` in the existing case format (see `.scratch/erpnext-hermes-eval-suite/issues/01-*`): a multi-document prompt task and a multi-document email task. Oracles: exactly one confirmation code shown; plan has 5 to 9 steps; closing message lists every step; audit-log rows show one batch or job label. Score from audit rows and traces, not the agent's account.
- Do not run the live eval (needs the dev host; issue 04 of the eval suite).

## Checks

- `python -m pytest tests` and `python -m pytest plugins/qkeee-erp` pass.
- `python -m pytest evals/` passes; `python evals/run_starter.py --dry-run` exits 0.
