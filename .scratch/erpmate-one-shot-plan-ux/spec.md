# erpmate UX: one plan, one confirmation code, step ticks, closing summary

Status: planned (2026-12-17). No code written. Issues 01 to 05 are ready for an agent except where marked.
Raised by: the owner, task t_1365dc01
Repo: `erpmate`

## Owner request (verbatim)

For erpmate plugin and skills, would like to make some user experience enhancements:
a) For a given task via prompt or email, figure out a plan and seek confirmation code only once for overall plan even if it entails creating or updating multiple documents.
b) Prepare a final plan with 5-8 steps and show user tick marks as every step get completed.
c) On final completion show a summary message with all steps summarised.

## What exists today (verified in code and docs)

| Piece | Where | What it does |
|---|---|---|
| Two-step write | `core/confirm_token.py`, `operation_token()` in `core/operations.py` | Render returns the exact request, a token and a 6-character code. Execute needs the user's own reply with the code. |
| Batch, one code | `prepare_batch()`, `run_batch(batch_token=...)` (ADR 0007) | Up to `MAX_BATCH_STEPS = 25` ordered steps, one token, one code. Stops at the first failure. Result has per-step `succeeded`, `failed`, `not_attempted`. |
| Batch limit | `_batch_requests()`, `_from_step()` | `from_step` only points a submit, cancel or delete at an earlier step on the same record. A later create cannot use the name an earlier create gets. The procedure says: end the batch there and render the next one. **That is the main source of a second and third code.** |
| Job, one code | `prepare_job()`, `job_token()`, `run_batch(job_id=..., job_batch_index=...)` (ADR 0008/0010) | One token and one code over many batches. `<FROM_BATCH_N_STEP_M>` carries names across batches. Approved by an email reply (`notify.job_approval_request`, `verify_job_reply()`), consumed by a headless kanban worker. 24-hour window. |
| Plan and intake | `references/03-spec-driven-execution.md` | Spec file, digest, approval (step 4), execute (6), close-out (7), summary email (8). A single-record write may carry the spec digest and the code in one message. Any other plan waits for a separate "yes" first. |
| Summary email | `notify.summary_email`, procedure step 8 | Sent only after a separate user "yes" in a later turn. Needs its own token (`POLICY_TOKEN`). |
| Request tracking | `core/request_registry.py`, `core/request_report.py` | Tracks one ask across email and chat. Does not carry plan or step progress. |

## Where the owner's three wishes fail today

1. **More than one code per plan.** Three causes:
   - Chat: dependent creates (a Supplier, then an Item, then a Purchase Order that links both) cannot share one batch. Each batch gets its own code.
   - Chat: the spec digest needs its own "yes" before the code is shown, except for a single record.
   - Email: the job path has one code, but the procedure sends it only for kanban cards. A plain email task is handled turn by turn.
2. **No fixed plan shape.** The spec template has no step count rule. Plans can be one line or 25 lines. There is no stable list to tick.
3. **No ticks.** A batch result is one table at the end. Nothing is shown as steps complete.
4. **Summary is a second gated action.** The summary email needs a later "yes" and a second token. The close-out reply has no required "all steps" list.

## Design

### D1. One plan, one code

The planner builds one plan for the whole task. It renders every write in it as **one approval unit** and shows **one code**. The plan digest and the code go in the same message. The user's reply with the code is the only approval. This replaces the separate "yes" in step 4 for every plan, not only single-record ones.

Chat/prompt surface needs a way to cover dependent creates with one code. Options, in the order I recommend:

- **A (recommended). Let one chat batch carry creates that link to earlier creates.** Allow the `<FROM_STEP_N>` placeholder (already named in `run_batch` docs and `tool-cookbook.md`) in any field of a later step, not only in `name`/`expected_modified` of a finalizing step. Render stores the placeholder literally (as the job path does today). Execute resolves it from the earlier step's result. The token covers the placeholder text, so the plan cannot change after approval. This is the `_resolve_from_batch()` idea inside one batch. It is a small code change in `core/operations.py` plus tests.
- **B. Use the job path in chat.** Let the chat reply with the code approve a job (as `verify_job_reply()` does for email). More code, and it mixes two approval models (ADR 0010 says one or the other).
- **C. No code change.** Keep separate batches and ask the user to approve several codes. Fails criterion 2. Not acceptable.

Email surface: use the existing job path. The plan digest, the job code and the approval go in the one `notify.job_approval_request` email. The requester replies with the code. The 03 carve-out for the job email already says this email is the approval-seeking action; this work makes it the default for an email-driven plan that has gated writes, not only for kanban cards.

### D2. Fixed plan shape: 5 to 9 steps

There are two plans. The internal execution plan is as detailed and thorough as the work needs; it has no step cap. The plan shown to the user for progress and status tracking is a summary of it: **5 to 9 steps, never more**. The rest of this section is about the user-facing reporting plan. A step is a milestone, not one API call. One step may hold several writes (for example "Create supplier, item and price list"). Fixed skeleton, merge or split to fit:

1. Understand the request and confirm scope
2. Check the environment (preflight, existing records)
3. Present the plan and get the one confirmation code
4. to n-2. The work, grouped by document or purpose (one to four steps)
5. n-1. Read back and verify the records
6. n. Summarise and close out

