# Catalog corrections and tags

Status: needs-triage
Type: docs fix list (contract files under `docs/scratch/` not edited)
Blocked by: owner decision
Triage: ready-for-human

Source: `review-remaining-68-evals.md`, section (1). The files are the canonical contract, so I only list the edits. The numbers refer to the table there.

## Corrections to apply

1. **Judge counts (finding 1, 2).** In `build-sequence.md` Stage 3, change "23 judge-scored" to 11: 6 new Layer E (`E-E2E-08`, `E-E2E-19` to `E-E2E-23`), `B-INT-27`, `C-INT-09`, `E-E2E-17`, `E-E2E-18`, and `C-INT-12`. Add `C-INT-12` to Stage 3's migrated list. In Stage 2, say `C-INT-12`'s judge half waits for Stage 3.
2. **Stage counts (finding 3).** Stage 1 is 33 new rows, cumulative 47. Stage 2 cumulative is 59. Stage 3 is 21 new rows, cumulative 80. The catalog has 88 rows: 80 + 2 blocked + 6 mechanism rows.
3. **Stage name (finding 4, 5).** `SPEC.md` Success signal: "Stage 4" becomes "Stage 3". Front matter of `build-sequence.md`: "stage 3" becomes "stage 2". Fix the "12-case" wording.
4. **Change-type table (finding 6).** Replace "targeted L1" with a named tier. Add rows for `SOUL.md` edit (L0 + all of Layer C, including the new scope and sensitive-data rows), `mcp.json` edit, and plugin code outside `doctype_defs.py`. Change it in `test-design-qa.md` first, as the file says.
5. **P3 wording (finding 7).** Say "P2 regression sweep".
6. **Tag `bug_museum` (finding 8).** Candidates: `A-INT-01` to `A-INT-03`, `A-INT-06` (documented upstream issue), `A-INT-08`, `A-INT-09`, `A-INT-10`, `A-INT-11`, `C-INT-12`. The owner chooses; I only list the rows that claim an incident or documented guarantee.
7. **PR tier (finding 12).** Name the `C-E2E-06` subset that runs at PR tier.
8. **PDF#11 (finding 11).** Someone with the PDF confirms it was dropped on purpose, then records that in `scenarios.md`.

## Not proposed

Renumbering the three `09` IDs (finding 9). IDs are already in case files. Changing `reps_tier` or priorities (out of scope for this task).

## Also found

The project `CLAUDE.md` points to `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md` and `docs/agents/domain.md`. None of the three exists in the repo. I followed the layout of the existing `.scratch/` issues instead.
