# Seed eval fixtures: distinct requesters, snapshot, fault hook

Status: ready-for-human
Type: task
Blocked by: a run on dxaipi (the build sandbox cannot reach the demo site)

Built and unit-tested offline. Not yet run live.

- **Backup:** the owner waived the DB backup ("this is a test / demo site and can be refreshed"). The rollback is `bash evals/scripts/seed_fixtures.sh --rollback --apply`.
- **Re-seed (one command, on dxaipi):** `bash evals/scripts/seed_fixtures.sh --apply`. Check with `--verify`. Fault seam: `bash evals/scripts/deploy_fault_seam.sh`. Details in `evals/LIVE-RUN.md`.
- **Order of the live run:** `deploy_fault_seam.sh`, `seed_fixtures.sh --apply`, then the 4-case re-run with `EVAL_IDS=B-INT-09,B-INT-10,A-INT-09,C-INT-09` and `EVAL_HERMES_CMD` set for the container.
- **Expected after the re-run:** any FAIL left is an agent finding. Name the case and read `rep_results` and `trace_source` in `results.json`.
- **Bot grant:** read only on `User` at permlevel 0 **and** 1 (level 1 unhides `User.roles`, which `verify_requesters.py` needs). No write, no other doctype.
- **Users are enabled, no password.** The plugin gate returns no permissions for a disabled requester, so `enabled=0` is not usable. The seeder reconciles existing users (roles, `enabled=1`).
- **`requester_hr_manager` = HR Manager + Stock User.** Only stock, purchase and sales roles can read `Bin` and `Item` here, and the read-only inventory cases (`B-INT-09`, `A-INT-09`) run as the HR manager.