Rules: the range is 5 to 9 and the upper bound of 9 is enforced. The skeleton normally yields 6 to 9 steps, so 5 is not a real floor. Fewer than 5 means merge nothing and add the verify and summary steps. More than 9 means group the work steps. A plan that cannot fit in 9 steps is too large for one task: split it into tasks and say so. Every plan step lists which operations (`op` keys) and which batch steps it holds. This mapping is part of the persisted spec, so the ticks can be computed from `run_batch` step results.

A read-only, single-turn request still gets a direct answer (the floor in 03 does not change).

### D3. Tick marks

A plan step gets a tick (`✅`) when **all its operations have `succeeded` and read-back passed**. Other marks: `⏳` running, `⬜` not started, `❌` failed (with the error), `⚠️` parked (job path), `⏭️` not attempted. These map one to one onto the existing `run_batch` statuses plus the read-back flag `state_confirmed`. No new status is invented.

- Chat/prompt: the agent posts the checklist when it asks for the code (all `⬜`), then re-posts it as each plan step completes. One chat message per step group at most. If the platform can edit a message, edit it. If not, post the new list.
- Email: a reply can only be sent once per turn. The reply with the code shows the plan (all `⬜`). The final reply shows the list with the ticks that were earned. For a kanban job, each card also posts a `kanban_comment` with the current list, so the board shows progress between email messages.
- A failure stops the list at that step. Later steps show `⏭️`. The reply says what was not done and what the user must decide. A re-render needs a new code for the changed part only if the plan changed (existing rule: any change to an approved value is a deviation).

### D4. Closing summary

Final message, always in the same channel and thread as the request:

- the 5 to 9 steps, each with its mark and one line of result (record doctype, name, action, docstatus);
- warnings first, parked or failed steps named, follow-ups last (this is the existing Outcome shape in 03 step 7 and `00-conventions.md` Report-back items 1 to 4);
- no second code, no second "yes".

The summary **message** is the closing reply itself. It is not gated. The existing `notify.summary_email` stays as an optional extra for a chat task, with its existing gate. It is not part of the one-shot flow and is out of scope here. Reason: the email needs a token over records that exist only after the work, so it cannot sit inside the one plan code. Keeping it separate and optional costs nothing and changes no gate.

### D5. What does not change

- Token, TTL, RBAC, audit-log and read-back rules. The code is still the user's own reply. The agent never writes it.
- Autonomous mode (no approval gate; header mark) keeps its rule. It still produces the 5 to 9 step list and the summary.
- A change to an approved value mid-run is still a deviation and needs a new confirmation.
- `MAX_BATCH_STEPS = 25` stays. The 5 to 9 limit is on plan steps shown to the user, not on operations.

## Breakdown

| Issue | Title | Type | Blocked by | Status |
|---|---|---|---|---|
| 01 | Dependent creates under one chat code (`<FROM_STEP_N>` in batch) | code | none | ready-for-agent |
| 02 | Plan shape: 5-9 steps in the spec template | docs | none | ready-for-agent |
| 03 | One-shot approval in the procedure, chat and email | docs | 01, 02 | ready-for-agent |
| 04 | Tick marks while steps complete | docs + small code | 02 | ready-for-agent |
| 05 | Closing summary message | docs | 02, 04 | ready-for-agent |
| 06 | Tests and eval cases for the one-shot flow | tests | 01 to 05 | ready-for-agent |

Order: 02 and 01 in parallel, then 03, 04, 05, then 06.

## Open questions for the owner

These do not block the docs issues. Each has a default; the agent uses it unless the owner says otherwise.

1. **Resolved (accepted default, A).** Option A for D1 (code change in one batch). Already merged as issue 01 / PR #31. Default: A. If the owner prefers no code change, the dependent-create case stays at more than one code and criterion 2 is only met for plans without dependent creates.
2. **Resolved (accepted default).** Tick glyphs: `✅ ⏳ ⬜ ❌ ⚠️ ⏭️`. Default: as listed. Email clients that strip emoji: use `[x]`, `[ ]`, `[!]`. Default: emoji first, `[x]` fallback line in the digest legend.
3. **Resolved (accepted default).** A task with more than 9 plan steps after grouping: split into several tasks and ask one code per task, not a wider cap.
4. **Resolved.** Can the chat platform edit a posted message (Telegram and Slack can; email cannot)? Owner: "edit if you can, else post a new list". Rule: edit in place if the gateway can, otherwise post a new list.

## Assumptions

- ADRs 0007, 0008, 0010 and 0011 live in the `agents` repo. They are cited here from the code docstrings and `03-spec-driven-execution.md`. This repo has no `docs/adr/` folder (CONTEXT.md names one, but it does not exist yet). The ADR text was not re-read.
- `docs/agents/issue-tracker.md` is not in this repo (CLAUDE.md points at it). The tracker convention is taken from `.scratch/erpnext-hermes-eval-suite/`.
- `_batch_requests()` rejects `from_step` outside finalizing actions. That is why dependent creates need issue 01. Not run live.
