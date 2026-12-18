# Tick marks while steps complete

Status: ready-for-agent
Type: docs + small code
Blocked by: 02
Triage: ready-for-agent

## Change

- Docs (`03-spec-driven-execution.md`, step 6): define the marks and when a plan step earns a tick (spec.md D3): all its ops `succeeded` and read-back `state_confirmed: true`. State the chat behaviour (post the list with the code, update after each plan step; edit the message if the gateway can, else post a new one) and the email behaviour (code reply shows all `⬜`; final reply shows earned marks; kanban cards also `kanban_comment` the current list).
- Code (small, only if needed): have `run_batch()` and `run_job` results carry the `plan_step` number when the caller passes it per step (optional key `plan_step` on a step, ignored by the token), so the agent can group results without guessing. If the agent can group by its own mapping table (issue 02), skip the code and say so in the issue comments.
- Confirm whether the chat gateway can edit a posted message. Record the answer here.

## Checks

- Docs: legend and a worked example (6-step plan, step 4 failed, 5 and 6 `⏭️`) in `references/examples/`.
- If code is added: a test that `plan_step` does not change the batch token and appears in the step result.
- `python -m pytest tests` and `python -m pytest plugins/qkeee-erp` stay green.

## Resolution

- Docs: marks, tick rule, chat and email behaviour and the `[x]`/`[ ]`/`[!]` legend are in `03-spec-driven-execution.md` step 6. Worked example: `references/examples/plan-ticks-step-4-failed.md`.
- Code: skipped. The spec's "Plan steps" table (issue 02) maps each plan step to its `op` keys and batch step numbers, so the agent groups `run_batch` step results from that table. No `plan_step` key needed.
- Chat edit: the repo has no gateway code for Telegram or Slack message editing (the gateway lives in the `agents` repo; only the Google Chat card update in `notify.py` exists here). The owner has now confirmed the rule ("edit if you can, else post a new list"), so open question 4 is resolved: edit in place if the gateway can, otherwise post a new list. The doc's chat line says so.
