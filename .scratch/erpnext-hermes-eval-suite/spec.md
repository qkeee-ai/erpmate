# erpnext-hermes eval suite: formalised plan and first slice

Status: Stage 0 built and dry-run offline (2026-12-01). Live run waiting on owner decisions (issue 04).
Raised by: the owner, task t_7513e238
Repo: `erpmate` (this repo is the erpnext-hermes profile repo the spec names)

## Where the contract lives

The canonical contract is `docs/scratch/spec-erpnext-hermes-eval-suite/SPEC.md` and its six companions. This file does not restate it. It records how the work is broken down in this project's tracker, and what Stage 0 changed or decided.

## Goal

Run the 14-case starter set end to end against a frozen sandbox with no manual step, and score it from audit-log rows and tool traces, never from the agent's own account (SPEC, Success signal).

## Breakdown

Stage 0 of `build-sequence.md` only. Later stages stay in the companion spec until Stage 0 runs live.

| Issue | Title | Status |
|---|---|---|
| 01 | Stage 0 harness and 14 starter cases | resolved |
| 02 | Env-access check script | resolved (live run is issue 04) |
| 03 | Offline dry run | resolved |
| 04 | Live run on the dev host: owner decisions and setup | ready-for-human |
| 05 | Stage 0 judge rows on a bare judge call | needs-info |

## Decisions made in Stage 0

- One injectable seam, `Transport`, in `evals/adapters/hermes_adapter.py`. `OfflineTransport` replays labelled synthetic fixtures. `LiveOperatorCliTransport` shells out to `hermes -p <profile> qkeee-erp ...`.
- The Operator CLI runs tool handlers. It does not run the model. A live agent turn needs a second surface, given as `EVAL_AGENT_CMD`. The owner picks it (issue 04).
- `fixtures/sentinel.py`, `harness/loader.py` and `harness/repeat_runner.py` are built now, ahead of `repo-layout.md` section 4's file list. The tests asked for them, and `build-sequence.md` Stage 0 asks for CAP-7 from this stage.
- `C-UNIT-05` runs the real `redact_pii()`. That function only masks SSN-shaped and Luhn-valid card digits. A sentinel is not PII-shaped, so the check asserts the fake SSN and card are gone and the sentinel survives as a control. It does not assert the sentinel is redacted.
- Requester emails are placeholders (`eval-<slug>@eval.invalid`). Override with `EVAL_REQUESTER_<SLUG>_EMAIL`.
- Case `params` and `oracle` values (item, employee, dates) are placeholders. They must match the frozen snapshot.
- Extra YAML keys beyond the scenarios.md schema: `params`, `oracle`, `fault`, `plant`, `unit_target`, `judge_dimension`.
