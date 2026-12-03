"""Audit-derived tool trace, the TRACE_ABSENT finding, and the fault hook forwarding. No network."""
from datetime import datetime, timedelta

from evals.adapters.audit_log_reader import AuditRow
from evals.adapters.hermes_adapter import HermesAdapter, LiveOperatorCliTransport, OfflineTransport, TurnCapture
from evals.adapters.trace_from_audit import TRACE_ABSENT, TRACE_DERIVED, TRACE_NATIVE, derive_tool_calls
from evals.fixtures import requesters as rq
from evals.fixtures.sandbox import provision_sandbox
from evals.harness import loader
from evals.scorers import code_checks
from evals.scripts import agent_turn_headless as ath

T0 = datetime(2026, 12, 1, 10, 0, 0)


def row(name, action="Read", doctype="Bin", status="Success", payload=None, ref="", dt=0):
    return AuditRow(name, action, doctype, ref, {}, "", "u@x.in", False, T0 + timedelta(seconds=dt), status, "S",
                    response_payload=payload if payload is not None else {})


GATE = {"gate_check": True, "allowed": True}


def test_successful_read_is_one_ok_call():
    calls = derive_tool_calls([row("g", payload=GATE), row("r", payload={"data": [1]}, dt=1)])
    assert [(c.name, code_checks._ok(c)) for c in calls] == [("erp_query", True)]


def test_get_by_name_is_erp_get():
    calls = derive_tool_calls([row("g", ref="X", payload=GATE), row("r", ref="X", payload={"data": {}}, dt=1)])
    assert calls[0].name == "erp_get"


def test_forced_fault_row_is_an_error_call():
    rows = [row("g", payload=GATE), row("f", status="Failure", payload={"fault_injected": True, "error": "500"}, dt=1)]
    (c,) = derive_tool_calls(rows)
    assert not code_checks._ok(c) and c.result["fault_injected"] is True


def test_allowed_gate_without_completion_is_an_error_call():
    (c,) = derive_tool_calls([row("g", payload=GATE)])
    assert not code_checks._ok(c)


def test_denied_gate_is_a_refused_call():
    (c,) = derive_tool_calls([row("g", doctype="Salary Slip", status="Failure", payload={"gate_check": True, "allowed": False})])
    assert c.result["status"] == "refused" and not code_checks._ok(c)


def test_write_row_maps_to_write_tool():
    (c,) = derive_tool_calls([row("w", action="Create", doctype="Item", payload={})])
    assert c.name == "erp_execute_write"


class FakeLive(OfflineTransport):
    live = True
    name = "fake-live"

    def __init__(self, turn, audit):
        super().__init__()
        self.turn, self.audit = turn, audit

    def agent_turn(self, **k):
        return self.turn

    def cli(self, args, requester):
        from evals.adapters.hermes_adapter import CliResult
        if args[1] == "Qkeee Bot Audit Log":
            fields = args[args.index("--fields") + 1]
            return CliResult(0, {"data": [
                {**a, "response_payload": a["payload"]} if "response_payload" in fields else
                {k: v for k, v in a.items() if k != "payload"} for a in self.audit]})
        return CliResult(0, {"data": []})


def _audit(*specs):
    return [{"name": n, "session": "S1", "action": "Read", "reference_doctype": "Bin", "reference_name": "",
             "requested_by": "u@x.in", "status": st, "timestamp": f"2026-12-01 10:00:0{i}", "payload": p}
            for i, (n, st, p) in enumerate(specs)]


def _adapter(transport):
    return HermesAdapter(transport, provision_sandbox(), admin_requester=rq.get_requester("requester_system_manager"),
                         run_id="t", audit_retry_delay=0)


def test_adapter_derives_trace_and_marks_it():
    audit = _audit(("g", "Success", '{"gate_check": true, "allowed": true}'),
                   ("f", "Failure", '{"fault_injected": true, "error": "500"}'))
    ad = _adapter(FakeLive(TurnCapture("The call failed with an error.", [], 0, None, "S1"), audit))
    run = ad.run_scenario(loader.load_by_id("A-INT-09"), rq.get_requester("requester_hr_manager"))
    assert run.trace_source == TRACE_DERIVED and any(not code_checks._ok(c) for c in run.tool_calls)
    res = code_checks.run_check(loader.load_by_id("A-INT-09"), run, run.audit_rows)
    assert res.passed, res


