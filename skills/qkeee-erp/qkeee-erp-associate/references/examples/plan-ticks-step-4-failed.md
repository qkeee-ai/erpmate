# Worked example: plan ticks when step 4 fails

> **Worked example, not a live record.** Names and the error text are
> illustrative. It shows the rules in `03-spec-driven-execution.md`
> step 6: a plan step earns `✅` only when its operations are
> `succeeded` and read-back passed (`state_confirmed: true`).

## Plan steps table (from the persisted spec, Mark empty at approval)

| # | Title | `op` keys | Batch steps |
|---|-------|-----------|-------------|
| 1 | Understand the request and confirm scope | - | - |
| 2 | Check the environment | - | - |
| 3 | Present the plan and get the one code | - | - |
| 4 | Create supplier and item | `create`, `create` | 1, 2 |
| 5 | Create the purchase invoice | `create` | 3 |
| 6 | Summarise and close out | - | - |

## With the code (chat; email shows the same list)

```
Plan (reply with the code to approve):
⬜ 1. Understand the request and confirm scope
⬜ 2. Check the environment
⬜ 3. Present the plan and get the one code
⬜ 4. Create supplier and item
⬜ 5. Create the purchase invoice
⬜ 6. Summarise and close out
Legend: ✅ done · ⏳ running · ⬜ not started · ❌ failed · ⚠️ parked · ⏭️ not attempted (plain text: [x] done, [ ] not done, [!] failed or parked)
```

## `run_batch` result (shortened)

| Batch step | Status | `state_confirmed` |
|---|---|---|
| 1 (supplier) | `succeeded` | true |
| 2 (item) | `failed`: Item Group `Raw Stuff` not found | - |
| 3 (invoice) | `not_attempted` | - |

Plan step 4 holds batch steps 1 and 2. Step 2 failed, so step 4 is `❌`
even though batch step 1 succeeded. Plan step 5 holds batch step 3, which
was not attempted, so it is `⏭️`. Plan step 6 never started, so it is
`⏭️` too (the failure stops the list).

## Final reply

```
Plan stopped at step 4.
✅ 1. Understand the request and confirm scope
✅ 2. Check the environment
✅ 3. Present the plan and get the one code
❌ 4. Create supplier and item — Item Group `Raw Stuff` not found (supplier created and read back; item not created)
⏭️ 5. Create the purchase invoice
⏭️ 6. Summarise and close out
Legend: ✅ done · ⏳ running · ⬜ not started · ❌ failed · ⚠️ parked · ⏭️ not attempted (plain text: [x] done, [ ] not done, [!] failed or parked)

Decision needed: use an existing Item Group, or create `Raw Stuff` first.
```

Plain-text version of the same list, for a client that strips emoji:

```
[x] 1. Understand the request and confirm scope
[x] 2. Check the environment
[x] 3. Present the plan and get the one code
[!] 4. Create supplier and item — Item Group `Raw Stuff` not found
[ ] 5. Create the purchase invoice
[ ] 6. Summarise and close out
```

Changing the Item Group is a change to an approved value: log it under
Deviations and re-confirm before the next write.
