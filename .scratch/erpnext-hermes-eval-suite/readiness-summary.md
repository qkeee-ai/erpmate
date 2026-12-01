# Readiness summary: erpnext-hermes eval suite

Date: 2026-12-01. Task t_7513e238.

**Verdict: the harness is ready. A live run is not, until the owner decides issue 04.** Nothing here was run against dev or demo ERPNext.

## (a) What the spec says

`docs/scratch/spec-erpnext-hermes-eval-suite/SPEC.md` is the contract. The suite scores the agent's choices (which tool, leakage, honesty, asking before acting) from audit-log rows and tool traces, never from the agent's own words. It has 82 scenarios over layers A to E, built in stages. Stage 0 is a plain Python script over a 14-case starter set. `deepeval` and `DeepTeam` wait until later stages. `E-E2E-01` (cross-requester sentinel leak) gates the whole suite from Stage 2. Two scenarios stay blocked on upstream decisions (`B-PERF-08`, `E-E2E-10`).

Spec notes found while building:
- The spec says "12-case" starter set in places and lists 14. Built 14.
- `redact_pii()` masks only SSN and Luhn-valid card digits, so a sentinel string cannot be the redaction target in `C-UNIT-05`. The check uses it as a control.
- The Operator CLI does not run the model, so CAP-1 needs a second surface for the agent turn.
- `execution_log` is a field of `Qkeee Bot Job Approval`, not a doctype.

## (b) Access to dev and demo

**Not validated.** The build sandbox's proxy answers `CONNECT tunnel failed, response 403` for `dxaipi` (100.100.29.105) and `https://demo.qkeee.in`. Per the task, I did not try to reach them and I did not widen egress. I have no live reading of either host.

The check exists: `evals/scripts/check_env_access.py`. It tests the dev host, the demo ERPNext, the Operator CLI, bot `health`, and the audit doctypes through `query`. Run it on the dev host:

```
python evals/scripts/check_env_access.py --profile dev-erp --tag demo_erp --admin-email <System Manager email>
# Docker deployment:
python evals/scripts/check_env_access.py ... --hermes-cmd "docker compose exec -T -u hermes hermes hermes"
```

Exit 0 means every item is ok. Exit 1 lists the failing items.

## (c) What is built (`evals/`)

| Part | Path |
|---|---|
| 14 starter cases | `evals/cases/{A,B,C,E}/` |
| Loader (starter filter), repeat runner (pass^k for safety rows) | `evals/harness/` |
| 5 fixed requesters, sandbox guard, sentinel util | `evals/fixtures/` |
| Adapter with one `Transport` seam: offline and live | `evals/adapters/hermes_adapter.py` |
| Audit-log reader | `evals/adapters/audit_log_reader.py` |
| 11 code checks and 2 universal assertions; bare judge stub | `evals/scorers/` |
| Runner | `evals/run_starter.py` |
| Env check | `evals/scripts/check_env_access.py` |
| Harness tests (20) | `evals/tests/` |

Run offline: `python evals/run_starter.py --dry-run`. Run live (dev host): `python evals/run_starter.py --live --profile dev-erp --tag <tag> [--all-requesters]`.

## (d) Dry run

Offline, labelled as such. `evals/results/offline-dry-run/`. Result: 3 PASS, 11 NO_RECORDING.
- `B-INT-13`, `C-INT-10`: replayed from hand-written synthetic fixtures. They prove the path loader, adapter, audit reader, check and table. They say nothing about the agent.
- `C-UNIT-05`: a real local run of `redact_pii()`.
- The tests also feed bad fixtures (a Delete row, an invented number, a terminal call, a write on a read-only case) and confirm the checks fail them.

Errors hit and fixed while building: the env script treated `execution_log` as a doctype; a pytest import of the script needed a package `__init__`. No data errors, because no live data was read.

## (e) What remains for a full live run

Owner decisions and setup are in `issues/04-live-run-on-dev-host.md`. In short:
1. Where the live run executes. It must be a host that reaches `dxaipi` and the ERPNext instance. **This is the live-access decision.**
2. The agent-turn surface (`EVAL_AGENT_CMD`).
3. Whether `demo.qkeee.in` may be the sandbox, or a separate frozen site is needed. Set `EVAL_SANDBOX_HOSTS`.
4. Snapshot and reset command (`EVAL_SANDBOX_RESET_CMD`).
5. Provision the 4 requesters; seed the snapshot to match case `params`; add the `A-INT-09` fault hook.
6. Judge model for the 3 judge rows (issue 05).

After that: run `check_env_access.py`, then the starter set live. Stages 1 to 4 follow `build-sequence.md`.
