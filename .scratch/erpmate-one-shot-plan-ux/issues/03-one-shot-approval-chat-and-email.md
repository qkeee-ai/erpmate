# One-shot approval in the procedure, chat and email

Status: ready-for-agent
Type: docs
Blocked by: 01, 02
Triage: ready-for-agent

## Change

Edit `03-spec-driven-execution.md`, step 4 and the job-email carve-out, plus the matching lines in `00-conventions.md` and `SKILL.md` if they restate the gate:

- Chat/prompt: render the whole plan (one `erp_execute_write` batch; dependent creates use `<FROM_STEP_N>` from issue 01). One message carries the plan steps, the rendered requests and the one code. The user's reply with the code is the approval. Remove "single-record" from the sentence that allows digest and code together. Write `Approval: approved <date> (with confirmation code)` in the spec header.
- Chat: when a plan needs more than one batch anyway (more than 25 operations, or a step that must wait for a human fact), say so in the plan and give the reason. This is the exception.
- Email: a plan with gated writes uses the job path, not turn by turn execution. One `notify.job_approval_request` email holds the plan steps and the one code. The requester's reply is the approval. The email is the approval-seeking action (existing carve-out), now stated for plain email tasks.
- Execution does not ask again. Only a deviation (changed approved value) asks again.
- Add a short "one code per plan" rule to the Report-back items if they list codes.

## Checks

- `rg -n "single-record" skills/qkeee-erp` shows no leftover line that limits digest-plus-code to one record.
- `python -m pytest tests` and `python -m pytest plugins/qkeee-erp` stay green.
