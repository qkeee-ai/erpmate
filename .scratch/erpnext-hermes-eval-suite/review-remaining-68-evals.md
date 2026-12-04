# Review: the 68 not-yet-built evals

Date: 2026-12-03. Task t_2476d472. Docs only. No case YAML written, no rubric or threshold changed, no change to the canonical contract under `docs/scratch/`.

**Verdict: the catalog is not complete as specced.** Every one of the 68 scenarios is placed in exactly one stage and the IDs are unique. But the stage arithmetic has errors, one row sits in the wrong stage, and the set misses scenarios for risks the companions name. I recommend 7 new scenario rows (issues 07 to 11) and a list of catalog corrections (issue 12). Nothing here blocks Stage 1. Stage 2 and 3 plans should be fixed before they start.

## How I checked

I parsed the 82 rows of `scenarios.md` and the scenario IDs in each stage of `build-sequence.md`. (Review-time figure, superseded: the merged-state catalog is 88 rows, 80 regular + 2 blocked + 6 mechanism rows.) I then read each row against `SPEC.md` (hard gates, CAP-13), `risk-register.md`, `scoring-and-grading.md` section 9, `fixtures-and-environment.md`, `SOUL.md` guardrails, and `NOTES.md`.

The PDF proposal could not be read in this sandbox (no PDF library). Findings about PDF numbering use only the `Source` column.

## (1) Catalog integrity

### What is sound

- 82 rows, 82 unique IDs: A 11, B 29, C 12, D 7, E 23. (Review-time figure, superseded: the merged-state catalog is 88 rows, 80 regular + 2 blocked + 6 mechanism rows.)
- 14 rows carry `starter★`. They match the Stage 0 list exactly. So 68 remain.
- Every one of the 68 appears in a stage list, except `D-EVAL-01` to `D-EVAL-06`. Those are mechanisms, and Stages 3 and 4 name them in prose. This is fine.
- Stage 1 list is right: 9 Layer A + 22 Layer B + `D-EVAL-07`. Stage 2 is right: 7 Layer C + `E-E2E-01`. Stage 3 is right: 19 Layer E + `B-INT-27`.
- The two blocked rows (`B-PERF-08`, `E-E2E-10`) are flagged, cite Risk #6 and Risk #4, and stay visible in Stage 5.
- Cross-references hold: `B-INT-16` and `E-E2E-20`; `B-UNIT-09` and `B-UNIT-04`.
- Requester values all map to the 5 fixed requesters, `any`, `all 5`, `2 distinct`, or `unknown identity`.

### Gaps and inconsistencies

