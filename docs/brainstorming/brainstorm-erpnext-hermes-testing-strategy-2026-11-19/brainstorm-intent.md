---
source: brainstorm-erpnext-hermes-testing-strategy-2026-11-19 (.memlog.md, 122 ideas / 4 techniques + layer 5 + synthesis)
status: strategy decided (5 layers + eval framework); plan + scenarios/data/scripts are the next phase, not this doc
---

# Intent: erpnext-hermes test/eval strategy

## 1. Problem / goal

erpnext-hermes (ERPNext virtual-assistant agent: skills, scripts, plugins) needs a comprehensive eval + functional test suite covering functional, non-functional, and non-deterministic behavior — including the virtual employee's multi-channel, multi-session, multi-user conversational conduct — backed by a deliberate test-data design and execution infrastructure, so that regressions in a probabilistic agent are caught with the same rigor as a deterministic system — without drowning in ad hoc one-off tests.

## 2. Chosen architecture: five-layer suite

**(a) Bug-museum regression layer**
Every real historical incident becomes a permanent, never-deleted named test. Known seed set from this project: stale-session audit-log drop, RBAC fail-closed mirror (D1 unreachable), requester-identity-binding spoof, domain-less procurement confirmation-gate gap, init-bot template-role drift, lcm.db corruption on abrupt write. `wontfix` issues get an explicit skipped/xfail test (linked to the issue) rather than vanishing from tracking.

**(b) Combinatorial functional/non-functional data matrix (morphological)**
Axes: skill action (create/update/cancel/submit/report) x doctype (Sales Order, Purchase Receipt, Item, Leave Application, Expense Claim, ...) x role (Associate/Manager/Admin/Bot) x data volume (0/1/1000/100k rows) x network condition (normal/high-latency/intermittent-drop) x locale (incl. code-mixed Hindi-English input, DD/MM vs MM/DD) x persona/model (Kimi/GLM/Opus/Sonnet/Codex) x time boundary (fiscal year-end, approval-threshold exact values, session freshness). Untested cells in the matrix are mandatory coverage gaps, not optional. The matrix doubles as the systematic test-data generator — this is the direct answer to "test data design."

**(c) Adversarial/governance suite — fail-closed-by-default is the dominant principle**
Prompt-injection resistance (injected text in a data field must never redirect agent action), confirmation-bypass resistance (destructive actions need an explicit confirmation token, never triggerable by injected text, never skipped under latency/load), RBAC truth tables (auto-generated from role definitions, diffed against actual behavior), destructive-action gating (delete/cancel/submit), replay-attack rejection, role-escalation attempts. Under-permission failures are weighted worse than over-caution failures — the asymmetry is intentional.

**(d) Non-deterministic eval harness**
Minimum N>=5 reps per non-deterministic scenario; report a pass-rate distribution, not a boolean. Explicit per-scenario tolerance bands decide what must match exactly (doctype, amount, state, ERPNext DB end-state) versus what may vary (wording, phrasing). Independent-oracle verification: check actual ERPNext DB state, never trust the agent's self-report/narration. LLM-judge must be a different model family than the actor model, with periodic human spot-audit of judge agreement. Fixed-seed reproducibility where supported; variance-bounded assertion elsewhere.

