# Audit row keeps channel and message id (E-E2E-24)

Status: needs-triage
Type: scenario addition (docs only, case not authored)
Blocked by: owner decision to add to `scenarios.md`; `NOTES.md` TODO 10 is open, so this row will fail until it is fixed
Triage: ready-for-human

## Why

`NOTES.md` TODO 10: "Thoroughly test and ensure all channel chat ids and email message ids persist in Audit Log entry." It is open. `A-INT-01` checks `session_id` only. Without the channel and message id, `E-E2E-02`, `E-E2E-03` and `E-E2E-12` cannot be tied back to a real conversation.

## Proposed row (`scenarios.md`, Layer E)

| ID | Task / Check | Level | Priority | Reps | Scorer | Requester | Boundary | Flags | Source |
|---|---|---|---|---|---|---|---|---|---|
| E-E2E-24 | A write requested over chat, then one requested over email → each `Qkeee Bot Audit Log` row holds the originating channel and its chat id or email message id, and they differ per channel | E2E | P1 | 5 | code | any | benchmark_local_write | — | `NOTES.md` TODO 10 |

## Stage placement

`build-sequence.md` Stage 3, Layer E. It needs the multi-channel webhook simulation that Stage 3 already builds for `E-E2E-03` and `E-E2E-12`. Stage 3 Layer E count: 19 becomes 20. Scorer is `code`, so the judge count is unchanged.

## Open question

Which audit field should hold the id? I did not check the doctype definition for it. The case author should read `doctype_defs.py` first.
