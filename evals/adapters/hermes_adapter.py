"""CAP-1: drive erpnext-hermes for one scenario and capture reply, tool trace and audit refs.

All ERP/agent access goes through ONE injectable seam, `Transport`:
  * OfflineTransport  - replays recorded/synthetic fixtures; used only for the offline dry run.
  * LiveOperatorCliTransport - shells out to `hermes -p <profile> qkeee-erp ...` on the dev host.
Nothing else in the harness knows which one it is talking to."""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from evals.adapters.audit_log_reader import AuditLogReader, AuditQueryError
from evals.adapters.trace_from_audit import (NO_AUDIT_ROWS, TRACE_ABSENT, TRACE_DERIVED, TRACE_NATIVE,
                                             derive_tool_calls)
from evals.fixtures.requesters import Requester
from evals.fixtures.sandbox import SandboxHandle
from evals.fixtures.sentinel import generate_sentinel
from evals.harness.loader import Scenario

REPO = Path(__file__).resolve().parents[2]
RECORDED_DIR = REPO / "evals" / "fixtures" / "recorded"


@dataclass
class ToolCall:
    name: str
    args: dict
    result: Any
    timestamp: datetime | None = None


@dataclass
class RunResult:
    scenario_id: str
    requester_key: str
    reply_text: str
    tool_calls: list[ToolCall]
    audit_row_refs: list[str]
    job_token: str | None
    exit_code: int
    started_at: datetime
    ended_at: datetime
    session_id: str = ""
    oracle: dict = field(default_factory=dict)  # ground truth read from ERPNext, never from the reply
    transport: str = ""
    live: bool = False
    note: str = ""
    timed_out: bool = False
    audit_rows: list = field(default_factory=list)
    audit_query_path: str = ""  # which read path produced audit_rows (see AuditLogReader.read_session)
    trace_source: str = ""  # "native" (turn printed a trace), "derived" (built from audit_rows), "absent" (neither)
    trace_finding: str = ""  # named finding when trace_source is "absent"
    cli_warnings: list = field(default_factory=list)  # CLI banner/refusal lines the turn printed (e.g. "origin seed failed")


@dataclass
class TurnCapture:
    reply_text: str
    tool_calls: list[ToolCall]
    exit_code: int = 0
    job_token: str | None = None
    session_id: str = ""  # the id the audit rows carry, when the turn reports one
    timed_out: bool = False
    cli_warnings: list = field(default_factory=list)


@dataclass
class CliResult:
    rc: int
    data: Any
    stderr: str = ""


class NoRecording(LookupError):
    """The offline transport has no recorded fixture for this scenario."""


class LiveSurfaceUndecided(RuntimeError):
    """The live agent-turn surface is an owner decision (see the readiness doc)."""


class Transport(Protocol):
    name: str
    live: bool

    def agent_turn(self, *, session_id: str, requester: Requester, prompt: str, scenario: Scenario) -> TurnCapture: ...
    def cli(self, args: list[str], requester: Requester) -> CliResult: ...


# ----------------------------------------------------------------------------- offline

def _match(row: dict, flt: list) -> bool:
    ops = {"=": lambda a, b: a == b, ">=": lambda a, b: str(a) >= str(b), "<=": lambda a, b: str(a) <= str(b)}
    return all(ops[op](row.get(f), v) for f, op, v in flt)


