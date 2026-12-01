# Live run on the dev host: owner decisions and setup

Status: decisions resolved (2026-12-01); setup tasks remain, ready-for-human
Type: decision + task
Blocked by: 01, 02
Triage: ready-for-human

## Owner answers (verbatim)

1. "Live run need to happen in dxaipi as mentioned earlier. If required create/spawn a new sandbox with access enabled for ssh to dxaipi as well as curl/http access to demo.qkeee.in URL as well."
2. "headless chat invocation"
3. "use demo.qkeee.in"

## How the answers were applied

| Decision | Applied as |
|---|---|
| Run on dxaipi | `evals/scripts/run_live_on_dxaipi.sh`, runbook `evals/LIVE-RUN.md` |
| Agent turn = headless chat | `evals/scripts/agent_turn_headless.py` runs `hermes -p <profile> chat -q`; set as `EVAL_AGENT_CMD` in `evals/env.eval.example` |
| Sandbox = demo.qkeee.in | `EVAL_SANDBOX_HOSTS=demo.qkeee.in`; `env_config` rejects a file without it; the production guard refuses any other host |

## The one remaining infra ask

A runner that can SSH to `dxaipi` and reach `https://demo.qkeee.in` over HTTP. The owner or operator provides it, or runs the package on `dxaipi` directly. The build sandbox has neither, so it cannot do this step.

## Remaining setup tasks (on dxaipi)

- Provision the 4 requesters with `init-bot`; leave `requester_unknown_identity` unprovisioned. Set `EVAL_REQUESTER_*_EMAIL`.
- Seed the snapshot with the items, employees, leave allocation, salary record, planted injection note and draft Journal Entry that the case `params` name, or edit the `params`.
- Add a fault-injection hook for `A-INT-09`.
- Agree whether a snapshot restore may touch `demo.qkeee.in` (shared); set `EVAL_SANDBOX_RESET_CMD` only if so.
- Confirm the first live run shows audit rows tagged with the eval session id (see `evals/LIVE-RUN.md`, known-open items).
- Run `bash evals/scripts/run_live_on_dxaipi.sh evals/env.eval`.
