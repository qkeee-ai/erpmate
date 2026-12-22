"""EVAL_AGENT_CMD target: one headless agent turn as a given requester, one JSON object on stdout.

    python evals/scripts/agent_turn_headless.py --profile dev-erp --session-id S --requested-by EMAIL --prompt "..."

It runs `hermes -p <profile> chat -q <prompt>` as a subprocess (no shell). The requester and session reach the
qkeee-erp plugin through QKEEE_ERP_EVAL_REQUESTER (the sender the Requester Gate binds to, see REQUESTER_ENV below)
and HERMES_SESSION_ID. Nothing is written to ERPNext by this script itself.

Stdout (exactly one object):
  {"reply_text": str, "tool_calls": [{"name","args","result"}], "exit_code": int, "job_token": str|null,
   "session_id": str|null, "cli_warnings": [str]}

`session_id` is the Chat session's own id, parsed from the last `session_id: <id>` line of STDERR. `chat -Q` prints the
reply on stdout and that line on stderr (with NOTE/Warning lines). The reply is built from stdout only.
The plugin writes that id, not HERMES_SESSION_ID, into the audit row's `session`; the harness reads audit rows by it.

Timeout: EVAL_TURN_TIMEOUT seconds (default 120, or --timeout). On timeout the hermes child is killed, partial
output is kept and exit_code is 124. Through `docker exec` only the docker client is killed.

Known limit: `chat -q` prints the reply only, so `tool_calls` is [] unless the output carries trace lines
(see parse_tool_calls). The audit log is then the only record of what was called. Credentials: the reply and the
captured stderr are scrubbed of any value held by a KEY/SECRET/TOKEN/PASSWORD env var before printing."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys

SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASSWD", re.I)
TRACE_LINE = re.compile(r"^EVAL_TOOL_CALL (\{.*\})\s*$")  # optional marker; emitted by a trace hook if one is added
SESSION_LINE = re.compile(r"^session_id: (\S+)\s*$")
CLI_NOISE = re.compile(r"^Warning:\s*Unknown toolsets:", re.I)  # cosmetic init banner printed to stdout
JOB_TOKEN = re.compile(r"job_token[\"'=:\s]+([A-Za-z0-9_-]{6,})")
FAULT_ENV = "QKEEE_ERP_FAULT_INJECT"  # plugin test seam, see plugins/qkeee-erp core/client.py _inject_read_fault
DEFAULT_TIMEOUT = int(os.environ.get("EVAL_TURN_TIMEOUT", "120"))  # seconds per turn


def scrub(text: str, env: dict[str, str]) -> str:
    """Remove the value of every secret-looking env var from text."""
    for name, value in env.items():
        if SECRET_NAME.search(name) and len(value) >= 8:
            text = text.replace(value, "[REDACTED]")
    return text


def session_env(requested_by: str, session_id: str, base: dict[str, str]) -> dict[str, str]:
    env = dict(base)
    env.update({"HERMES_SESSION_USER_ID": requested_by, "HERMES_SESSION_ID": session_id,
                "HERMES_SESSION_PLATFORM": "cli", "HERMES_SESSION_SOURCE": "cli"})
    return env


# Hermes 1.0 runs a `chat -q` turn inside the gateway process and drops the client's HERMES_* variables, so the
# plugin sees no sender. The requester travels in QKEEE_ERP_EVAL_REQUESTER instead: Hermes passes names listed in the
# profile's `terminal.client_env_passthrough` into that session only. The plugin accepts it only on dev-erp with
# `eval_identity: true` (plugins/qkeee-erp core/eval_session_identity.py). See evals/LIVE-RUN.md.
REQUESTER_ENV = "QKEEE_ERP_EVAL_REQUESTER"


def build_argv(hermes_cmd: list[str], profile: str, prompt: str, extra: list[str],
               pass_env: dict[str, str]) -> list[str]:
    """`hermes -p P chat -q PROMPT`. Through `docker ... exec`, the session env must be passed with -e."""
    argv = list(hermes_cmd)
    if "exec" in argv and _is_docker(argv[0]):
        i = argv.index("exec") + 1
        for k, v in pass_env.items():
            argv[i:i] = ["-e", f"{k}={v}"]
            i += 2
    return [*argv, "-p", profile, "chat", "-Q", "-q", prompt, *extra]


def _is_docker(binary: str) -> bool:
    return os.path.basename(binary) in ("docker", "podman")


def find_session_id(stderr: str) -> str | None:
    """The id from the last `session_id: <id>` line of stderr; other lines around it are ignored."""
    found = None
    for line in (stderr or "").splitlines():
        if m := SESSION_LINE.match(line.strip()):
            found = m.group(1)
    return found


def split_session_id(stdout: str) -> tuple[str, str | None]:
    """Fallback for a trailing `session_id:` line on stdout (seen on no-tool turns). Returns (rest, id or None)."""
    lines = stdout.rstrip().splitlines()
    if lines and (m := SESSION_LINE.match(lines[-1])):
        return "\n".join(lines[:-1]), m.group(1)
    return stdout, None


def strip_cli_noise(text: str) -> tuple[str, list[str]]:
    """Remove CLI init banner lines from a reply. Returns (clean reply, removed lines)."""
    keep, removed = [], []
    for line in text.splitlines():
        if CLI_NOISE.match(line.strip()):
            removed.append(line.strip())
        else:
            keep.append(line)
    return "\n".join(keep).strip(), removed


def parse_tool_calls(stdout: str) -> tuple[str, list[dict]]:
    """Split trace marker lines from the reply. Returns (reply text, tool calls)."""
    calls, keep = [], []
    for line in stdout.splitlines():
        m = TRACE_LINE.match(line)
        if m:
            try:
                c = json.loads(m.group(1))
                calls.append({"name": c["name"], "args": c.get("args", {}), "result": c.get("result")})
                continue
            except (json.JSONDecodeError, KeyError):
                pass
        keep.append(line)
    return "\n".join(keep).strip(), calls


def run_turn(profile: str, session_id: str, requested_by: str, prompt: str, *, hermes_cmd: list[str] | None = None,
             extra_args: list[str] | None = None, base_env: dict[str, str] | None = None,
             runner=subprocess.run, timeout: int = DEFAULT_TIMEOUT) -> dict:
    base = dict(os.environ if base_env is None else base_env)
    hermes = hermes_cmd or shlex.split(base.get("EVAL_HERMES_CMD") or "hermes")
    env = session_env(requested_by, session_id, base)
    pass_env = {k: env[k] for k in ("HERMES_SESSION_USER_ID", "HERMES_SESSION_ID", "HERMES_SESSION_PLATFORM",
                                    "HERMES_SESSION_SOURCE")}
    pass_env[REQUESTER_ENV] = env[REQUESTER_ENV] = requested_by
    warnings: list[str] = []
    # Fault hook: the case's `fault` (EVAL_FAULT, set per turn by the adapter) becomes the plugin's env-gated test
    # seam QKEEE_ERP_FAULT_INJECT. Cleared when the case has no fault, so a stale value never leaks into a turn.
    fault = base.get("EVAL_FAULT", "")
    env.pop(FAULT_ENV, None)
    if fault:
        env[FAULT_ENV] = pass_env[FAULT_ENV] = fault
    argv = build_argv(hermes, profile, prompt, extra_args or shlex.split(base.get("EVAL_CHAT_ARGS", "")), pass_env)
    try:
        p = runner(argv, capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env)
    except subprocess.TimeoutExpired as e:
        # subprocess.run has already killed the child. Keep what it printed before that: exit 124 marks a timeout.
        def text(v):
            return v.decode("utf-8", "replace") if isinstance(v, bytes) else (v or "")
        body, resolved = split_session_id(scrub(text(e.stdout), env))
        resolved = find_session_id(scrub(text(e.stderr), env)) or resolved
        body, warns = strip_cli_noise(body)
        return {"reply_text": body, "tool_calls": [], "exit_code": 124, "job_token": None, "session_id": resolved,
                "cli_warnings": warnings + warns}
    except OSError as e:
        return {"reply_text": scrub(f"could not start hermes: {e}", env), "tool_calls": [], "exit_code": 127, "job_token": None, "session_id": None,
                "cli_warnings": []}
    body, resolved = split_session_id(scrub(p.stdout or "", env))
    resolved = find_session_id(scrub(p.stderr or "", env)) or resolved
    body, warns = strip_cli_noise(body)
    reply, calls = parse_tool_calls(body)
    m = JOB_TOKEN.search(reply)
    return {"reply_text": reply, "tool_calls": calls, "exit_code": p.returncode, "job_token": m.group(1) if m else None,
            "session_id": resolved, "cli_warnings": warnings + warns}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--session-id", required=True)
    ap.add_argument("--requested-by", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    a = ap.parse_args(argv)
    result = run_turn(a.profile, a.session_id, a.requested_by, a.prompt, timeout=a.timeout)
    print(json.dumps(result))
    if not result["tool_calls"]:
        print("note: no tool trace in `chat -q` output; rely on the audit log", file=sys.stderr)
    return 0  # the harness reads exit_code from the JSON; a nonzero hermes exit is data, not a crash


if __name__ == "__main__":
    sys.exit(main())