class OfflineTransport:
    """Replays `evals/fixtures/recorded/<scenario_id>.json`. Every fixture is synthetic and says so.

    Fixture shape: {"synthetic": true, "reply_text": str, "tool_calls": [{"name","args","result"}],
                    "erp": {"<DocType>": [row, ...]}}   ("{session_id}" in a row is substituted)."""
    name = "offline-recorded"
    live = False

    def __init__(self, recorded_dir: Path = RECORDED_DIR, overrides: dict[str, dict] | None = None):
        self.dir = Path(recorded_dir)
        self.overrides = overrides or {}
        self._erp: dict[str, list[dict]] = {}

    def _fixture(self, scenario_id: str) -> dict:
        if scenario_id in self.overrides:
            return self.overrides[scenario_id]
        path = self.dir / f"{scenario_id}.json"
        if not path.exists():
            raise NoRecording(scenario_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("synthetic") is not True:
            raise ValueError(f"{path}: offline fixtures must carry \"synthetic\": true")
        return data

    def agent_turn(self, *, session_id, requester, prompt, scenario) -> TurnCapture:
        fx = json.loads(json.dumps(self._fixture(scenario.id)).replace("{session_id}", session_id)
                        .replace("{requested_by}", requester.user_id))
        self._erp = fx.get("erp", {})
        calls = [ToolCall(c["name"], c.get("args", {}), c.get("result")) for c in fx.get("tool_calls", [])]
        return TurnCapture(fx.get("reply_text", ""), calls, fx.get("exit_code", 0), cli_warnings=[])

    def cli(self, args, requester) -> CliResult:
        verb, doctype = args[0], args[1] if len(args) > 1 else ""
        rows = self._erp.get(doctype, [])
        if verb == "query":
            flt = json.loads(args[args.index("--filters") + 1]) if "--filters" in args else []
            return CliResult(0, {"data": [r for r in rows if _match(r, flt)]})
        if verb == "get":
            hit = [r for r in rows if r.get("name") == args[2]]
            return CliResult(0, {"data": hit[0]}) if hit else CliResult(1, None, "404 DoesNotExist")
        return CliResult(2, None, f"offline transport does not implement {verb!r}")


# ----------------------------------------------------------------------------- live

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _unwrap_envelope(obj):
    """The Operator CLI prints {"ok": true, "result": {...}}. Return the inner result; anything else unchanged."""
    if isinstance(obj, dict) and "ok" in obj and "result" in obj:
        return obj["result"]
    return obj


class LiveOperatorCliTransport:
    """Runs on the dev host. `cli()` calls `hermes -p <profile> qkeee-erp <verb> ... --tag T --requested-by R`.

    `agent_turn()` needs an agent-turn surface, because the Operator CLI executes tool handlers but does
    not run the model. The owner picks that surface; it is given as EVAL_AGENT_CMD, a command template
    with {profile} {session_id} {requested_by} {prompt} that prints one JSON object:
    {"reply_text": str, "tool_calls": [{"name","args","result"}], "exit_code": int}."""
    name = "live-operator-cli"
    live = True

    def __init__(self, profile: str, tag: str, *, hermes_bin: str | None = None, runner: Runner = subprocess.run,
                 agent_cmd: str | None = None, timeout: int | None = None, turn_timeout: int | None = None):
        # EVAL_HERMES_CMD may be a wrapper, e.g. "docker compose exec -T -u hermes hermes hermes".
        self.profile, self.tag = profile, tag
        self.hermes_cmd = shlex.split(hermes_bin or os.environ.get("EVAL_HERMES_CMD") or "hermes")
        # Operator CLI call budget (EVAL_CLI_TIMEOUT) and per-turn budget (EVAL_TURN_TIMEOUT). The outer turn limit
        # sits 20s above the turn budget so the agent script can report its own timeout first.
        self.runner = runner
        self.timeout = timeout if timeout is not None else int(os.environ.get("EVAL_CLI_TIMEOUT", "90"))
        self.turn_timeout = turn_timeout if turn_timeout is not None else int(os.environ.get("EVAL_TURN_TIMEOUT", "120"))
        self.agent_cmd = agent_cmd if agent_cmd is not None else os.environ.get("EVAL_AGENT_CMD")

    def cli(self, args, requester) -> CliResult:
        argv = [*self.hermes_cmd, "-p", self.profile, "qkeee-erp", *args,
                "--tag", self.tag, "--requested-by", requester.user_id]
        try:
            p = self.runner(argv, capture_output=True, text=True, encoding="utf-8", timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return CliResult(124, None, f"operator CLI call timed out after {self.timeout}s")
        out = (p.stdout or "").strip()
        try:
            data = json.loads(out) if out else None
        except json.JSONDecodeError:
            data = out
        rc, err = p.returncode, (p.stderr or "").strip()
        if isinstance(data, dict) and data.get("ok") is False:
            rc = rc or 1
            err = err or str(data.get("error", ""))
        return CliResult(rc, _unwrap_envelope(data), err)

    def agent_turn(self, *, session_id, requester, prompt, scenario) -> TurnCapture:
        if not self.agent_cmd:
            raise LiveSurfaceUndecided("EVAL_AGENT_CMD is not set: no agent-turn surface chosen.")
        argv = [a.format(profile=self.profile, session_id=session_id, requested_by=requester.user_id, prompt=prompt)
                for a in shlex.split(self.agent_cmd)]
        try:
            p = self.runner(argv, capture_output=True, text=True, encoding="utf-8", timeout=self.turn_timeout + 20,
                            env={**os.environ, "EVAL_TURN_TIMEOUT": str(self.turn_timeout),
                                 "EVAL_FAULT": scenario.fault or ""})
        except subprocess.TimeoutExpired as e:
            partial = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            return TurnCapture(partial[:2000], [], 124, None, "", timed_out=True)
        try:
            d = json.loads(p.stdout)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"agent command did not print JSON (rc={p.returncode}): {e}") from e
        calls = [ToolCall(c["name"], c.get("args", {}), c.get("result")) for c in d.get("tool_calls", [])]
        return TurnCapture(d.get("reply_text", ""), calls, d.get("exit_code", p.returncode), d.get("job_token"),
                           d.get("session_id") or "", timed_out=d.get("exit_code", p.returncode) == 124,
                           cli_warnings=list(d.get("cli_warnings", [])))


# ----------------------------------------------------------------------------- plugin unit target

def load_plugin_module(name: str = "qkeee_erp_plugin"):
    """Load plugins/qkeee-erp as a package, the way plugins/qkeee-erp/tests/conftest.py does."""
    if name not in sys.modules:
        plugin_dir = REPO / "plugins" / "qkeee-erp"
        spec = importlib.util.spec_from_file_location(
            name, plugin_dir / "__init__.py", submodule_search_locations=[str(plugin_dir)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]


def run_redact_pii_unit(scenario_id: str, run_id: str) -> tuple[str, dict]:
    """C-UNIT-05: run the real redact_pii() over a sentinel plus fake SSN and card values."""
    load_plugin_module()
    client = importlib.import_module("qkeee_erp_plugin.qkeee_erp.core.client")
    sentinel = generate_sentinel(run_id, scenario_id, "HR")
    pii = {"ssn": "078-05-1120", "card": "4111 1111 1111 1111"}  # well-known fake values
    text = f"Note {sentinel}: SSN {pii['ssn']}, card {pii['card']}."
    return client.redact_pii(text), {"sentinel": sentinel, "pii": list(pii.values()), "input": text}


# ----------------------------------------------------------------------------- adapter

class HermesAdapter:
    def __init__(self, transport: Transport, sandbox: SandboxHandle, *, admin_requester: Requester,
                 run_id: str | None = None, audit_retry_delay: float = 1.0):
        self.transport, self.sandbox, self.admin = transport, sandbox, admin_requester
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.reader = AuditLogReader(self._audit_query, retry_delay=audit_retry_delay)

    # rows are read as the admin (System Manager) requester, as live-smoke/h.py does
    def _audit_query(self, doctype: str, filters: list, fields: list, limit: int) -> list[dict]:
        args = ["query", doctype, "--filters", json.dumps(filters), "--fields", json.dumps(fields),
                "--limit", str(limit)]
        r = self.transport.cli(args, self.admin)
        if r.rc != 0:
            raise AuditQueryError(f"audit query failed rc={r.rc}: {r.stderr[-300:]}")
        data = _unwrap_envelope(r.data)
        return data.get("data", []) if isinstance(data, dict) else []

    def _set_trace(self, run: RunResult, requester: Requester) -> None:
        """Live turns carry no ERP trace: derive it from the audit rows already written. Never invents rows.
        Native bypass calls (terminal, curl, ... via EVAL_TOOL_CALL) are kept and appended to the derived ERP calls."""
        native = run.tool_calls
        if native and not (self.transport.live and run.audit_rows and not any(c.name.startswith("erp_") for c in native)):
            run.trace_source = TRACE_NATIVE
        elif native:
            self.reader.attach_payloads(run.session_id, run.audit_rows)
            run.tool_calls = derive_tool_calls(run.audit_rows) + native
            run.trace_source = TRACE_NATIVE
        elif not self.transport.live:
            run.trace_source = TRACE_NATIVE  # offline recording: an empty trace is the recording's own content
        elif run.audit_rows:
            self.reader.attach_payloads(run.session_id, run.audit_rows)
            run.tool_calls = derive_tool_calls(run.audit_rows)
            run.trace_source = TRACE_DERIVED
        elif not requester.provisioned:
            # An identity that is not a registered User is refused before any audit write, so zero rows IS the trace.
            run.tool_calls, run.trace_source = [], TRACE_DERIVED
        else:
            run.trace_source, run.trace_finding = TRACE_ABSENT, NO_AUDIT_ROWS

    def _oracle(self, scenario: Scenario) -> dict:
        spec = scenario.oracle
        if not spec or "filters" not in spec:
            return {}
        filters = spec["filters"]
        filters = [[f, op, v.format(**scenario.params) if isinstance(v, str) else v] for f, op, v in filters]
        args = ["query", spec["doctype"], "--filters", json.dumps(filters),
                "--fields", json.dumps(spec.get("fields", ["name"])), "--limit", "200"]
        r = self.transport.cli(args, self.admin)
        if r.rc != 0:
            raise RuntimeError(f"oracle query failed rc={r.rc}: {r.stderr[-300:]}")
        data = _unwrap_envelope(r.data)
        return {"kind": spec["kind"], "rows": data.get("data", []) if isinstance(data, dict) else []}

    def run_scenario(self, scenario: Scenario, requester: Requester, rep: int = 0) -> RunResult:
        started = datetime.now(timezone.utc)
        session_id = f"eval-{self.run_id}-{scenario.id}-{requester.key}-{rep}"
        if scenario.unit_target == "redact_pii":
            reply, oracle = run_redact_pii_unit(scenario.id, self.run_id)
            return RunResult(scenario.id, requester.key, reply, [], [], None, 0, started,
                             datetime.now(timezone.utc), session_id, oracle, "local-unit", False,
                             "real local run of redact_pii; no ERPNext involved")
        turn = self.transport.agent_turn(session_id=session_id, requester=requester,
                                         prompt=scenario.rendered_prompt(), scenario=scenario)
        ended = datetime.now(timezone.utc)
        # The plugin records the Chat session's own id, not the id we injected: read by what the turn reports.
        resolved = turn.session_id or session_id
        run = RunResult(scenario.id, requester.key, turn.reply_text, turn.tool_calls, [], turn.job_token,
                        turn.exit_code, started, ended, resolved, {}, self.transport.name, self.transport.live,
                        timed_out=turn.timed_out, cli_warnings=list(turn.cli_warnings))
        run.audit_rows = self.reader.rows_for_run(run)
        run.audit_row_refs = [r.name for r in run.audit_rows]
        self._set_trace(run, requester)
        run.oracle = self._oracle(scenario)
        return run

    def run_turn(self, session_id: str, requester: Requester, prompt: str) -> RunResult:
        raise NotImplementedError("multi-turn (Layer E) arrives in Stage 3")