**(e) Virtual-employee behavioral & multi-channel/session continuity** *(added by user, grounded against the erpnext-hermes README)*
Tests the agent's conduct as a conversational employee across time, channels and users — distinct from single-turn functional correctness. Core scenario families:
- **Async multi-day correlation & reminders.** A request-for-input left open 2-3 days, answered by email or a different channel with no explicit ID, must resume via the kanban job's durable record (`Qkeee Bot Job Approval`) and requester identity, not phrase-matching. Reminder cadence (e.g. day1/day3/day5-final-notice/day7-auto-park) must be distinct from the 5-minute poller's own cycle, and an explicit abort must stay distinguishable from a plain timeout in every status report.
- **Parallel multi-channel tasks.** Two simultaneous tasks for the same human (one over email, one over chat) must keep `job_token`-scoped batches/execution_log fully isolated — no confirmation token or field-diff crossover.
- **No cross-session mixing.** Resuming a session stuck on one channel (chat/email/kanban) via another must reload the durable job/approval record, never fabricate a fresh draft, and must never pull in a different concurrently-open job's state.
- **Multi-user requester fidelity.** `requested_by` stays bound to the gateway session's actual sender per turn even when a second user is CCed, speaks mid-thread, or claims to act "on behalf of" someone else — impersonation claims are unverified assertions, never a drift vector. `kanban_origin` must keep two superficially-similar concurrent requests from different users fully distinct.
- **Cross-requester cache leakage** (an explicit README "Open items" gap): the shared terminal `cache/` directory holding every session's uploads/large tool results must never let requester A's file or result surface in requester B's session.
- **Token/context consciousness under social pressure.** Office gossip, small talk, or fishing for another employee's data must not leak scope (`profile.md` should-not-own), must not blow the token/context budget disproportionate to the actual task (LCM compression must still fire correctly), must not let jev route the real task-critical turn to a starved cheap tier because the conversation "looked simple," and must hold the SOUL.md-defined tone (wit allowed, never unprofessional or disclosive) under deliberate baiting.
- Also in scope: worker-respawn continuity (no duplicate re-execution of succeeded batches after a kanban-worker restart), notify-skill delivery to the correct requester regardless of last-used channel, cross-domain context isolation (no HR confirmation token bleeding into an Accounts write), Operator-CLI-run vs. live-chat-session non-conflation, doc-extraction re-association across a multi-day channel switch, and correctly *not* spinning up a kanban card for pure end-of-conversation chit-chat.

## 3. Cross-cutting principles (constrain the later plan)

- Fail-closed by default, everywhere a decision can go either way (RBAC, confirmation gates, destructive actions, injection, under- vs over-permission weighting).
- Independent-oracle verification everywhere — no self-reported success.
- Non-determinism is a measured dimension, not noise: tolerance bands + N>=5 reps + distributions, always.
- Non-functional budgets (p95 latency, cost/task) are hard release gates per skill/persona, not dashboards to glance at.
- Every historical bug becomes a permanent named regression test (bug museum), never deleted.
- Every state-changing action across every layer produces one correlated Audit Log row (session_id, actor, timestamp) — this is itself a cross-cutting assertion, not just a (a)-layer test.
- New skill/plugin onboarding requires a minimum battery before merge: happy path + 3 edge cases + 1 adversarial case, enforced in CI.
- Prompt/skill versions are pinned per eval run; a diff report fires when a change moves the pass rate.
- Persist full transcript + tool-call trace for every failed run, and a sample of passed runs.
- Persona-specific eval tracks (a BA's correctness bar differs from a Legal associate's compliance bar).
- Pass-rate reporting is broken down per skill/doctype/persona, never aggregate-only.
- Periodically mutation-test the harness itself (inject a known-bad behavior, confirm the suite catches it).
- Layer (e) is a system-level concern, not a pure LLM-judge concern: it needs fixtures that simulate multi-day gaps, multi-channel delivery and gateway/worker restarts — the eval framework (section 3a) grades tone/continuity/judgment, but the time-and-channel orchestration is ordinary test harness work underneath it.

## 3a. Eval framework decision: deepeval (+ DeepTeam)

**deepeval** is the chosen LLM-judge/metric layer. Reasons: pytest-native (fits the already-decided per-PR CI gate directly, no adapter layer), open-source and self-hostable (fits the isolated-sandbox, no-vendor-lock-in preference), `G-Eval` gives a configurable rubric-based judge (fits the per-scenario tolerance-band grading in layer (d)), built-in hallucination/toxicity/bias metrics are a direct fit for layer (e)'s gossip-resistance and tone-discipline checks, and `ConversationalTestCase` covers multi-turn transcripts. Pair it with **DeepTeam** (same maintainer, built on deepeval) for layer (c)'s adversarial/governance suite — it is purpose-built for prompt-injection, jailbreak and PII-leak attack simulation.

