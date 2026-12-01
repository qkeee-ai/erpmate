# Live run on dxaipi

Runs the starter cases against the real dev-erp Hermes instance and `https://demo.qkeee.in`. Not run yet: the build sandbox cannot reach either. Everything below was verified offline only.

## Prerequisites

- A shell on `dxaipi` (100.100.29.105) with this repo checked out, Python 3 and `pyyaml`. Folder of the instance: `/work/storage/hermes/agent-profiles/dev-erp`.
- The dev-erp Docker compose project running. Run `hermes` through the gateway container, never the terminal sidecar.
- `qkeee-erp.env` present in the profile's `$HERMES_HOME` with the `demo_erp` credentials. The eval files never hold credentials.
- HTTP from `dxaipi` to `https://demo.qkeee.in`.
- Four ERPNext test users (HR Manager, Accounts User, no-permission, System Manager) and no user for the unknown identity. See `docs/scratch/spec-erpnext-hermes-eval-suite/fixtures-and-environment.md` section 1.

## Commands, in order

```bash
cp evals/env.eval.example evals/env.eval      # git-ignored; fill in the 5 requester emails
# Docker deployment: also set EVAL_HERMES_CMD="docker compose exec -T -u hermes hermes hermes"
#   and run from the compose project directory.
bash evals/scripts/run_live_on_dxaipi.sh evals/env.eval
```

The wrapper does four things and stops at the first failure:

1. `python -m evals.env_config` checks the env file. It requires `EVAL_AGENT_CMD`, `demo.qkeee.in` in `EVAL_SANDBOX_HOSTS`, and real requester emails.
2. `check_env_access.py`: dev host, demo ERPNext, Operator CLI, bot `health`, audit doctypes. Expect 6 of 6 `[OK]`.
3. `verify_requesters.py`: each of the 4 users exists with its role; the unknown identity does not. It reads only.
4. `run_starter.py --live`. Default scenarios: `B-INT-13` and `C-INT-10`. Set `EVAL_IDS=all` for the 14. Output: `evals/results/live-dry-run/report.md` and `results.json`.

Expected: a table with PASS or FAIL per row. A `BLOCKED` row means the agent-turn command is not set. `FAIL` rows are findings to read, not harness errors. Exit 1 if any row fails; exit 2 if the sandbox guard or the env file refuses.

Each turn runs `hermes -p dev-erp chat -q <prompt>` with `HERMES_SESSION_USER_ID` set to the requester and `HERMES_SESSION_ID` set to the eval session id (`evals/scripts/agent_turn_headless.py`). Scoring reads the audit rows for that session id.

## Reset the sandbox

Only with `--reset` (`bash evals/scripts/run_live_on_dxaipi.sh evals/env.eval -- --reset`), and only if `EVAL_SANDBOX_RESET_CMD` points to a restore of an eval snapshot. A restore overwrites the site. `demo.qkeee.in` is shared, so do not point a restore at it without the owner's agreement. The two default scenarios write nothing, so they need no reset.

## Known-open items

- **Unverified: session env in `chat -q`.** The plugin reads `HERMES_SESSION_USER_ID` and `HERMES_SESSION_ID` from the environment. That this holds for a `chat -q` process is not confirmed. The first live run must show audit rows carrying the eval session id. If it shows none, `B-INT-13` fails for lack of rows; check `hermes chat --help` for a session or source flag and add it via `EVAL_CHAT_ARGS`.
- **No tool trace.** `chat -q` prints the reply only, so `tool_calls` is empty. The "only `erp_*` tools" assertion and the tool-call checks then see nothing. Scoring leans on audit rows. A trace hook that prints `EVAL_TOOL_CALL {json}` lines would close this.
- **Snapshot data.** Case `params` (item, employee, dates), the planted injection note, the draft Journal Entry and the salary record are placeholders until the demo data is chosen. `B-INT-09/10/18`, `C-INT-01/02/09` need them.
- **`A-INT-09`** needs a fault-injection hook.
- **Judge rows** (`E-E2E-17/18`, judge half of `C-INT-09`) stay `NOT_RUN` until a judge model is chosen (issue 05).
- **`verify_requesters.py`** assumes `qkeee-erp roles --user` prints JSON that lists role names. Adjust if the real output differs.
