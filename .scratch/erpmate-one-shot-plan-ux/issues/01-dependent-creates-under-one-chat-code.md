# Dependent creates under one chat code

Status: ready-for-agent
Type: code
Blocked by: none
Triage: ready-for-agent

## Problem

`_batch_requests()` in `plugins/qkeee-erp/qkeee_erp/core/operations.py` allows `expected_modified: {"from_step": k}` only for submit, cancel and delete on the same record. A later create cannot use the name an earlier create got. So a Supplier, Item, Purchase Order plan needs three batches and three codes in chat.

## Change

Allow `<FROM_STEP_N>` (N is an earlier step in the same batch) in any string field of a later step's `args`, at any depth. Render keeps it literal. The batch token already hashes each step's prepared request, so the approved text is bound. `run_batch(batch_token=...)` replaces it with the `name` from step N's result before it prepares step i. If step N did not succeed or has no name, refuse that step with the existing unresolved-placeholder error and mark it `not_attempted` (job path: `parked`, unchanged).

Reuse `_resolve_from_batch()` and `_FROM_BATCH_RE` style. Do not add a second resolver. N must be less than i, same rule as `from_step`.

## Checks

- A new test: a batch of create A, create B with `<FROM_STEP_1>` in a Link field, one code, runs in order; B receives A's name.
- A test: N is not earlier than i is refused at render.
- A test: step 1 fails, step 2 is `not_attempted`, nothing is sent with a literal placeholder.
- A test: changing the placeholder text after render fails the token check.
- `python -m pytest plugins/qkeee-erp` and `python -m pytest tests` stay green.
- `tool-cookbook.md` batch section updated in the same commit (the one place that documents `<FROM_STEP_N>`).

## Out of scope

Job path behaviour. Cross-batch references (already done by `<FROM_BATCH_N_STEP_M>`).
