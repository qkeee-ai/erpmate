# Closing summary message

Status: ready-for-agent
Type: docs
Blocked by: 02, 04
Triage: ready-for-agent

## Change

Edit step 7 (Close out) and step 8 of `03-spec-driven-execution.md`:

- The closing reply, in the request's own channel and thread, lists all 5 to 8 steps with marks and one result line each, then warnings, parked or failed steps, follow-ups (Outcome shape, spec.md D4). It needs no code and no "yes".
- Step 8 stays as an optional summary email with its own gate. Reword its start so it no longer says the step-7 reply must end by asking permission: the reply may offer the email in one line.
- Email-driven task: the closing reply is the summary, sent in-thread to the original To and Cc list (the Cc fix in PR #29 already preserves this).

## Checks

- Worked example in `references/examples/` shows the closing message for a three-document plan.
- `python -m pytest tests` and `python -m pytest plugins/qkeee-erp` stay green.
