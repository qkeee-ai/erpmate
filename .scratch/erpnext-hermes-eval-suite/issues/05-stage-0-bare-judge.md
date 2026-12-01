# Stage 0 judge rows on a bare judge call

Status: needs-info
Type: task
Blocked by: 04 (judge model and a live reply to grade)

`E-E2E-17`, `E-E2E-18` and the judge half of `C-INT-09` use `evals/scorers/bare_judge.py`. It takes an injected `call_llm`. With none it returns `NOT_RUN`, never a pass or fail. Needs: the judge model (different family from the actor) and how to call it from the dev host. The `run_starter.py` live path passes `judge=None` today and must be wired once decided.
