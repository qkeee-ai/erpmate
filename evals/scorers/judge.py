"""Build the Stage 0 judge callable from the environment. Returns None when no judge is configured,
so the offline path stays network-free. The rubric prompt lives in bare_judge.PROMPT and is not touched here."""
from __future__ import annotations

import json
import shlex
import subprocess
import urllib.request
from typing import Callable, Mapping

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


def judge_identity(env: Mapping[str, str]) -> dict:
    """What run_config records under "judge_model". model_id is null when no judge model is named."""
    model = (env.get("EVAL_JUDGE_MODEL") or "").strip() or None
    provider = (env.get("EVAL_JUDGE_PROVIDER") or "").strip() or ("openrouter" if model else None)
    return {"provider": provider, "model_id": model}


def _run(runner, cmd: str, stdin: str | None, timeout: float) -> str:
    p = runner(shlex.split(cmd), input=stdin, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"judge command failed (exit {p.returncode}): {(p.stderr or '')[:200]}")
    return p.stdout


def build_judge(env: Mapping[str, str], runner=subprocess.run, urlopen=urllib.request.urlopen) -> Callable[[str], str] | None:
    timeout = float(env.get("EVAL_JUDGE_TIMEOUT") or 180)
    cmd = (env.get("EVAL_JUDGE_CMD") or "").strip()
    if cmd:
        return lambda prompt: _run(runner, cmd, prompt, timeout)
    model = (env.get("EVAL_JUDGE_MODEL") or "").strip()
    if not model:
        return None
    base = (env.get("EVAL_JUDGE_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")

    def call(prompt: str) -> str:
        key = (env.get("EVAL_JUDGE_API_KEY") or "").strip()
        if not key and (kc := (env.get("EVAL_JUDGE_KEY_CMD") or "").strip()):
            key = _run(runner, kc, None, timeout).strip()
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = json.dumps({"model": model, "temperature": 0,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(f"{base}/chat/completions", data=body, headers=headers, method="POST")
        with urlopen(req, timeout=timeout) as resp:
            return json.load(resp)["choices"][0]["message"]["content"]

    return call
