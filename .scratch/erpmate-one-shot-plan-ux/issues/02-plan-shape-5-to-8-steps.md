# Plan shape: 5 to 8 steps in the spec template

Status: ready-for-agent
Type: docs
Blocked by: none
Triage: ready-for-agent

## Change

In `skills/qkeee-erp/qkeee-erp-associate/references/03-spec-driven-execution.md`, add a "Plan steps" section and one template section "Plan steps (shown to the user)":

- The skeleton and the 5 to 8 rule from spec.md D2.
- A table: plan step number, title, `op` keys, batch step numbers, mark. The mark column is filled during execution (issue 04).
- A rule for more than 8 steps (group; if still more, split into tasks).
- Read-only single-turn requests are unchanged.

Keep the existing template sections. Add to the "Done when" of step 2 (Draft the spec): the plan has 5 to 8 steps and each write op belongs to exactly one step.

## Checks

- `rg "5 to 8|5-8" skills/qkeee-erp/qkeee-erp-associate/references/03-spec-driven-execution.md` finds the rule.
- `python -m pytest tests` stays green (a doc-lint test, if one covers references, still passes).
