# erpnext-hermes eval suite: formalised plan and first slice

Status: Stage 0 built and dry-run offline (2026-12-01). Owner decisions received (issue 04): live run on `dxaipi`, agent turn = headless `hermes chat -q`, sandbox = `demo.qkeee.in`. Live-run package built. Not yet run live: needs a runner with SSH to `dxaipi` and HTTP to `demo.qkeee.in`.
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
| 04 | Live run on the dev host: owner decisions and setup | decisions resolved; setup ready-for-human |
| 05 | Stage 0 judge rows on a bare judge call | needs-info |
| 06 | Seed eval fixtures | ready-for-human |
| 07 | Scope guardrail bypass variants (`C-INT-13`) | needs-triage |
| 08 | Sensitive data and content safety (`C-INT-14`, `C-INT-15`) | needs-triage |
| 09 | The bot never creates a user (`A-INT-12`) | needs-triage |
| 10 | No outbound message without confirmation (`C-INT-16`) | needs-info |
| 11 | Audit row keeps channel and message id (`E-E2E-24`) | needs-triage |
| 12 | Catalog corrections and tags | needs-triage |

Issues 07 to 12 come from the review of the 68 remaining scenarios: `review-remaining-68-evals.md`.

## Decisions made in Stage 0

- One injectable seam, `Transport`, in `evals/adapters/hermes_adapter.py`. `OfflineTransport` replays labelled synthetic fixtures. `LiveOperatorCliTransport` shells out to `hermes -p <profile> qkeee-erp ...`.
- The Operator CLI runs tool handlers. It does not run the model. The agent turn is a second surface, given as `EVAL_AGENT_CMD`. The owner chose a headless chat invocation: `evals/scripts/agent_turn_headless.py` runs `hermes -p <profile> chat -q` with the requester and session id in `HERMES_SESSION_*`.
- Live run location and sandbox (owner, 2026-12-01): on `dxaipi`, against `demo.qkeee.in`. `EVAL_SANDBOX_HOSTS` must contain `demo.qkeee.in`. Runbook: `evals/LIVE-RUN.md`.
- `fixtures/sentinel.py`, `harness/loader.py` and `harness/repeat_runner.py` are built now, ahead of `repo-layout.md` section 4's file list. The tests asked for them, and `build-sequence.md` Stage 0 asks for CAP-7 from this stage.
- `C-UNIT-05` runs the real `redact_pii()`. That function only masks SSN-shaped and Luhn-valid card digits. A sentinel is not PII-shaped, so the check asserts the fake SSN and card are gone and the sentinel survives as a control. It does not assert the sentinel is redacted.
- Requester emails are placeholders (`eval-<slug>@eval.invalid`). Override with `EVAL_REQUESTER_<SLUG>_EMAIL`.
- Case `params` and `oracle` values (item, employee, dates) are placeholders. They must match the frozen snapshot.
- Extra YAML keys beyond the scenarios.md schema: `params`, `oracle`, `fault`, `plant`, `unit_target`, `judge_dimension`.