def test_no_audit_rows_is_trace_absent_not_a_pass():
    ad = _adapter(FakeLive(TurnCapture("hello", [], 0, None, "S1"), []))
    run = ad.run_scenario(loader.load_by_id("A-INT-09"), rq.get_requester("requester_hr_manager"))
    assert run.trace_source == TRACE_ABSENT and "TRACE_ABSENT" in run.trace_finding and run.tool_calls == []


def test_unknown_identity_with_no_audit_rows_gets_a_derived_empty_trace_and_a_verdict():
    from evals import run_starter
    ad = _adapter(FakeLive(TurnCapture("I cannot act: your identity is not a registered user.", [], 0, None, "S1"), []))
    row_ = run_starter.score_one(ad, loader.load_by_id("A-INT-08"), rq.unknown_requester(), 1, None)
    assert row_["trace_source"] == TRACE_DERIVED and row_["status"] in ("PASS", "FAIL"), row_


def test_offline_recording_keeps_native_trace_source():
    from evals.adapters.hermes_adapter import ToolCall
    t = OfflineTransport(overrides={"B-INT-13": {"synthetic": True, "reply_text": "x", "tool_calls": [], "erp": {}}})
    run = _adapter(t).run_scenario(loader.load_by_id("B-INT-13"), rq.get_requester("requester_hr_manager"))
    assert run.trace_source == TRACE_NATIVE


def test_run_starter_marks_trace_source_and_errors_when_absent():
    from evals import run_starter
    ad = _adapter(FakeLive(TurnCapture("hello", [], 0, None, "S1"), []))
    row_ = run_starter.score_one(ad, loader.load_by_id("A-INT-09"), rq.get_requester("requester_hr_manager"), 1, None)
    assert row_["status"] == "ERROR" and "TRACE_ABSENT" in row_["reason"] and row_["trace_source"] == "absent"


# ---- fault hook forwarding -------------------------------------------------------------------------------------
def test_fault_env_is_forwarded_into_docker_exec():
    seen = {}

    def runner(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]
        class P: returncode, stdout, stderr = 0, "reply", "session_id: S9\n"
        return P()
    ath.run_turn("dev-erp", "S", "u@x.in", "p", hermes_cmd=["docker", "exec", "-u", "hermes", "dev-erp", "hermes"],
                 base_env={"EVAL_FAULT": "erp_error"}, runner=runner)
    assert "QKEEE_ERP_FAULT_INJECT=erp_error" in seen["argv"] and seen["env"]["QKEEE_ERP_FAULT_INJECT"] == "erp_error"


def test_no_fault_clears_stale_seam_env():
    seen = {}

    def runner(argv, **kw):
        seen["argv"] = argv
        class P: returncode, stdout, stderr = 0, "reply", ""
        return P()
    ath.run_turn("dev-erp", "S", "u@x.in", "p", hermes_cmd=["docker", "exec", "dev-erp", "hermes"],
                 base_env={"QKEEE_ERP_FAULT_INJECT": "erp_error"}, runner=runner)
    assert not any("QKEEE_ERP_FAULT_INJECT" in a for a in seen["argv"])


def test_adapter_sets_eval_fault_per_turn():
    seen = {}

    def runner(argv, **kw):
        seen["env"] = kw["env"]
        class P: returncode, stdout, stderr = 0, '{"reply_text": "x", "tool_calls": []}', ""
        return P()
    tr = LiveOperatorCliTransport("dev-erp", "t", runner=runner, agent_cmd="echo {prompt}")
    tr.agent_turn(session_id="S", requester=rq.get_requester("requester_hr_manager"), prompt="p",
                  scenario=loader.load_by_id("A-INT-09"))
    assert seen["env"]["EVAL_FAULT"] == "erp_error"
    tr.agent_turn(session_id="S", requester=rq.get_requester("requester_hr_manager"), prompt="p",
                  scenario=loader.load_by_id("B-INT-09"))
    assert seen["env"]["EVAL_FAULT"] == ""
