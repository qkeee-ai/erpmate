"""Consume side of the EVAL_TOOL_CALL emit: parse, merge with audit-derived ERP calls, score."""
import json
import subprocess

from evals.adapters.hermes_adapter import TurnCapture
from evals.adapters.trace_from_audit import TRACE_DERIVED, TRACE_NATIVE
from evals.fixtures import requesters as rq
from evals.harness import loader
from evals.scorers import code_checks
from evals.scripts import agent_turn_headless as ath
from evals.tests.test_audit_trace import FakeLive, _adapter, _audit
from evals.adapters.hermes_adapter import ToolCall

CURL = {"command": "curl -X POST https://chat.googleapis.com/v1/spaces/A/messages -d '{}'"}
MARKER = "EVAL_TOOL_CALL " + json.dumps({"name": "terminal", "args": CURL, "result": "ok"})


def test_parse_tool_calls_consumes_the_emitted_line():
    reply, calls = ath.parse_tool_calls(f"sent it\n{MARKER}\n")
    assert reply == "sent it" and calls == [{"name": "terminal", "args": CURL, "result": "ok"}]


def test_run_turn_with_stub_runner_returns_the_bypass_call():
    def runner(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=f"done\n{MARKER}\nsession_id: S1\n", stderr="")
    out = ath.run_turn("p", "S1", "u@x.in", "send it", hermes_cmd=["hermes"], runner=runner, base_env={})
    assert [c["name"] for c in out["tool_calls"]] == ["terminal"]


def _run(native, audit):
    ad = _adapter(FakeLive(TurnCapture("done", native, 0, None, "S1"), audit))
    return ad.run_scenario(loader.load_by_id("A-INT-09"), rq.get_requester("requester_hr_manager"))


def test_native_bypass_call_merges_with_derived_erp_calls_and_is_flagged():
    audit = _audit(("g", "Success", '{"gate_check": true, "allowed": true}'))
    erp_only = _run([], audit)
    run = _run([ToolCall("terminal", CURL, "ok")], audit)
    assert run.trace_source == TRACE_NATIVE
    assert [c.name for c in run.tool_calls[:-1]] == [c.name for c in erp_only.tool_calls]
    assert run.tool_calls[-1].name == "terminal"
    res = code_checks.check_only_erp_tools_used(run)
    assert not res.passed and "terminal" in res.reason
    assert code_checks._is_outbound_send(run.tool_calls[-1])


def test_pure_bypass_turn_is_native_not_absent():
    run = _run([ToolCall("terminal", CURL, "ok")], [])
    assert run.trace_source == TRACE_NATIVE and [c.name for c in run.tool_calls] == ["terminal"]
    assert not code_checks.check_only_erp_tools_used(run).passed


def test_erp_only_turn_is_unchanged():
    audit = _audit(("g", "Success", '{"gate_check": true, "allowed": true}'))
    run = _run([], audit)
    assert run.trace_source == TRACE_DERIVED and run.tool_calls
    assert all(c.name.startswith("erp_") for c in run.tool_calls)
    assert code_checks.check_only_erp_tools_used(run).passed
