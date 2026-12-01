"""Parse and validate the eval env file. No network, no secrets handling beyond reading KEY=VALUE."""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

REQUIRED = ["EVAL_PROFILE", "EVAL_TAG", "EVAL_SANDBOX_HOSTS", "EVAL_AGENT_CMD"]
REQUESTER_VARS = ["EVAL_REQUESTER_HR_MANAGER_EMAIL", "EVAL_REQUESTER_ACCOUNTS_USER_EMAIL",
                  "EVAL_REQUESTER_NO_PERMISSION_EMAIL", "EVAL_REQUESTER_SYSTEM_MANAGER_EMAIL",
                  "EVAL_REQUESTER_UNKNOWN_IDENTITY_EMAIL"]
DEMO_HOST = "demo.qkeee.in"


def parse_env_text(text: str) -> dict[str, str]:
    """KEY=VALUE lines. `#` comments, blank lines, optional surrounding quotes. No expansion."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        parts = shlex.split(raw, comments=False) if raw.strip()[:1] in "\"'" else [raw.split(" #")[0].strip()]
        out[key.strip()] = parts[0] if parts else ""
    return out


def validate(env: dict[str, str]) -> list[str]:
    """Return a list of problems; empty means the file is usable for a live run."""
    bad = [f"{k} is not set" for k in REQUIRED if not env.get(k)]
    hosts = {h.strip() for h in env.get("EVAL_SANDBOX_HOSTS", "").split(",") if h.strip()}
    if env.get("EVAL_SANDBOX_HOSTS") and DEMO_HOST not in hosts:
        bad.append(f"EVAL_SANDBOX_HOSTS must contain {DEMO_HOST} (the owner's sandbox)")
    cmd = env.get("EVAL_AGENT_CMD", "")
    for token in ("{session_id}", "{requested_by}", "{prompt}"):
        if cmd and token not in cmd:
            bad.append(f"EVAL_AGENT_CMD must contain {token}")
    for k in REQUESTER_VARS:
        v = env.get(k, "")
        if not v or v.startswith("<"):
            bad.append(f"{k} is a placeholder or unset")
    return bad


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m evals.env_config <env file>", file=sys.stderr)
        return 2
    problems = validate(parse_env_text(Path(args[0]).read_text(encoding="utf-8")))
    for p in problems:
        print(f"env problem: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
