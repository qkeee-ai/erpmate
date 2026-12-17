# Worked example: closing summary for a three-document plan

> **Worked example, not a live record.** Names, values and the doctype
> list are illustrative. It shows the closing reply in
> `03-spec-driven-execution.md` step 7: all plan steps with marks and one
> result line each, then warnings, parked or failed steps, and follow-ups.
> The reply needs no code and no "yes".

## Plan steps table (from the persisted spec)

| # | Title | `op` keys | Batch steps |
|---|-------|-----------|-------------|
| 1 | Understand the request and confirm scope | - | - |
| 2 | Check the environment | - | - |
| 3 | Present the plan and get the one code | - | - |
| 4 | Create the supplier | `create` | 1 |
| 5 | Create the item | `create` | 2 |
| 6 | Create the purchase invoice | `create` | 3 |
| 7 | Summarise and close out | - | - |

All three batch steps are `succeeded` with `state_confirmed: true`, so
plan steps 4, 5 and 6 are `✅`. Step 7 is the closing reply itself.

## Closing reply (chat, same thread as the request)

```
Done. All 7 steps finished.
✅ 1. Understand the request and confirm scope — scope agreed: one supplier, one item, one invoice
✅ 2. Check the environment — connected, bot has create rights on all three doctypes
✅ 3. Present the plan and get the one code — approved with the one code
✅ 4. Create the supplier — Supplier `Acme Tools Ltd`, created, live
✅ 5. Create the item — Item `ACME-BOLT-10`, created, live
✅ 6. Create the purchase invoice — Purchase Invoice `ACC-PINV-2026-00042`, created, docstatus 0 (draft)
✅ 7. Summarise and close out — this message
Legend: ✅ done · ⏳ running · ⬜ not started · ❌ failed · ⚠️ parked · ⏭️ not attempted (plain text: [x] done, [ ] not done, [!] failed or parked)

Warnings: none.
Parked or failed steps: none.
Follow-ups: the invoice is a draft. Submit it after you check the amounts.

Reply yes if you also want this summary by email.
```

## Shape

- Order: the step list, then warnings, parked or failed steps, follow-ups.
  Warnings go first when there are any. Put them above the list.
- A failed or parked step keeps its `❌` or `⚠️` mark and names the cause
  and the decision needed in its own line. See
  `plan-ticks-step-4-failed.md`.
- The last line is an offer, not a question that blocks. The email in
  step 8 is sent only after the user's own yes in a later turn.
- Email-driven task: the same text is the reply, in-thread, to the
  original To and Cc list. The offer line is left out, because step 8
  never sends to another address.