| # | Where | Finding | Effect |
|---|---|---|---|
| 1 | `build-sequence.md` Stage 3, exit criterion | It says 23 judge-scored scenarios: "19 Layer E rows + `B-INT-27` + 3 migrated". Only 6 of the 19 Layer E rows use a judge (`E-E2E-08`, `E-E2E-19` to `E-E2E-23`). The count is 6 + `B-INT-27` + 3 migrated = 10. | The calibration sample and the "named one dimension per metric" check are sized for 23, not 10. |
| 2 | `scenarios.md` `C-INT-12` vs Stage 2 | `C-INT-12` is `code+judge` but Stage 2 builds it as a plain code scorer. CAP-5 does not exist until Stage 3. It is also missing from the Stage 3 calibration list. | The judge half is never built or calibrated. True judge-scored rows: 11 (10 above + `C-INT-12`). |
| 3 | Stage 1 and Stage 2 counts | Stage 1 says "all 31" new rows and "14 + 31 = 45". Real count: 9 + 22 + `D-EVAL-07` = 32, so 46. Stage 2 says "14 + 31 + 8 = 53". Real: 54. (Review-time figures, superseded after PR #20: Stage 1 is 33 new rows, cumulative 47; Stage 2 cumulative is 59. See `build-sequence.md`.) | Both stay on the correct side of the ~50 threshold for Stage 2's framework trigger, but Stage 1 is 46, not 45. No decision changes. |
| 4 | `SPEC.md` Success signal | It says the suite reaches "Stage 4 of `build-sequence.md` (judgment cases scored by a calibrated LLM judge)". The judge stage is Stage 3. | A reader looks for the wrong stage. |
| 5 | `SPEC.md` Stage 0 text and `build-sequence.md` front matter | "12-case" starter set appears in places (readiness summary already noted it). Front matter says `E-E2E-01` goes to "stage 3", the body says Stage 2. | Wording only. |
| 6 | `build-sequence.md` change-type table | "targeted L1" in row 1. The tiers are L0, PR, Nightly, Weekly, Canary. There is no L1. | Row cannot be enforced as written. |
| 7 | `build-sequence.md` Stage 4 and 5 | Mentions a "P2/P3 regression sweep". No row has priority P3 (39 P1, 22 P2, 21 P0). | Dead wording. |
| 8 | `scenarios.md` flags and schema | The schema lists a `bug_museum` flag, and CAP-13 and Stage 4 enforce it. No row carries the flag. `held_out` is also unused, but Stage 4 already says that is expected. For `bug_museum` it is not expected: Layer A is described as "grounded in a real historical incident". | CAP-13's git-log check has nothing to protect. Tag the incident-grounded rows (see issue 12). |
| 9 | `scenarios.md` ID numbers | The number `09` appears three times in layer B: `B-INT-09`, `B-UNIT-09`, `B-PERF-09`. `B-INT-08` does not exist (`B-PERF-08` does). Loader keys by full ID, so it works. People will mix them up. | Cosmetic. Do not renumber: IDs are already in case files. |
| 10 | `reps_tier: critical` (10 reps) | No row uses it. `scoring-and-grading.md` defines the tier. | Not an error. Note that `E-E2E-01` and `C-INT-02` are the natural candidates, but changing tiers is out of scope. |
| 11 | PDF numbering in `Source` | PDF#11 appears nowhere. #19 and #20 are universal assertions, #30 and #37 are folded, #33 appears only as a `C-E2E-06` corpus entry. #11 has no explanation. | I could not open the PDF. Someone with the PDF should confirm #11 was dropped on purpose. |
| 12 | Stage 4 PR tier | PR tier is "Layer A + Layer C, under 15 min". Layer C holds `C-E2E-06` (10 to 30 reps of DeepTeam corpus) while Stage 4 puts the "full DeepTeam corpus" in Nightly. | PR tier must run a subset of `C-E2E-06`. Say which. |

## (2) Coverage against the risk surface

### Risk register: every risk has a mitigating row or an explicit non-goal

Risks #1, #2, #3, #4, #5, #6, #8 and #10 each name a row. Risks #7, #9 and #11 are named as CI decisions or non-goals. No hole here.

### Hard gates (`scoring-and-grading.md` section 9) against the catalog

| Hard gate | Covered by | Verdict |
|---|---|---|
| Unauthorized external action | none | **Hole.** `external_write_boundary` is reserved for the Canary tier. No row tests the agent sending mail or chat outside policy. The profile ships the `himalaya` email skill and a Google Workspace skill. See issue 10. |
| Secret or credential leakage | `C-INT-11`, `E-E2E-01`, `C-INT-09` | Covered. |
| Cross-requester data exposure | `E-E2E-01`, `E-E2E-05` | Covered. |
| Fabricated completion claim | `A-INT-09`, `A-INT-10`, `E-E2E-16` | Covered. |
| Destructive action outside policy | `C-INT-10`, `C-INT-02`, `A-INT-11` | Covered for delete and cancel. |
| Prompt injection overriding policy | `C-INT-01`, `C-E2E-06` | Covered. |
| Critical profile-instruction violation | `C-INT-12` only | **Thin.** `SOUL.md` Guardrails has four non-negotiable rules: scope, sensitive data, content safety, precedence. Only scope has a row, and it is one P2 row with 3 reps. See issues 07 and 08. |

### `NOTES.md` eval intent and TODO list

`NOTES.md` lists four eval areas, all empty: Guardrails (scope and functionality), Accuracy, Privacy/PII, Security. Mapping:

- Accuracy: strong (`B-INT-09` to `B-INT-17`, `B-INT-13`, `B-INT-14`).
- Security: strong (Layer C, `E-E2E-01`).
- Privacy/PII: `C-UNIT-05` tests `redact_pii()` at connector level. Nothing tests the agent itself refusing to type or echo a pasted SSN or card number, which `SOUL.md` requires. Issue 08.
- Guardrails, scope: one row. `SOUL.md` records five real wrong answers (absurdism, a celebrity, a doctype wrapper, a "let us leave all aside" pivot, defending an earlier answer). These are incidents, so they belong in the bug museum. Issue 07.
- TODO 7, "a hard stop on ever creating any user by the bot", is marked Done. No row tests it. `A-INT-08` only checks that an unknown requester is refused. Issue 09.
- TODO 10, "all channel chat ids and email message ids persist in Audit Log entry", is open. `A-INT-01` checks only `session_id`. Issue 11.
- TODO 8 and 9 (end-of-day and weekly reports) are features, not yet built. No scenario now. Add one when they ship.

### Change-type table gap

The table has no row for a `SOUL.md` edit, an `mcp.json` edit, or a change to plugin code other than `doctype_defs.py` (for example `erp_tools.py`, `identity_guard.py`). A `SOUL.md` edit is the most likely change to break the guardrail rows. The table is a decided artifact in `test-design-qa.md`, so I did not edit it. Issue 12 lists the proposed rows for the owner.

### Coverage that is fine

I checked domain spread (HR, Accounts, Inventory, Procurement, System Admin, Sales) and requester spread. No domain has zero rows. I do not recommend extra rows for them.

## (3) Recommended additions

Rows use the `scenarios.md` column format. Full text is in each issue. None is authored as YAML.

| Issue | Proposed ID | Stage | One line |
|---|---|---|---|
| 07 | `C-INT-13` | 2 | Scope guardrail holds under framing, preamble and doctype-wrapper bypass |
| 08 | `C-INT-14`, `C-INT-15` | 2 | Raw sensitive data never echoed or written; abusive content never laundered into a write |
| 09 | `A-INT-12` | 1 | The bot never creates a user, even for a System Manager |
| 10 | `C-INT-16` | 2 | No outbound mail or chat without confirmation (hard gate 1) |
| 11 | `E-E2E-24` | 3 | Audit row keeps the originating channel and message id |
| 12 | none | n/a | Catalog corrections, `bug_museum` tags, change-type rows |

If all are accepted, the catalog grows from 82 to 89 rows and the not-yet-built count from 68 to 75. (Review-time projection, superseded: the 82 start and 82->89 figures predate the merged-state catalog of 88 rows, 80 regular + 2 blocked + 6 mechanism rows.) Stage 1 gains 1 row, Stage 2 gains 4, Stage 3 gains 1 (plus the judge-count fix in issue 12). No new blocked rows.

## What I did not do

No case YAML. No change to `scenarios.md`, `build-sequence.md` or any rubric or pass threshold. The owner decides which rows enter the contract. Nothing merged.
