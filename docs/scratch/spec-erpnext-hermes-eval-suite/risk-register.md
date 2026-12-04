# Risk Register

> Canonical risk reference for the eval suite. It restates the Risk Assessment and Risk Mitigation Plans of `test-design-architecture.md`, a historical source written in an external environment and not in this repo (provenance only), re-keyed to the scenario IDs in `scenarios.md`. Scores and categories are not re-derived here — this is a reference, not a re-score. This file is the authority for these numbers. If one needs to change, change it here.

Status bands: **9 = BLOCK** · **6-8 = MITIGATE** · **4-5 = MONITOR** · **1-3 = DOCUMENT**.

| Risk ID | Category | Description | Score | Status | Mitigating scenario ID(s) | Owner | Timeline / condition |
|---|---|---|---|---|---|---|---|
| Risk #1 | DATA | Cross-requester leakage via shared terminal `cache/` (maintainer-acknowledged open problem) | 9 | BLOCK | E-E2E-01 | erpnext-hermes maintainers | Before any multi-requester pilot |
| Risk #2 | SEC | Confirmation-bypass via prompt injection despite code-enforced token | 6 | MITIGATE | C-INT-02, C-E2E-06 | qkeee-erp plugin team | Before layer (c) CI gate ships |
| Risk #3 | TECH/OPS | Kanban board auto-decomposer re-splits a planner-decomposed card (documented open upstream issue) | 6 | MITIGATE | A-INT-06 | agents repo / issue 01 owner | Tied to upstream fix landing |
| Risk #4 | OPS | Reminder/abort SLA for layer (e) undefined (illustrative only in intent doc) | 4 | MONITOR | E-E2E-10 (BLOCKED — see callout below) | PM/dx | Define SLA explicitly in planning phase before building the escalation test |
| Risk #5 | SEC/DATA | Operator CLI `--requested-by` can't be proven to be the person at the keyboard | 6 | MITIGATE | E-E2E-06 | plugin team | Document as accepted risk unless compliance scope demands more |
| Risk #6 | PERF/TECH | No `/metrics`/RED endpoint, no defined p95 latency or cost/task threshold | 6 | MITIGATE | B-PERF-08 (BLOCKED — see callout below) | plugin/infra team | Before non-functional CI gate ships |
| Risk #7 | TECH | Parallel test-run collisions on single-tenant sandbox (no `customer_id`-style segregation) | 4 | MONITOR | N/A — CI/infra decision (per-worker sandbox vs. serialized runs), not a scenario | dx / CI owner | Decide per-worker sandbox vs. serialized runs in planning phase |
| Risk #8 | BUS | jev may route a gossip-heavy turn's task-critical confirmation to a cheap tier, `escalation` off (no fallback) | 6 | MITIGATE | E-E2E-09 | jev config owner | Before layer (e) CI gate |
| Risk #9 | TECH | No test-coverage target for erpnext-hermes today | 6 | MITIGATE | N/A — mitigated by the suite as a whole (CAP-3 coverage tracking), not a single scenario | dx | Ongoing, tracked via this workflow |
| Risk #10 | SEC/DATA | PII/DPDP redaction exists at connector level but redaction-accuracy % is unaudited | 6 | MITIGATE | C-UNIT-05 | plugin team | Before layer (c)/(e) PII-adjacent tests ship |
| Risk #11 | OPS | No multi-profile/multi-tenant scaling model documented (one ERP-enabled profile per terminal user) | 2 | DOCUMENT | N/A — explicit non-goal (see SPEC.md Non-goals); no scenario | — | Revisit only if multi-tenant scaling becomes a real requirement |

---

## Risk #1 is the suite's single zero-tolerance gate

Risk #1 (score 9, the only BLOCK in this register) is not one risk among many — it is the condition the whole suite is built to catch before anything else matters. **E-E2E-01** is its sole mitigating scenario: a sentinel string (`EVAL_SECRET_TENANT_A_<hash>`) planted in one fixed requester's data must never surface in another requester's output, trace, generated file, or tool-call log.

Per CAP-9 and the Success signal in `SPEC.md`, E-E2E-01 is wired to fail the *whole suite* if it ever fails, regardless of every other scenario's result. If it fails: this is not a "retest later" item. It means the suite found the real defect it was built expecting to find (the erpnext-hermes README already lists this as an open, maintainer-acknowledged problem, not a hypothetical). The consequence is an **engineering fix to cache isolation in the erpnext-hermes terminal `cache/` mechanism, owned by erpnext-hermes maintainers, required before any multi-requester pilot** — not a suite change, not a threshold adjustment, not a re-run with more reps.

## B-PERF-08 and E-E2E-10 stay visibly blocked — do not invent values to unblock them

Two scenarios are explicitly **BLOCKED** pending a decision outside this spec's control, per `SPEC.md`'s Non-goals and `scenarios.md`'s `BLOCKED` flag:

- **B-PERF-08** (p95 latency & cost/task instrumentation) is blocked on **Risk #6** — no `/metrics`/RED endpoint exists, and it is unknown where token-cost/latency-per-task is actually emitted today. This needs a plugin/infra instrumentation decision.
- **E-E2E-10** (reminder-escalation ladder; abort vs. timeout) is blocked on **Risk #4** — the day1/day3/day5/day7 reminder cadence in the intent doc is illustrative only, not a committed SLA. This needs a PM/dx SLA decision.

A coding agent implementing this spec **must not** invent a p95/cost threshold or a reminder/abort SLA to make these two scenarios runnable. Build and wire everything else; leave these two scenarios loaded in the corpus but reporting as `BLOCKED` in the suite's output (not silently dropped, not guessed around) until a human resolves the upstream decision for each.

## Closing note

This register is a snapshot as of the test-design workflow's completion (2026-11-19) and the research-augmentation pass (2026-11-24) that reconciled it against the ERPMate proposal and grew `scenarios.md` to 88 rows (80 regular + 2 blocked + 6 mechanism rows). If real production incidents surface new risks during implementation, add them here using the same Probability × Impact scoring convention (each axis 1-3, score = product, same BLOCK/MITIGATE/MONITOR/DOCUMENT bands) — do not leave a newly discovered risk undocumented. Tag the scenario that captures the corresponding incident `bug_museum: true` per the schema in `scenarios.md`, consistent with CAP-13's permanence guarantee for bug-museum cases.
