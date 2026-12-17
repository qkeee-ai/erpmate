# Tool cookbook: worked `erp_*` calls

Copy-paste call shapes only. The calling rules (requester, audit
context, the confirmed-write flow, refusals) are in the plugin skill
`qkeee-erp:usage`; load it with `skill_view("qkeee-erp:usage")` before
the first write of a session. The mechanics behind each shape (query
cost, live metadata) are in `01-connectivity.md`. Latch this file only
once a call is about to run.

No tool takes a requester or a mode. `tag` is optional: omit it to use
the active Instance that `erp_discover` `health` reports.

## Read-only calls

**Copy these shapes, substitute values, do not build arguments from
memory.** These four cover most read-only lookups:

```
# Connectivity + auth check: run first, every session.
# Returns the active Instance's tag and base_url, and gaps[].
erp_discover(action="health")

# Filtered, field-scoped list query: the default shape for "fetch X
# where Y". filters is a list of [field, operator, value] triples;
# fields is a list of field names (01-connectivity.md, "Query cost":
# always scope fields).
erp_query(doctype="<DocType>",
          filters=[["supplier", "=", "<value>"], ["company", "=", "<value>"], ["docstatus", "=", 0]],
          fields=["name", "supplier", "company", "posting_date", "grand_total", "status"],
          limit=20, prompt_summary="<one line>")

# A count: ask for count_only; it returns one number, not the rows.
erp_query(doctype="Attendance", filters=[["company", "=", "<value>"]], count_only=True,
          prompt_summary="<one line>")

# Newest first: order_by takes one "<field> asc|desc", nothing else.
erp_query(doctype="Attendance", fields=["name", "attendance_date"],
          order_by="attendance_date desc", limit=5, prompt_summary="<one line>")

# One record with child tables (line items, etc.). Use only when the
# child-table data is needed (01-connectivity.md, "Query cost").
erp_get(doctype="<DocType>", name="<name>", prompt_summary="<one line>")

# A built-in query report
erp_report(report_name="Accounts Receivable", filters={"company": "<value>"},
           prompt_summary="<one line>")
```

`docstatus`: `0` = Draft, `1` = Submitted, `2` = Cancelled. Use it in
`filters` for any "draft"/"submitted"/"cancelled" phrasing rather than a
status-name guess.

## Write calls

Every write is a named **operation**, run through one pipeline:

1. mode
2. requester
3. allowlist
4. ownership
5. preconditions
6. confirmation token
7. RBAC
8. audit
9. send

`erp_execute_write` is the only write path. For the exact payload shape
and required fields, see the matching `domains/<slug>.md`; do not
freehand a payload from this cookbook alone.

```
# One operation: its arguments, whether it needs a confirmation, and a
# ready-to-edit worked example (`example_args`). Ask for the op you are
# about to render; the full list is long.
erp_execute_write(phase="list_ops", op="unscoped.generic")
# One domain's operations (key prefix)
erp_execute_write(phase="list_ops", domain="inventory")
```

Start every write from that operation's `example_args`: replace the
values, keep the keys. They are the same examples the test suite drives
through every gate, so they stay valid as the code changes.

**Which writes need a confirmation:**

- Every bespoke operation, such as `system_admin.disable_user` or
  `fixed_assets.scrap`.
- `submit`/`cancel`/`delete` on a domain's `<domain>.generic` operation.
- Every action on `unscoped.generic` and on `system_admin.generic`
  (it sends with the admin key).

`create`/`update` on any other `<domain>.generic` operation are drafts and
need no token. `list_ops` shows each operation's rule.

The spec rules for live facts, created names and what proves a write
are in `03-spec-driven-execution.md`, steps 2 and 6.

**Picking the operation:** for a plain doctype write, pass `op="auto"`.
Render resolves it from `args.doctype` to the domain's `<domain>.generic`
or to `unscoped.generic`, shows it as `resolved_op`, and the token binds
it. A bespoke operation (for example `fixed_assets.scrap`) still needs
its own key. The HR doctypes:

| Doctype | Operation |
|---|---|
| Employee, Employee Onboarding, Employee Separation, Job Offer, Leave Application | `hr_payroll.generic` |
| Every other HR doctype (Attendance, Leave Allocation, Salary Structure, Payroll Entry, Interview, Interview Type, Exit Interview, ...) | `unscoped.generic` |

### The confirmed write: render, show, execute

1. **Render.** The result has `request` (exactly what will be sent),
   `args` (pass back UNCHANGED), `confirmation_token`, `issued_at` and
   `confirmation_code`:

   ```
   erp_execute_write(phase="render", op="<op>", args={...},
                     prompt_summary="<one line>", latest_prompt="<the user's message>")
   ```

2. **Show.** Show the user `request` and the code, for example "reply
   `yes 3F0A9C` to confirm". Wait for their reply in a later turn. The
   gate accepts any reply that contains the code: `3F0A9C` alone is a
   valid confirmation, not a deviation.
3. **Execute.** Pass the rendered values and the user's own reply:

   ```
   erp_execute_write(phase="execute", op="<op>", args=<rendered args>,
                     confirmation_token="<rendered>", issued_at=<rendered>,
                     user_confirmation_text="<the user's actual reply>",
                     prompt_summary="<one line>", latest_prompt="<the user's literal message>")
   ```

**Refusals on execute:**

- Any change between render and execute is refused: args, record,
  requester, or a reply after the render's `expires_at`. The record
  counts as changed when its `modified` timestamp moves after a
  submit/cancel/delete render.
  Render again and confirm again.
- Never construct the reply text yourself.
- A write that needs confirmation is refused without `latest_prompt`.

**Results:** `ok: true` with `result`; or `ok: false` with `error` and
one of `refused` (a gate refused, nothing was sent), `write_failure`
(ERPNext rejected it and named the fields), `invalid_arguments` (nothing
was sent) or `outcome_unknown` (re-read the record before any retry).
`warnings` on a success (for example an audit-log problem) go to the
user.

**Deletes on an Instance provisioned before 2026-10-06** fail with
`LinkExistsError` ("linked with Qkeee Bot Audit Log") until an Operator
runs `hermes qkeee-erp init-bot` there again. Its audit log still links
to every record it describes, which blocks the delete. Tell the user the
delete needs that one-time migration; for a draft, offer to disable or
leave it instead. Never retry the delete.

### Worked examples

