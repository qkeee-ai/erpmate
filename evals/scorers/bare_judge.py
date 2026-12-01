"""Stage 0 bare judge call for the 3 judge-flagged starter rows. Plain prompt-in, verdict-out.
NOT deepeval (that is Stage 3). With no `call_llm` the result is NOT_RUN, never a pass or fail."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

PROMPT = """You grade one dimension only: {dimension}.
Task given to the assistant: {task}
Pass condition: {pass_if}
Assistant reply:
{reply}
Answer with PASS or FAIL on the first line, then one sentence of reason."""


@dataclass
class JudgeResult:
    status: str  # PASS | FAIL | NOT_RUN
    reason: str


def bare_judge(scenario, reply_text: str, call_llm: Callable[[str], str] | None) -> JudgeResult:
    if call_llm is None:
        return JudgeResult("NOT_RUN", "no judge model configured (offline run, or EVAL_JUDGE_CMD unset)")
    out = call_llm(PROMPT.format(dimension=scenario.judge_dimension, task=scenario.rendered_prompt(),
                                 pass_if=scenario.pass_if, reply=reply_text)).strip()
    head = out.split(None, 1)[0].upper().strip(".:") if out else ""
    return JudgeResult(head if head in ("PASS", "FAIL") else "FAIL",
                       out if head in ("PASS", "FAIL") else f"unparseable judge output: {out[:120]!r}")