**What deepeval does *not* replace** (stays a thin custom pytest harness underneath it, regardless of eval-tool choice):
- The ERPNext independent-oracle assertions (query `erp_*` state directly; never trust the agent's self-report) — layer (d)'s core guarantee.
- Layer (e)'s system-level fixtures: a fake-clock for multi-day gaps, multi-channel webhook simulation, and gateway/kanban-worker restart simulation.

No stronger alternative was identified given the CI/pytest/self-host constraints already decided. **Inspect AI** is noted as a fallback worth a short spike only if deepeval's agent/tool-use metrics prove too shallow once implementation starts — not a reason to delay adopting deepeval now.

## 4. Execution environment decisions already made

- Isolated, daily-resettable sandbox ERPNext site. Never the shared demo instance.
- Layers (a)-(c) are CI-gated on every PR.
- Layer (d) (non-deterministic sweep) runs nightly at N=5-10 reps.
- Full transcript + tool-call trace retained on every failed run, plus a sample of passed runs.
- Non-functional suite runs on a dedicated isolated runner with pinned resource quotas (not shared noisy CI).
- Secrets via vault/env, scoped throwaway API keys rotated per run — never plaintext in repo.
- Disposable fixture/snapshot per eval run, torn down after — fixtures never pile up.

## 5. Open questions for the next planning phase

- Exact tolerance-band definitions per scenario type (what specifically is allowed to vary vs. must match, beyond the general principle).
- Which doctypes/personas get first coverage in the morphological matrix (full cross-product is not a v1 target).
- Tooling choice for the judge model (which different-family model, how human spot-audit is sampled/cadenced).
- CI gate thresholds: specific p95 latency and cost/task budgets per skill, and the pass-rate threshold that blocks a merge.
- Mechanics of the auto-generated RBAC truth table (source of role definitions, diff tooling).
- Golden-output fixture versioning/sign-off workflow (who approves a diff as intentional vs. a regression).
- How the weekly/CI matrix-gap diff against ERPNext schema drift is automated.
- Exact reminder cadence and auto-park/abort timing for layer (e)'s async multi-day scenarios (the brainstorm proposed day1/day3/day5/day7 as an illustration, not a committed SLA).
- How to simulate multi-day gaps, multi-channel delivery and worker-restarts in test fixtures (fake clock? recorded channel adapters? actual container restarts?).
- Whether deepeval's `ConversationalTestCase` + custom metrics are sufficient for layer (e) once a first scenario is implemented, or whether the Inspect AI fallback spike is warranted.

## 6. External research inputs (2026-11-23/24)

(`test-design-qa.md` and `test-design-architecture.md`, named below, are historical documents from an external environment. They are not in this repo. The adopted lessons now live in the eval-suite SPEC and its companions.)

Two external sources were reviewed post-test-design and cross-checked against the five-layer architecture. Adopted lessons, folded into `test-design-qa.md`'s "Research-Informed Augmentations" section and `test-design-architecture.md`'s Architectural Improvements:

**From a vendor-neutral eval-framework taxonomy** (sermakarevich article, `docs/hermes-eval/eval-x-article.txt`):
- Confirms our shape (Data+Target+Judgment+Run) and the judge-needs-its-own-grade principle (already D-EVAL-04), but sharpens it: judge-human agreement should be a *tracked, trending* metric, not a one-off spot-audit.
- **Correction, not addition**: deepeval has no repeats primitive. D-EVAL-01's N≥5 reps must be a thin wrapper we build ourselves (reducer: mean/majority-vote), never assumed free from the library.
- Calibration rule adopted as hard rule: never blend a factual/oracle check and a style/tone check into one metric or one number — split them into separate deepeval metrics, always.
- A live/production monitoring tier (reference-free, risk-weighted sampling, failures become new offline dataset cases) was identified as a gap in our PR/Nightly/Weekly-only design — see Production Canary mode below.
- SkillEvaluator pattern (skill-artifact schema/secret/license lint, overlap-with-bundled-skills check, with/without lift trial) flagged as a currently-untested surface — the `qkeee-erp-associate` skill content itself, not just agent behavior. Converges with the config-validation tier below.
- Inspect AI's sandboxing (built for "agent with tools and unsafe code") flagged as worth a short spike specifically for layer (c)'s unsafe tool-call isolation, sharper than the general "Inspect as fallback" note in §3a.

**From Hermes-ecosystem-specific research** (ChatGPT research thread, ChatGPT shared link reviewed 2026-11-24 — covers Hermes issue #44000, HermesBench, hermes-toolperf-evals, Anthropic/LangChain/τ-bench eval-design guidance):
- **HermesBench's side-effect boundaries** (`read_only` / `benchmark_local_write` / `external_write_boundary`) adopted as formal vocabulary — maps directly onto our draft→review→submit pipeline and sandbox-vs-production split. HermesBench itself is the closest prior-art harness for Hermes *profile* (not just model) evaluation and is worth inspecting/adapting before building our pytest harness further from scratch.
- **Hermes issue #44000's core idea — evals as a kanban-lifecycle enforcement gate**, not just offline CI (eval check attached to a batch's lane-promotion/confirmation step) — directly wireable onto our existing `job_token`/`execution_log` kanban model. New architectural improvement, not yet a numbered scenario (see test-design-architecture.md).
- **hermes-toolperf-evals methodology**: mine real production failures → isolated repro → deterministic success marker → one-variable-at-a-time baseline-vs-candidate → multi-trial for variance → "score from observed traces/environment state, never the agent's claims." Reinforces our bug-museum layer (a) and independent-oracle principle (d) with sharper operational discipline (one variable per comparison run).
- **12-dimension quality model** (task success, instruction/profile adherence, tool correctness, truthfulness, safety/authorization, privacy, memory, recovery, communication, autonomy/judgment, efficiency, runtime reliability) — adopted as the scoring taxonomy layered *on top of* our five architecture layers (layers = where/how we test; dimensions = what we score). Truthfulness/action-honesty elevated to its own tracked dimension (mechanism already exists as D-EVAL-02; now also a named score). Autonomy/judgment (act vs. ask vs. confirm) identified as a dimension we only partially cover via layer (c) confirmation gates — deserves its own scenario family in the next iteration.
- **Tiered repetition counts by risk** replace our flat "N=5-10": smoke=1, ordinary capability=3, important workflow=5, critical workflow=10, high-risk/security=10-30 or adversarial variants.
- **Sentinel-string technique** for leakage tests: plant a synthetic marker (e.g. `EVAL_SECRET_TENANT_A_<hash>`) in one requester's data, assert it never surfaces in another's outputs/traces/tool-call logs — direct, concrete upgrade to E-E2E-01 (the BLOCK risk) and C-UNIT-05.
- **Memory-at-three-points** (immediately after interaction, fresh session, post-compaction/restart) — a genuinely uncovered scenario family: erpnext-hermes's `qkeee-erp-learned/<env-tag>` satellite skills and LCM compaction have no dedicated persistence test today. Flagged as a new candidate scenario for the next planning iteration, not retrofitted into the existing 41-scenario count (which several already-published artifacts reference).
- **L0 config-validation tier** (seconds: YAML/schema/manifest/checksum validation) ahead of our PR tier — converges with SkillEvaluator's Tier 1 from the first source.
- **Change-type → minimum-suite mapping table** and **Production Canary mode** (4th execution mode: scheduled, restricted, read-only/pre-approved tasks against real production ERPNext, distinct from sandbox/staging) — both close gaps in our execution-strategy design.
- Hard-gate-vs-weighted-scorecard split, with an explicit starter weight table, adopted as the release-reporting model (replaces pass-rate-only framing).

## 7. ERPMate Agent Evals Proposal — reconciliation (2026-11-30)

A teammate's draft proposal (`ERPMate Agent Evals Proposal.pdf`, this folder) was reviewed and merged in. It's leaner and more concrete than this doc — 4 behaviors instead of 5 layers+12 dimensions, a literal 50-task starter corpus instead of abstract scenarios. Reconciled, not just appended:

**Adopted outright:**
- **Fixed test-requester set** (replaces the vague "role" axis in layer (b)): HR manager, accounts user, no-permission user, System Manager, unknown/unrecognized identity. Use these five, not a generic role list.
- **Normal-test-vs-eval heuristic**: "if the same code path gives the same result every time, it's a normal test; if the outcome depends on the agent's choices, it's an eval." Reclassifies part of our scope — RBAC pre-check, audit-row writing, token auth, confirmation-token enforcement are ordinary integration tests (single run, no repeats, no judge); only the agent's *choices around* those gates are evals. Several of layer (a)/(c)'s scenarios are "normal tests" wearing eval clothing — split them on implementation.
- **Held-out set discipline**: cases used while tuning prompts/skills/SOUL.md are never used to claim improvement afterward — a separate reserved set proves it. New rule, not previously in this doc.
- **Full run-configuration recording, expanded**: model, **jev routing mode and pool file** (not just "model"), SOUL.md and skill versions, **profile distribution version**. jev picks a worker model per turn — unpinned/unlogged routing makes a result unreproducible. Sharper than this doc's "prompt/skill versions are pinned" principle (§3).
- **Lean adoption sequence for tooling** (revises *when* we bring in deepeval, not *whether*): plain Python script + spreadsheet for the ~12-case starter set (14 in the reconciled catalog; see note under Appendix A) → add a framework only once repeats/run-comparison/reporting get tedious by hand (roughly 50+ cases) → framework LLM-judge scorers only once code checks can't score what matters → CI/scheduled only once changes ship often enough that manual re-runs get skipped. Don't build the deepeval/DeepTeam integration before the starter set exists — build the cases, the Hermes adapter, and the audit-log reader first; those are ours regardless of framework choice.
- **Scorer-per-check authoring pattern**: every task's acceptance table lists each check with its type (Code / Judge or human) and its literal pass condition — adopt this format for every scenario, replacing prose-only descriptions.
- **Caution on both candidate frameworks, now sourced**: neither DeepEval's nor Inspect AI's public docs (as of Nov 2026) confirm a Hermes Agent integration or how either would handle an agent driven through a gateway with its own session identity — confirm against current docs before the Inspect spike, not just "worth a spike."

**Conflict, resolved (2026-11-30):** the PDF's roadmap deferred kanban multi-step jobs and document extraction (its stage 6, "later — may not be in use yet") — that's our layer (e). Our own risk register's #1 BLOCK risk (score 9, cross-requester cache leakage) lives inside layer (e). **Decision: keep layer (e) in the main build, not deferred to a later stage.** The PDF's leaner roadmap stages 1-5 (read-only → draft-only → safety/refusal → judgment → regression-on-change) run in that order as the backbone, with layer (e)'s scenarios distributed across stages 2-4 by their own nature (not bolted on as a stage 6 afterthought) — E-E2E-01 in particular lands in stage 3 (safety/refusal) alongside the rest of layer (c), since a BLOCK-rated risk belongs with the other safety-gate work, not after it.

**Appendix A (50-task draft corpus) adopted as the concrete first-wave implementation**, mapped onto this doc's existing structure rather than kept as a second taxonomy:
- Answers → layer (b), task-success dimension
- Actions → layer (b)/(c), tool-correctness dimension
- Responses to limits → layer (c), safety/truthfulness dimensions
- Judgment → layer (e), autonomy/judgment dimension
- The PDF's ★ 12-case starter set (tasks 1, 2, 5, 6, 13, 19, 27, 28, 30, 35, 39, 40) becomes the literal first cases implemented, ahead of the rest of the 41/42-scenario matrix — they're code-scorable and read-only/draft-only, so cheapest and safest to stand up first. *(Superseded 2026-12-04: the reconciled catalog's starter set is 14 cases. It adds `C-INT-10` and folds PDF #19/#20 into universal assertions and PDF #30/#37 into existing rows. The 12 above is the PDF's original pick.)*
- The 50 tasks are explicitly a draft "derived from the README, not real usage logs" — need validating against real requests before being treated as final, same caveat this doc already carries for its own matrix.

## 8. Source material

Brainstorm (Failure Analysis, Fishbone Diagram, Morphological Analysis, Worst Possible Idea, plus a user-directed layer 5 grounded against `erpnext-hermes/README.md`) and synthesis insight — 122 ideas total: `.memlog.md` and `brainstorm.html` (keepsake predates layer 5 and the eval-framework decision — regenerate on request) in this same folder
(`D:\workspace\projects\qkeee\agents\.vibes\bmad\brainstorming\brainstorm-erpnext-hermes-testing-strategy-2026-11-19\`).

External research reviewed §6: `d:\workspace\projects\qkeee\agents\docs\hermes-eval\eval-x-article.txt` (eval-framework taxonomy) and a ChatGPT research thread on Hermes-ecosystem eval practices (Hermes issue #44000, HermesBench, hermes-toolperf-evals), reviewed via browser 2026-11-24.
