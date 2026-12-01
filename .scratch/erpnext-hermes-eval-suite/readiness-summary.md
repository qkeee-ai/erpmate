# Readiness summary: erpnext-hermes eval suite

Date: 2026-12-01. Task t_7513e238.

**Verdict: the harness and the live-run package are ready and tested offline. The live run itself has not happened.** Nothing here was run against dev or demo ERPNext.

**Owner decisions (2026-12-01, issue 04):** the live run happens on `dxaipi`; the agent turn is a headless chat invocation (`hermes -p <profile> chat -q`); the sandbox is `https://demo.qkeee.in`.

**The one remaining infra ask:** a runner that can SSH to `dxaipi` and reach `demo.qkeee.in` over HTTP. The owner or operator provides it, or runs the package on `dxaipi` directly: `bash evals/scripts/run_live_on_dxaipi.sh evals/env.eval` (see `evals/LIVE-RUN.md`).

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

Decided by the owner: location (`dxaipi`), agent-turn surface (headless chat), sandbox (`demo.qkeee.in`). Built: `evals/env.eval.example`, `evals/scripts/agent_turn_headless.py`, `evals/scripts/verify_requesters.py`, `evals/scripts/run_live_on_dxaipi.sh`, `evals/LIVE-RUN.md`.

Still open:
1. A runner with SSH to `dxaipi` and HTTP to `demo.qkeee.in` (the infra ask above).
2. Fill `evals/env.eval`; provision the 4 requesters; keep the unknown identity out of ERPNext.
3. Confirm on the first run that `chat -q` honours `HERMES_SESSION_*` (audit rows carry the eval session id). `chat -q` gives no tool trace; see the runbook.
4. Seed or choose demo data to match case `params`; add the `A-INT-09` fault hook.
5. Agree whether a snapshot restore may touch the shared demo site.
6. Judge model for the 3 judge rows (issue 05).

Stages 1 to 4 follow `build-sequence.md`.