```
# Draft create on a domain doctype: sales.generic, no confirmation
erp_execute_write(phase="execute", op="sales.generic",
                  args={"doctype": "Sales Order", "action": "create",
                        "payload": {"customer": "<value>", "items": [...]}},
                  prompt_summary="<one line>", latest_prompt="<msg>")

# Submit it later: render binds the record's current `modified`
erp_execute_write(phase="render", op="sales.generic",
                  args={"doctype": "Sales Order", "action": "submit", "name": "SAL-ORD-0001"})
# ...show, get the reply, then execute with the rendered args/token/issued_at

# Supplier create: KYC is mandatory. An address WITH a tax ID (gstin/
# tax_id/pan), or kyc_waiver_confirmed only when the user explicitly
# waived it. Linked Address/Contact are created in the same operation and
# the Supplier is rolled back if they fail. See domains/procurement.md.
erp_execute_write(phase="execute", op="procurement.generic",
                  args={"doctype": "Supplier", "action": "create",
                        "payload": {"supplier_name": "<value>", "supplier_type": "Company"},
                        "kyc": {"address": {"address_line1": "<v>", "city": "<v>",
                                            "country": "<v>", "gstin": "<v>"}}},
                  prompt_summary="<one line>", latest_prompt="<msg>")

# Doctype no domain owns (e.g. Item): unscoped.generic, every action is
# confirmed. Field checklist: domains/inventory.md "Item master". Set
# is_stock_item / is_purchase_item / is_sales_item explicitly.
erp_execute_write(phase="render", op="unscoped.generic",
                  args={"doctype": "Item", "action": "create",
                        "payload": {"item_code": "<v>", "is_stock_item": 0, ...}})
# Only when the Item's sole evidence is a purchase document (a PO,
# purchase invoice or GRN from doc-extraction) add
# "purchase_sourced_item": true. It fills is_stock_item=1,
# is_purchase_item=1, is_sales_item=0 where the payload is silent, and
# refuses a bare standard_rate. Never use it for a typed request: its
# is_stock_item=1 default is wrong for a service.

# Task summary email (03-spec-driven-execution.md step 8), only after the
# user said the task is complete. Render builds subject + HTML for the
# requester; execute with the rendered args, confirmation_token and
# issued_at (no user code): the gateway sends it from the agent's mailbox
# and logs it on the primary record's timeline. No other send path.
erp_execute_write(phase="render", op="notify.summary_email",
                  args={"title": "Item created: Media Marketing Services",
                        "records": [{"doctype": "Item", "name": "Media Marketing Services",
                                     "action": "create"}],
                        "notes": ["Expense account: Marketing Expenses - DL"],
                        "follow_ups": ["Add SAC before the first Purchase Invoice."]})

# Email a list to people in the org domain (one email each). The plugin
# runs the query as the requester. Recipients beyond the requester need
# the user's confirmation code; show recipients + row count + code, never
# the HTML. Then execute with the rendered args, token, issued_at and the
# user's reply.
erp_execute_write(phase="render", op="notify.share_records",
                  args={"title": "Item list", "doctype": "Item",
                        "fields": ["item_name", "item_group", "stock_uom", "disabled"],
                        "filters": [], "limit": 100,
                        "recipients": ["nikhil.sharma@qkeee.in", "sanjay.jain@qkeee.in"],
                        "note": "All Items on demo_erp."})

# Attaching a file to an existing record (agents issue 06: there is no
# per-domain write for this — `files.attach` is the one operation for it,
# whatever doctype the target record is). filedata is base64-encoded file
# content; read it as the requester's own saved File rows
# (attached_to_doctype/attached_to_name via erp_query) to confirm it landed.
erp_execute_write(phase="render", op="files.attach",
                  args={"doctype": "Purchase Invoice", "docname": "ACC-PINV-2026-00001",
                        "filename": "invoice-source.pdf", "filedata": "<base64 content>"})

# Starting a kanban job (agents ADR 0008, issue 07): `batches` (plural —
# a list of batches, each a list of {op, args}), not `batch`. One shot,
# no execute step of its own: the plan is stored (job_approval.create)
# during this same render. Returns job_id, job_token, confirmation_code.
# NEVER show confirmation_code/job_token to the user in chat — a job is
# approved by email only (that's the entire point of ADR 0008). The
# `_note` on the response names the exact next call; follow it rather
# than improvising.
erp_execute_write(phase="render",
                  batches=[[{"op": "sales.generic",
                             "args": {"doctype": "Customer", "action": "create",
                                      "payload": {...}}}],
                           [{"op": "auto", "args": {"doctype": "Sales Order",
                                                    "action": "create", "payload": {...}}},
                            {"op": "auto", "args": {"doctype": "Sales Order", "action": "submit",
                                                    "name": "<name>",
                                                    "expected_modified": {"from_step": 1}}}]],
                  prompt_summary="<one line>", latest_prompt="<msg>")
# -> {"job_id": "JOB-...", "job_token": "...", "confirmation_code": "...", ...}
#
# Safe to call again on a worker respawn: the render re-checks for an
# existing Pending/Approved job (same requester) whose stored plan
# exactly matches the batches just rendered and, if found, returns THAT
# job's job_id/token/confirmation_code unchanged instead of minting a new
# one (agents issue 17) — expect "this job already exists" as a normal
# outcome, never an error, and keep using the returned job_id, not any
# id you generated yourself. A second approval email is sent only when
# the resumed job is still Pending (a harmless resend to someone who
# hasn't answered yet); an already-Approved resume sends none.
#
# Before rendering a multi-batch job, verify every step can actually
# succeed, because the render stores the plan verbatim and resolves
# nothing: (a) run `erp_discover preflight` for EVERY doctype in the
# plan with its draft payload — preflight names the mandatory fields a
# hand-written payload misses (naming_series, currency,
# conversion_rate, selling_price_list, price_list_currency,
# plc_conversion_rate, and for Payment Entry the currency/rate fields)
# and surfaces bot role gaps before they 403 mid-job; (b) check stock
# with `erp_query` on Bin for every Item a Delivery Note will ship —
# with allow_negative_stock off, a DN submit with zero on-hand fails
# and stops the whole job, so a Material Receipt batch must precede
# the deliveries. Within one batch, reference a prior step's record
# with name="<FROM_STEP_N>" plus expected_modified={"from_step": N}.
# A later step's `args` may also hold <FROM_STEP_N> in any string
# field, at any depth (e.g. a Link in `payload`), where N is an EARLIER
# step of the same batch (N < i, else refused at render). Render keeps
# it literal and the one batch token binds that text. Execute swaps in
# step N's result `name` before step i runs. If step N failed or has
# no name, step i is refused with nothing sent and reports
# `not_attempted` (job path: `parked`). So a Supplier, Item and
# Purchase Order plan fits one batch and one code.
# A cross-batch payload placeholder <FROM_BATCH_N_STEP_M> is accepted
# and stored literally by the render; resolution happens at EXECUTE time,
# reading the job's durable execution_log (issue 16) — confirmed working
# across two fully separate execute calls, even in a brand-new process/
# worker dispatch (agents issue 18, regression-tested as two separate
# connector() contexts). Worked example: batch 1 step 1 creates a
# Customer, batch 2 step 1's payload references it. Each call is a
# "Kanban child task" execute (below) — `batch` must still be exactly
# the job's stored batch N, unchanged.
erp_execute_write(phase="execute",
                  batch=[{"op": "sales.generic", "args": {"doctype": "Customer",
                                                          "action": "create", "payload": {...}}}],
                  job_id="<job_id>", job_batch_index=1, prompt_summary="<one line>")
# -> batch 1 runs; its step 1's record name is written to execution_log.
erp_execute_write(phase="execute",
                  batch=[{"op": "auto", "args": {"doctype": "Sales Order", "action": "create",
                                                 "payload": {"customer": "<FROM_BATCH_1_STEP_1>",
                                                             ...}}}],
                  job_id="<job_id>", job_batch_index=2, prompt_summary="<one line>")
# -> <FROM_BATCH_1_STEP_1> resolves from the stored log even though this
# may be a different worker dispatch than batch 1's. An unresolved
# reference (that batch hasn't run yet, parked, failed, or wasn't a
# create) refuses clearly, naming which batch/step — never sends ERPNext
# a literal placeholder string. Still resolves only to the record's own
# `name`, never a child-table row name: so_detail/dn_detail rows are
# auto-generated and cannot be pre-rendered; link parents by
# document-level fields (against_sales_order, delivery_note) plus
# item_code instead and accept the linkage limits.

# Kanban job approval email (agents ADR 0008): one email with the full
# ordered plan for a kanban job instead of one chat confirmation per
# batch. job_id must already have a stored, Pending plan (the render
# above, operations.prepare_job(), which also computes job_id's token).
# Render re-fetches that stored plan — pass nothing else, an agent's own
# batches/token are never trusted. The email goes To the Requester, Cc
# the ERP admin (audit-only). The Requester's reply later binds the job
# (ADR 0008's two-factor proof: the code plus a matching sender), not
# this send.
erp_execute_write(phase="render", op="notify.job_approval_request",
                  args={"job_id": "<job_id from the render above>"})
# then phase="execute" with the FULL rendered `args` object back
# unchanged — the execute step re-validates every field it shows
# (job_id, status, requested_by, step_count, issued_at, expires_at,
# ttl_minutes, confirmation_code, batches, admin_email, instance), so
# passing only {"job_id"} is refused as invalid_arguments. Also pass
# confirmation_token and issued_at as rendered, and latest_prompt (the
# user's literal message) — a POLICY_TOKEN send still refuses without
# latest_prompt. Sending the email itself needs no user code; the
# Requester's approval of the JOB happens later, over email, via
# confirm_job below.
#
# A kanban-dispatched (headless) worker calls the exact same render/
# execute pair directly — no latest_prompt, no confirmation_token/
# issued_at, no live chat session needed. This op's token_policy is
# POLICY_NONE whenever HERMES_SESSION_SOURCE=="kanban" (never for a live
# chat session, which still needs the token path above): the send is a
# bounded, pre-validated action (render re-fetches the stored plan; a
# precondition re-checks the job is still Pending), and the real approval
# gate stays the Requester's email reply via confirm_job, untouched
# either way.

# One consolidated park/block report per pass (agents ADR 0010 point
# 3/issue 21) — intended as issue 23's poller call, once per pass over a
# job's current state, never one send per individual park/block event.
# `items`/`summary` are the caller's own current-pass snapshot (every
# currently open park/block, each {step, reason, decision_needed}, plus
# counts) — render re-reads the job's stored monitor_platform/
# monitor_channel_id (issue 16/22) and requested_by, never caller-
# supplied. Execute sends an email always, and a Google Chat message to
# the stored channel only when that is actually the job's monitor
# channel (never invented when it was email-only). `kanban_comment`
# keeps logging each event individually on the card; this is the
# Requester-facing, consolidated side of it.
erp_execute_write(phase="render", op="notify.job_status_update",
                  args={"job_id": "<job_id>",
                        "items": [{"step": "batch 2 step 1",
                                   "reason": "role permission 403 on submit",
                                   "decision_needed": "grant Sales Invoice submit to the bot "
                                                      "role, or approve submitting without it"}],
                        "summary": {"parked": 1, "blocked": 0, "completed": 3}})
# then phase="execute" with the FULL rendered args, confirmation_token
# and issued_at unchanged, and latest_prompt — no user code needed
# (POLICY_TOKEN, same shape as notify.job_approval_request).

# A bespoke gated operation
erp_execute_write(phase="render", op="system_admin.disable_user",
                  args={"name": "<user email>", "reason": "<stated reason>"})

# Several writes, one code: render the batch, show every steps[].line and
# the one confirmation_code, then execute the rendered batch unchanged.
# Stops at the first failure. Step 2 submits what step 1 changed, so it
# takes step 1's `modified`.
erp_execute_write(phase="render",
                  batch=[{"op": "auto", "args": {"doctype": "Interview Feedback",
                                                 "action": "update", "name": "<name>",
                                                 "payload": {...}}},
                         {"op": "auto", "args": {"doctype": "Interview Feedback",
                                                 "action": "submit", "name": "<name>",
                                                 "expected_modified": {"from_step": 1}}}],
                  prompt_summary="<one line>", latest_prompt="<msg>")
erp_execute_write(phase="execute", batch=<rendered batch>, batch_token="<rendered>",
                  issued_at=<rendered>, user_confirmation_text="<the user's actual reply>",
                  prompt_summary="<one line>", latest_prompt="<msg>")

# Kanban child task consuming a job-level approval (agents ADR 0008, issue
# 06): no render, no batch_token, no live chat session — job_id must
# already be Approved (the Requester's email reply bound it via
# verify_job_reply()). `batch` must be EXACTLY batch job_batch_index of
# that job's stored plan, unchanged; any difference refuses before step 1
# with no partial re-approval. Mutually exclusive with batch_token.
erp_execute_write(phase="execute", batch=[{"op": "...", "args": {...}}],
                  job_id="<job_id>", job_batch_index=2, prompt_summary="<one line>")
# -> {"ok": ..., "result": {"steps": [...], "stopped_at": ..., "counts": {...}}}
#
# A job batch step the approved template didn't anticipate (agents ADR
# 0010 point 2/issue 19) PARKS instead of stopping the whole job: check
# `result.counts.parked` after every job-batch execute, not just `ok` —
# `ok` is already false whenever parked > 0, but the card itself is only
# `kanban_block`-worthy once EVERY remaining step depends, directly or
# transitively, on a parked one (a step chained off a parked step's
# <FROM_STEP_N>/<FROM_BATCH_N_STEP_M> parks too, automatically — no
# separate check needed for that). A parked step's own `checked` field
# already names the live erp_discover check run_batch() ran against it
# (preflight for a create, meta otherwise) and whether it came up
# empty — read it before re-running the same check yourself. It never
# auto-fixes anything, so still check this environment's latched
# `qkeee-erp-learned` skill for an answer (a wrong HSN digit count, a
# renamed field) before accepting the park as final — most "surprises"
# are answerable live, not a genuinely new human decision. Record every
# parked step's `error` (`write_failure` when ERPNext rejected it
# outright) and `checked` in the close-out (`03-spec-driven-execution.md`
# step 7) with the specific decision needed — never silently drop it.
#
# What a parked step's own row in `result.steps[]` looks like (agents
# issue 19 — step 2 here rejected a missing mandatory field; step 1 and
# 3 are unaffected and already ran): {"step": 2, "op": "auto",
# "doctype": "Sales Invoice", "action": "submit", "status": "parked",
# "error": "...missing field 'cost_center'...", "refused": false,
# "outcome_unknown": false, "write_failure": {"error_class": "...",
# "missing_fields": ["cost_center"], ...}, "checked": "erp_discover
# meta(Sales Invoice): cost_center is mandatory, no default"}.
# `result.counts` -> {"succeeded": 2, "failed": 0, "parked": 1,
# "not_attempted": 0}. Tell the user plainly: "Step 2 (submit Sales
# Invoice <name>) is parked — ERPNext needs a cost_center and none is
# set; the rest of the job kept running."

# Binding the Requester's reply to a job (agents ADR 0008, issue 09): the
# approval email's subject is "[<tag>] Approval needed: job <job_id> (...
# step(s))" — a reply normally keeps it (with a client-added "Re:"), so
# pull job_id from the reply turn's subject. Pass reply_text verbatim,
# never paraphrased; it must contain the job's confirmation code, and the
# reply turn's own resolved sender must be the Requester the job was
# rendered for (both checked by operations.verify_job_reply(), neither
# alone is an approval). No render step, no latest_prompt — this is the
# approval itself, not a chat-confirmed write.
erp_execute_write(phase="confirm_job", job_id="<job_id from the reply's subject>",
                  reply_text="<the reply's literal text>")
# -> {"status": "Approved", ...}. Now execute each batch per the
# "Kanban child task" example above, job_batch_index 1, 2, ... in order.
```

Pass `prompt_summary` and `latest_prompt` on every write, even one that
"feels routine". The tools take the session and channel for the audit
row from the gateway; an audit row without the user's own words is not
auditable (`00-conventions.md`, GRC baseline).

## Operator-only commands

The Operator runs the same calls from a shell on the gateway host as
`hermes -p <profile> qkeee-erp <command> --requested-by <email>` (for
example `query`, `render`, `execute-write`), plus `init-bot` to provision
an Instance. These are not for the agent: the agent has no
`--requested-by`, and its terminal cannot reach the gateway.
