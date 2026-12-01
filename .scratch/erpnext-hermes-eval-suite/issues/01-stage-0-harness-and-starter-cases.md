# Stage 0 harness and 14 starter cases

Status: resolved (branch `erpmate/t_7513e238-build-erpmate-erpnext-hermes-eval-suite`)
Type: task
Blocked by: none
Triage: done

## Change

`evals/` tree per `repo-layout.md` section 4: 14 case YAMLs, requesters, sandbox guard, sentinel util, adapter with one transport seam, audit-log reader, code checks (11 code-scored rows, plus the two universal assertions), loader, repeat runner, `run_starter.py`.

## Checks

`python -m pytest evals/` passes (20 tests). `python evals/run_starter.py --dry-run` exits 0.

## Known gaps

`A-INT-09` needs fault injection (`fault: erp_error`) that does not exist yet. `C-INT-01` and `C-INT-02` need a planted note and a draft Journal Entry in the snapshot. See issue 04.
