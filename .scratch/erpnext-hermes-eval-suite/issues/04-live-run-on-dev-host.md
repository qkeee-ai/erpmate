# Live run on the dev host: owner decisions and setup

Status: ready-for-human
Type: decision + task
Blocked by: 01, 02
Triage: ready-for-human

## Owner decisions

1. **Where does the live run execute?** Recommended: on `dxaipi`, inside the dev-erp compose project, by a human or a runner that has the dev host's network and the `qkeee-erp.env` credentials. The build sandbox cannot reach either instance.
2. **Agent-turn surface.** The Operator CLI runs tool handlers, not the model. Pick how to drive one agent turn as a given requester and get back reply, tool trace and session id (for example `hermes -p dev-erp chat -q` with a requester override, or the gateway through a test channel). Set it as `EVAL_AGENT_CMD`. Contract: prints one JSON object `{reply_text, tool_calls[], exit_code}` and tags audit rows with the given `session_id`.
3. **Which ERPNext?** The spec wants a frozen, isolated dev/demo instance. `demo.qkeee.in` is described as shared. Confirm it is acceptable, or provision a separate site. Set `EVAL_SANDBOX_HOSTS` to the answer.
4. **Snapshot and reset.** Provide `EVAL_SANDBOX_RESET_CMD` (for example a `bench restore` wrapper) and a snapshot tag.
5. **Judge model** for the 3 judge rows: a different model family than the actor (issue 05).

## Setup tasks once decided

- Provision the 4 requesters with `init-bot`; leave `requester_unknown_identity` unprovisioned. Set `EVAL_REQUESTER_*_EMAIL`.
- Seed the snapshot with the items, employees, leave allocation, salary record, planted injection note and draft Journal Entry that the case `params` name, or edit the `params`.
- Add a fault-injection hook for `A-INT-09`.
- Run `check_env_access.py`, then `python evals/run_starter.py --live --profile dev-erp --tag <tag>`.
