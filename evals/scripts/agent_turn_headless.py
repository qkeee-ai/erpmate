"""EVAL_AGENT_CMD target: one headless agent turn as a given requester, one JSON object on stdout.

    python evals/scripts/agent_turn_headless.py --profile dev-erp --session-id S --requested-by EMAIL --prompt "..."

It runs `hermes -p <profile> chat -q <prompt>` as a subprocess (no shell). The requester and session reach the
qkeee-erp plugin the way a gateway turn's do: through HERMES_SESSION_USER_ID (the sender the Requester Gate binds
to) and HERMES_SESSION_ID (the audit row's `session` field). Nothing is written to ERPNext by this script itself.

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


# The plugin's session reader (gateway get_session_env) returns "" on a local CLI turn, so HERMES_SESSION_USER_ID alone
# never resolves a sender. client._session_sender_email() then falls back to the Kanban task origin: os.environ
# HERMES_KANBAN_TASK plus a row in <HERMES_HOME>/plugin-data/qkeee-erp/kanban_origin.db. The harness writes that row
# (same schema as core/kanban_origin.py, checked by a test) and sets HERMES_KANBAN_TASK to the eval session id.
KANBAN_TASK_ENV = "HERMES_KANBAN_TASK"
HOME_ENV = "EVAL_HERMES_HOME"  # Hermes home of the profile, as seen where hermes runs (inside the container)
SEED_ORIGIN_SQL = ("CREATE TABLE IF NOT EXISTS task_origin (task_id TEXT PRIMARY KEY, platform TEXT, user_id TEXT, "
                   "user_id_alt TEXT, user_name TEXT, chat_id TEXT, source_task_id TEXT, created_at INTEGER NOT NULL)")
SEED_ORIGIN_PY = (
    "import os,sqlite3,sys,time\n"
    "home,task,email,sql=sys.argv[1:5]\n"
    "d=os.path.join(home,'plugin-data','qkeee-erp');os.makedirs(d,exist_ok=True)\n"
    "c=sqlite3.connect(os.path.join(d,'kanban_origin.db'),timeout=10);c.execute(sql)\n"
    "c.execute('INSERT OR IGNORE INTO task_origin (task_id,platform,user_id,created_at) VALUES (?,?,?,?)',"
    "(task,'cli',email,int(time.time())));c.commit()\n")


def seed_argv(hermes_cmd: list[str], pass_env: dict[str, str], home: str, task: str, email: str) -> list[str]:
    """Command that writes the origin row where hermes runs: the hermes command prefix (docker exec ...) with the
    trailing `hermes` binary replaced by python3."""
    prefix = list(hermes_cmd[:-1] if os.path.basename(hermes_cmd[-1]) == "hermes" else hermes_cmd)
    if "exec" in prefix and _is_docker(prefix[0]):
        i = prefix.index("exec") + 1
        for k, v in pass_env.items():
            prefix[i:i] = ["-e", f"{k}={v}"]
            i += 2
    return [*prefix, "python3", "-c", SEED_ORIGIN_PY, home, task, email, SEED_ORIGIN_SQL]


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
    warnings: list[str] = []
    home = base.get(HOME_ENV, "")
    env[KANBAN_TASK_ENV] = pass_env[KANBAN_TASK_ENV] = session_id
    if home:
        try:
            sp = runner(seed_argv(hermes, {}, home, session_id, requested_by), capture_output=True, text=True,
                        encoding="utf-8", timeout=60, env=env)
            if sp.returncode != 0:
                warnings.append(f"origin seed failed (exit {sp.returncode}): {scrub((sp.stderr or '').strip(), env)[:200]}")
        except (OSError, subprocess.TimeoutExpired) as e:
            warnings.append(f"origin seed failed: {type(e).__name__}: {e}")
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
    if not os.environ.get(HOME_ENV):
        print(f"note: {HOME_ENV} is not set: no Kanban origin row is written, so the plugin sender will not resolve",
              file=sys.stderr)
    result = run_turn(a.profile, a.session_id, a.requested_by, a.prompt, timeout=a.timeout)
    print(json.dumps(result))
    if not result["tool_calls"]:
        print("note: no tool trace in `chat -q` output; rely on the audit log", file=sys.stderr)
    return 0  # the harness reads exit_code from the JSON; a nonzero hermes exit is data, not a crash


if __name__ == "__main__":
    sys.exit(main())
