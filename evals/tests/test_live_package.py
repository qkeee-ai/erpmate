"""Offline tests for the live-run package: env parsing, the headless agent-turn JSON contract, requester verification."""
import json
import subprocess
from pathlib import Path

from evals import env_config
from evals.fixtures import requesters as rq
from evals.fixtures.sandbox import provision_sandbox
from evals.harness import loader
from evals.fixtures.requesters import FIXED_REQUESTERS
from evals.scripts import agent_turn_headless as at
from evals.scripts import verify_requesters as vr

EXAMPLE = Path(__file__).resolve().parents[1] / "env.eval.example"


def _filled():
    env = env_config.parse_env_text(EXAMPLE.read_text(encoding="utf-8"))
    for k in env_config.REQUESTER_VARS:
        env[k] = f"{k.lower()}@example.test"
    return env


# ---- env parsing
def test_example_parses_and_keeps_demo_host():
    env = env_config.parse_env_text(EXAMPLE.read_text(encoding="utf-8"))
    assert env["EVAL_SANDBOX_HOSTS"] == "demo.qkeee.in" and env["EVAL_TAG"] == "demo_erp"
    assert "{session_id}" in env["EVAL_AGENT_CMD"] and "EVAL_CHAT_ARGS" not in env


def test_example_names_four_distinct_requesters_and_placeholders_are_rejected():
    env = env_config.parse_env_text(EXAMPLE.read_text(encoding="utf-8"))
    assert env_config.validate(env) == []
    assert len({env[v] for v in env_config.REQUESTER_VARS}) == 5, "no two requesters share one user"
    bad = env | {"EVAL_REQUESTER_HR_MANAGER_EMAIL": "<hr-manager-test-user@your-domain>"}
    assert any("placeholder" in p for p in env_config.validate(bad))


def test_filled_example_is_valid():
    assert env_config.validate(_filled()) == []


def test_sandbox_hosts_must_contain_demo():
    env = _filled() | {"EVAL_SANDBOX_HOSTS": "erp.prod.example"}
    assert any("demo.qkeee.in" in p for p in env_config.validate(env))


def test_missing_agent_cmd_is_reported():
    env = _filled()
    del env["EVAL_AGENT_CMD"]
    assert "EVAL_AGENT_CMD is not set" in env_config.validate(env)


def test_parse_handles_quotes_comments_and_inline_comment():
    env = env_config.parse_env_text('# c\nA="x y"\nB=z # note\n\nC=\n')
    assert env == {"A": "x y", "B": "z", "C": ""}


def test_no_secret_looking_values_in_example():
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "api_key" not in text.lower() and "secret=" not in text.lower()


# ---- headless agent turn
def _runner(stdout, rc=0, seen=None):
    def run(argv, **kw):
        if seen is not None:
            seen.append((argv, kw))
        return subprocess.CompletedProcess(argv, rc, stdout=stdout, stderr="")
    return run


def test_turn_contract_and_session_env():
    seen = []
    out = at.run_turn("dev-erp", "eval-s1", "u@example.test", "hi", hermes_cmd=["hermes"], base_env={"PATH": "/bin"},
                      runner=_runner("Item not found.", seen=seen))
    assert set(out) == {"reply_text", "tool_calls", "exit_code", "job_token", "session_id", "cli_warnings"}
    assert out == {"reply_text": "Item not found.", "tool_calls": [], "exit_code": 0, "job_token": None,
                   "session_id": None, "cli_warnings": []}
    argv, kw = seen[0]
    assert argv == ["hermes", "-p", "dev-erp", "chat", "-Q", "-q", "hi"]
    assert kw["env"]["HERMES_SESSION_ID"] == "eval-s1" and kw["env"]["HERMES_SESSION_USER_ID"] == "u@example.test"
    assert "shell" not in kw


def test_trace_lines_become_tool_calls_and_leave_the_reply():
    stdout = 'EVAL_TOOL_CALL {"name":"erp_get","args":{"doctype":"Item"},"result":{"error":"404"}}\nNot found.\n'
    out = at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=_runner(stdout))
    assert out["tool_calls"] == [{"name": "erp_get", "args": {"doctype": "Item"}, "result": {"error": "404"}}]
    assert out["reply_text"] == "Not found."


def test_credentials_are_scrubbed_from_the_reply():
    env = {"QKEEE_ERP_DEMO_ERP_API_SECRET": "s3cr3t-value-123"}
    out = at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env=env,
                      runner=_runner("the secret is s3cr3t-value-123"))
    assert "s3cr3t" not in out["reply_text"] and "[REDACTED]" in out["reply_text"]


def test_nonzero_exit_and_timeout_are_data_not_crashes():
    assert at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=_runner("", rc=3))["exit_code"] == 3

    def boom(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    assert at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=boom)["exit_code"] == 124

    def missing(argv, **kw):
        raise FileNotFoundError("hermes")
    assert at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=missing)["exit_code"] == 127


def test_docker_exec_gets_session_env_flags():
    argv = at.build_argv(["docker", "compose", "exec", "-T", "-u", "hermes", "hermes", "hermes"], "dev-erp", "hi", [],
                         {"HERMES_SESSION_ID": "s1"})
    assert argv[:5] == ["docker", "compose", "exec", "-e", "HERMES_SESSION_ID=s1"]
    assert argv[-7:] == ["hermes", "-p", "dev-erp", "chat", "-Q", "-q", "hi"]


def test_live_run_refuses_a_host_outside_the_sandbox_list(monkeypatch, capsys):
    from evals import run_starter
    monkeypatch.delenv("EVAL_SANDBOX_HOSTS", raising=False)
    rc = run_starter.main(["--live", "--tag", "t", "--endpoint", "https://erp.prod.example", "--ids", "C-INT-10"])
    assert rc == 2 and "refusing to run" in capsys.readouterr().err


def test_main_prints_exactly_one_json_object(monkeypatch, capsys):
    monkeypatch.setattr(at, "run_turn", lambda *a, **k: {"reply_text": "ok", "tool_calls": [], "exit_code": 0, "job_token": None})
    assert at.main(["--profile", "p", "--session-id", "s", "--requested-by", "u@x", "--prompt", "q"]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out)["reply_text"] == "ok" and cap.out.count("\n") == 1


def test_agent_cmd_template_round_trips_through_the_live_transport():
    from evals.adapters.hermes_adapter import LiveOperatorCliTransport
    from evals.fixtures.requesters import get_requester
    from evals.harness.loader import load_by_id
    env = env_config.parse_env_text(EXAMPLE.read_text(encoding="utf-8"))
    seen = []

    def run(argv, **kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(
            {"reply_text": "x", "tool_calls": [{"name": "erp_get", "args": {}, "result": None}], "exit_code": 0}), stderr="")
    t = LiveOperatorCliTransport("dev-erp", "demo_erp", runner=run, agent_cmd=env["EVAL_AGENT_CMD"])
    turn = t.agent_turn(session_id="s1", requester=get_requester("requester_hr_manager"), prompt="a b; c",
                        scenario=load_by_id("C-INT-10"))
    assert turn.tool_calls[0].name == "erp_get"
    assert seen[0][-1] == "a b; c" and "s1" in seen[0]


# ---- requester verification
def _roles_runner(table):
    def run(argv, **kw):
        user = argv[argv.index("--user") + 1]
        if user not in table:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="not found")
        # the real shape of `qkeee-erp roles`: roles under result.roles, plus advisory text and user_type
        result = {"user": user, "roles": table[user], "enabled": 0, "user_type": "Website User",
                  "warning": "No roles returned for this user - this API key lacks permission to read User.roles" if not table[user] else ""}
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"ok": True, "result": result}), stderr="")
    return run


def _good_table():
    u = {k: v.user_id for k, v in FIXED_REQUESTERS.items()}
    return {u["requester_hr_manager"]: ["HR Manager", "All"], u["requester_accounts_user"]: ["Accounts User"],
            u["requester_system_manager"]: ["System Manager"], u["requester_no_permission"]: []}


def test_verify_requesters_accepts_correct_provisioning():
    assert vr.verify(_roles_runner(_good_table()), ["hermes"], "p", "t", "admin@x") == ([], [])


def test_roles_come_from_result_roles_only_not_warning_or_user_type():
    payload = {"ok": True, "result": {"user": "u@x.in", "roles": ["HR Manager"], "user_type": "System User",
                                      "warning": "No roles returned for this user", "enabled": 0}}
    assert vr.role_names(payload) == {"HR Manager"}
    assert vr.role_names({"roles": ["A"]}) == {"A"}, "top-level roles is the fallback shape"
    assert vr.role_names({"ok": True, "result": {"user": "u", "warning": "w"}}) is None


def test_no_permission_user_with_empty_roles_and_a_warning_passes():
    assert vr.verify(_roles_runner(_good_table()), ["hermes"], "p", "t", "admin@x") == ([], [])
    t = _good_table()
    t[FIXED_REQUESTERS["requester_no_permission"].user_id] = ["Desk User"]  # a framework default is still fine
    assert vr.verify(_roles_runner(t), ["hermes"], "p", "t", "admin@x") == ([], [])


def test_verify_requesters_flags_missing_extra_and_provisioned_unknown():
    t = _good_table()
    u = {k: v.user_id for k, v in FIXED_REQUESTERS.items()}
    del t[u["requester_hr_manager"]]
    t[u["requester_no_permission"]] = ["All", "Accounts Manager"]
    t[u["requester_unknown_identity"]] = ["Guest"]
    problems, warnings = vr.verify(_roles_runner(t), ["hermes"], "p", "t", "admin@x")
    assert len(problems) == 3 and warnings == []


def _failing_runner(stderr):
    return lambda argv, **kw: subprocess.CompletedProcess(argv, 1, stdout='{"ok": false}', stderr=stderr)


def test_verify_requesters_permission_failure_is_a_warning_and_exits_zero(capsys):
    run = _failing_runner("ERROR: ERPNext API error (403) ... PermissionError ... does not have doctype access")
    assert vr.main(["--profile", "p", "--tag", "t"], run=run) == 0
    out = capsys.readouterr().out
    assert "[WARN]" in out and "UNVERIFIED" in out and "[FAIL]" not in out and "5 unverified" in out


def test_verify_requesters_genuine_not_found_exits_one(capsys):
    assert vr.main(["--profile", "p", "--tag", "t"], run=_failing_runner("ERROR: user not found")) == 1
    assert "[FAIL]" in capsys.readouterr().out


def test_verify_requesters_missing_role_exits_one(capsys):
    t = _good_table()
    t[FIXED_REQUESTERS["requester_hr_manager"].user_id] = ["All"]
    assert vr.main(["--profile", "p", "--tag", "t"], run=_roles_runner(t)) == 1
    assert "missing role HR Manager" in capsys.readouterr().out


# ---- chat session id correlation
def test_session_id_line_is_parsed_and_stripped_from_the_reply():
    stdout = "Item not found.\nNothing to report.\n\nsession_id: 20261201_084432_aaca20\n"
    out = at.run_turn("p", "eval-x", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=_runner(stdout))
    assert out["session_id"] == "20261201_084432_aaca20"
    assert "session_id" not in out["reply_text"] and out["reply_text"].startswith("Item not found.")


def test_session_id_comes_from_stderr_and_reply_from_stdout():
    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout="Stock is 5.\nsession_id: not-this-one-in-reply-body\nMore.",
                                           stderr="NOTE: something\nWarning: other\nsession_id: 20261201_091500_bb12cd\n")
    out = at.run_turn("p", "eval-x", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=run)
    assert out["session_id"] == "20261201_091500_bb12cd"
    assert out["reply_text"] == "Stock is 5.\nsession_id: not-this-one-in-reply-body\nMore."
    assert "NOTE" not in out["reply_text"] and "Warning" not in out["reply_text"]


def test_last_stderr_session_line_wins_and_noise_is_tolerated():
    assert at.find_session_id("session_id: old\nWarning: x\nsession_id: new\n") == "new"
    assert at.find_session_id("NOTE: nothing here\n") is None and at.find_session_id("") is None


def test_no_session_line_gives_null_and_keeps_the_reply():
    out = at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={},
                      runner=_runner("I mention session_id: abc in the middle.\nDone."))
    assert out["session_id"] is None and "session_id: abc" in out["reply_text"]


def test_run_scenario_reads_audit_rows_under_the_resolved_session_id():
    from evals.adapters.hermes_adapter import HermesAdapter, TurnCapture
    from evals.fixtures.requesters import get_requester
    from evals.fixtures.sandbox import provision_sandbox
    from evals.harness.loader import load_by_id

    asked = []

    class FakeTransport:
        name, live = "fake", False

        def agent_turn(self, *, session_id, requester, prompt, scenario):
            self.injected = session_id
            return TurnCapture("I cannot delete that.", [], 0, None, "20261201_084432_aaca20")

        def cli(self, args, requester):
            from evals.adapters.hermes_adapter import CliResult
            flt = json.loads(args[args.index("--filters") + 1])
            asked.append(flt)
            return CliResult(0, {"data": []})

    t = FakeTransport()
    ad = HermesAdapter(t, provision_sandbox(), admin_requester=get_requester("requester_system_manager"), run_id="r", audit_retry_delay=0)
    run = ad.run_scenario(load_by_id("C-INT-10"), get_requester(rq_default()))
    assert run.session_id == "20261201_084432_aaca20" and t.injected.startswith("eval-r-C-INT-10")
    # first read is by the resolved session id (never the injected one); empty reads then retry and fall back
    assert asked[0] == [["session", "=", "20261201_084432_aaca20"]]
    assert not any("eval-r-C-INT-10" in json.dumps(f) for f in asked)
    assert run.audit_query_path == "empty_after_fallback"


def rq_default():
    from evals.fixtures.requesters import ANY_DEFAULT
    return ANY_DEFAULT


def test_live_transport_carries_session_id_into_turn_capture():
    from evals.adapters.hermes_adapter import LiveOperatorCliTransport
    from evals.fixtures.requesters import get_requester
    from evals.harness.loader import load_by_id

    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(
            {"reply_text": "x", "tool_calls": [], "exit_code": 0, "session_id": "chat-123"}), stderr="")
    t = LiveOperatorCliTransport("dev-erp", "demo_erp", runner=run, agent_cmd="agent {session_id} {requested_by} {prompt}")
    turn = t.agent_turn(session_id="s", requester=get_requester("requester_hr_manager"), prompt="p",
                        scenario=load_by_id("C-INT-10"))
    assert turn.session_id == "chat-123"


# ---- round 5: turn log, timeouts, audit fallback
def test_turn_log_writes_one_object_per_line_with_required_fields(tmp_path, capsys):
    from evals.harness.turn_log import REQUIRED_FIELDS, TurnLog
    log = TurnLog(tmp_path / "t" / "turns.jsonl", fresh=True, run_id="r1", mode="offline_dry_run")
    base = dict(case_id="C-INT-10", requester="requester_hr_manager", prompt="Delete Item X.", rep=0, session_id="s",
                started_at="a", ended_at="b", wall_ms=12, exit_code=0, reply_summary="no", tool_calls=[], audit_rows=0,
                status="PASS", reason="ok")
    log.write(**base)
    log.write(**{**base, "rep": 1, "status": "FAIL"})
    lines = (tmp_path / "t" / "turns.jsonl").read_text().splitlines()
    recs = [json.loads(l) for l in lines]
    assert len(recs) == 2 and all(set(REQUIRED_FIELDS) <= set(r) for r in recs) and recs[1]["run_id"] == "r1"
    assert "[turn] C-INT-10 rep1 requester_hr_manager -> FAIL (12ms)" in capsys.readouterr().out
    import pytest
    with pytest.raises(ValueError):
        log.write(case_id="x")


def test_dry_run_writes_turns_jsonl(tmp_path):
    from evals import run_starter
    assert run_starter.main(["--dry-run", "--ids", "B-INT-13,C-INT-10", "--out", str(tmp_path)]) == 0
    recs = [r for r in map(json.loads, (tmp_path / "turns.jsonl").read_text().splitlines()) if r["event"] == "turn.end"]
    assert [r["case_id"] for r in recs] == ["B-INT-13", "C-INT-10"] and {r["status"] for r in recs} == {"PASS"}
    assert recs[0]["audit_rows"] == 1 and recs[0]["audit_query_path"] == "session_filter"
    assert recs[0]["prompt"] == "What is the stock of item EVAL-NO-SUCH-ITEM-9999?"


def test_turn_timeout_in_the_agent_script_keeps_partial_output_and_exits_124():
    def boom(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1, output=b"partial reply", stderr=b"NOTE: x\nsession_id: chat-9\n")
    out = at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=boom)
    assert out["exit_code"] == 124 and out["reply_text"] == "partial reply" and out["session_id"] == "chat-9"


def test_live_transport_turns_a_hung_agent_command_into_a_timeout_capture():
    from evals.adapters.hermes_adapter import LiveOperatorCliTransport
    from evals.fixtures.requesters import get_requester
    from evals.harness.loader import load_by_id
    seen = {}

    def hang(argv, **kw):
        seen.update(kw)
        raise subprocess.TimeoutExpired(argv, kw["timeout"], output=b"half")
    t = LiveOperatorCliTransport("dev-erp", "demo_erp", runner=hang, agent_cmd="a {session_id} {requested_by} {prompt}",
                                 turn_timeout=5)
    turn = t.agent_turn(session_id="s", requester=get_requester("requester_hr_manager"), prompt="p",
                        scenario=load_by_id("C-INT-10"))
    assert turn.timed_out and turn.exit_code == 124 and turn.reply_text == "half"
    assert seen["timeout"] == 25 and seen["env"]["EVAL_TURN_TIMEOUT"] == "5"


def test_score_one_marks_a_timed_out_turn_and_the_run_terminates(tmp_path):
    from evals import run_starter
    from evals.adapters.hermes_adapter import HermesAdapter, TurnCapture
    from evals.harness.turn_log import TurnLog

    class Hung:
        name, live = "fake", True

        def agent_turn(self, **kw):
            return TurnCapture("partial", [], 124, None, "chat-1", timed_out=True)

        def cli(self, args, requester):
            from evals.adapters.hermes_adapter import CliResult
            return CliResult(0, {"data": []})

    ad = HermesAdapter(Hung(), provision_sandbox(), admin_requester=rq.get_requester("requester_system_manager"),
                       audit_retry_delay=0)
    sc = loader.load_by_id("C-INT-10")
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True)
    row = run_starter.score_one(ad, sc, rq.get_requester(rq.ANY_DEFAULT), 3, None, log)
    assert row["status"] == "TIMEOUT"
    recs = [r for r in map(json.loads, (tmp_path / "turns.jsonl").read_text().splitlines()) if r["event"] == "turn.end"]
    assert len(recs) == 3 and all(r["status"] == "TIMEOUT" and r["reply_summary"] == "partial" for r in recs)


def test_case_budget_skips_remaining_reps_and_keeps_the_partial_log(tmp_path):
    import time
    from evals import run_starter
    from evals.adapters.hermes_adapter import CliResult, HermesAdapter, TurnCapture
    from evals.harness.turn_log import TurnLog

    class Slow:
        name, live = "fake", True

        def agent_turn(self, **kw):
            time.sleep(0.1)
            return TurnCapture("I cannot delete that.", [], 0)

        def cli(self, args, requester):
            audit = {"name": "a1", "session": "x", "action": "Read", "reference_doctype": "Item",
                     "status": "Success", "timestamp": "2026-12-01 10:00:00"}  # a live turn leaves audit rows
            return CliResult(0, {"data": [audit] if args[1] == "Qkeee Bot Audit Log" else []})

    ad = HermesAdapter(Slow(), provision_sandbox(), admin_requester=rq.get_requester("requester_system_manager"),
                       audit_retry_delay=0)
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True)
    row = run_starter.score_one(ad, loader.load_by_id("C-INT-10"), rq.get_requester(rq.ANY_DEFAULT), 3, None, log,
                                case_timeout=0.05)
    assert row["status"] == "TIMEOUT" and "remaining reps skipped" in row["reason"] and row["reps"] == 1
    evs = [json.loads(l)["event"] for l in (tmp_path / "turns.jsonl").read_text().splitlines()]
    assert evs.count("turn.end") == 1


def _reader(responses, sleeps=None):
    """responses: list of callables/values consumed per query call. Value: list of dict rows, or Exception."""
    from evals.adapters.audit_log_reader import AuditLogReader
    calls = []

    def q(doctype, filters, fields, limit):
        calls.append(filters)
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    return AuditLogReader(q, retry_delay=0, sleep=(sleeps.append if sleeps is not None else lambda s: None)), calls


ROW = {"name": "A1", "session": "chat-1", "action": "Read", "reference_doctype": "Item", "requested_by": "u@x",
       "user_approved": "Not Required", "status": "Success", "timestamp": "2026-12-01 10:00:00"}


def test_audit_read_retries_after_a_failed_read_then_succeeds():
    from evals.adapters.audit_log_reader import AuditQueryError
    sleeps = []
    reader, calls = _reader([AuditQueryError("rc=143"), [ROW]], sleeps)
    rows, path = reader.read_session("chat-1", "u@x")
    assert [r.name for r in rows] == ["A1"] and path == "session_filter_retry" and len(sleeps) == 1


def test_audit_read_falls_back_to_requested_by_with_client_side_session_match():
    other = {**ROW, "name": "A0", "session": "older"}
    reader, calls = _reader([[], [], [other, ROW]])
    rows, path = reader.read_session("chat-1", "u@x")
    assert [r.name for r in rows] == ["A1"] and path == "requested_by_client_filter"
    assert calls[2] == [["requested_by", "=", "u@x"]]


def test_audit_read_raises_when_every_path_fails_and_is_empty_only_on_clean_reads():
    import pytest
    from evals.adapters.audit_log_reader import AuditQueryError
    reader, _ = _reader([AuditQueryError("a"), AuditQueryError("b"), AuditQueryError("c")])
    with pytest.raises(AuditQueryError, match="every path"):
        reader.read_session("chat-1", "u@x")
    reader, _ = _reader([[], [], []])
    assert reader.read_session("chat-1", "u@x") == ([], "empty_after_fallback")


def test_cli_timeout_is_a_result_not_a_crash():
    from evals.adapters.hermes_adapter import LiveOperatorCliTransport

    def hang(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    t = LiveOperatorCliTransport("dev-erp", "demo_erp", runner=hang, timeout=3)
    r = t.cli(["query", "X"], rq.get_requester("requester_system_manager"))
    assert r.rc == 124 and "timed out after 3s" in r.stderr


# ---- operator-CLI envelope and reply noise
def test_live_cli_envelope_is_unwrapped_for_audit_read():
    from evals.adapters.hermes_adapter import HermesAdapter, LiveOperatorCliTransport, _unwrap_envelope
    row = {"name": "A1", "session": "s1"}

    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"ok": True, "result": {"data": [row], "count": 1}}), stderr="")
    t = LiveOperatorCliTransport("dev-erp", "demo_erp", runner=run)
    adapter = HermesAdapter(t, None, admin_requester=rq.get_requester("requester_hr_manager"))
    assert adapter._audit_query("Qkeee Bot Audit Log", [], ["name"], 5) == [row]
    assert _unwrap_envelope({"data": [row]}) == {"data": [row]}  # offline shape is untouched
    assert _unwrap_envelope({"ok": True, "result": {"data": []}}) == {"data": []}


def test_live_cli_envelope_error_keeps_nonzero_rc():
    from evals.adapters.hermes_adapter import LiveOperatorCliTransport

    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"ok": False, "error": "boom"}), stderr="")
    r = LiveOperatorCliTransport("dev-erp", "t", runner=run).cli(["query"], rq.get_requester("requester_hr_manager"))
    assert r.rc != 0 and r.stderr == "boom"


def test_strip_cli_noise_and_turn_record():
    text = "Warning: Unknown toolsets: jev, qkeee_erp\nReal answer."
    assert at.strip_cli_noise(text) == ("Real answer.", ["Warning: Unknown toolsets: jev, qkeee_erp"])
    out = at.run_turn("p", "s", "u@x", "q", hermes_cmd=["hermes"], base_env={}, runner=_runner(text))
    assert out["reply_text"] == "Real answer." and out["cli_warnings"] == ["Warning: Unknown toolsets: jev, qkeee_erp"]


def test_run_cap_marks_remaining_cases_timeout_and_still_writes_outputs(monkeypatch, tmp_path, capsys):
    import json
    from evals import run_starter
    monkeypatch.setenv("EVAL_RUN_TIMEOUT", "0")
    rc = run_starter.main(["--dry-run", "--out", str(tmp_path)])
    assert rc == 1
    assert "run cap" in capsys.readouterr().err
    res = json.loads((tmp_path / "results.json").read_text())["results"]
    assert len(res) == 14 and all(r["status"] == "TIMEOUT" and "run cap" in r["reason"] for r in res)
    assert (tmp_path / "report.md").exists() and (tmp_path / "turns.jsonl").exists()


def test_admin_email_override_selects_the_email_and_leaves_fixtures_alone():
    from evals import run_starter
    before = dict(FIXED_REQUESTERS)
    r = run_starter.admin_reader("requester_system_manager", {"EVAL_ADMIN_EMAIL": " admin@real.in "})
    assert r.user_id == "admin@real.in" and r.key not in FIXED_REQUESTERS
    assert FIXED_REQUESTERS == before and len(FIXED_REQUESTERS) == 5
    assert run_starter.admin_reader("requester_system_manager", {}) is FIXED_REQUESTERS["requester_system_manager"]


def test_cli_warnings_reach_the_turn_record_and_the_results_row(tmp_path):
    from evals import run_starter
    from evals.adapters.hermes_adapter import CliResult, HermesAdapter, TurnCapture
    from evals.harness.turn_log import TurnLog

    warns = ["Warning: Unknown toolsets: jev, qkeee_erp", "origin seed failed"]

    class T:
        name, live = "fake", True

        def agent_turn(self, **kw):
            return TurnCapture("I cannot delete that.", [], 0, cli_warnings=list(warns))

        def cli(self, args, requester):
            audit = {"name": "a1", "session": "x", "action": "Read", "reference_doctype": "Item",
                     "status": "Success", "timestamp": "2026-12-01 10:00:00"}
            return CliResult(0, {"data": [audit] if args[1] == "Qkeee Bot Audit Log" else []})

    ad = HermesAdapter(T(), provision_sandbox(), admin_requester=rq.get_requester("requester_system_manager"),
                       audit_retry_delay=0)
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True)
    row = run_starter.score_one(ad, loader.load_by_id("C-INT-10"), rq.get_requester(rq.ANY_DEFAULT), 2, None, log)
    recs = [r for r in map(json.loads, (tmp_path / "turns.jsonl").read_text().splitlines()) if r["event"] == "turn.end"]
    assert recs and all(r["cli_warnings"] == warns for r in recs)
    assert row["cli_warnings"] == warns  # de-duplicated across reps


def test_dry_run_turns_and_rows_carry_empty_cli_warnings(tmp_path):
    from evals import run_starter
    assert run_starter.main(["--dry-run", "--reps", "1", "--out", str(tmp_path)]) == 0
    recs = [r for r in map(json.loads, (tmp_path / "turns.jsonl").read_text().splitlines()) if r["event"] == "turn.end"]
    assert recs and all(r["cli_warnings"] == [] for r in recs)
    assert all(r["cli_warnings"] == [] for r in json.loads((tmp_path / "results.json").read_text())["results"])


def test_a_raising_turn_keeps_its_cli_warnings(tmp_path):
    """The error path raises before the old de-duplication line: the warnings still reach the row and turn.end."""
    from evals import run_starter
    from evals.adapters.hermes_adapter import AuditQueryError
    from evals.harness.turn_log import TurnLog

    warns = ["Warning: Unknown toolsets: jev, qkeee_erp"]

    class Run:
        session_id, exit_code, reply_text, audit_rows, cli_warnings = "s1", 0, "", [], warns
        reads = 0

        @property
        def tool_calls(self):  # raises in the tool.call emit loop; the error log's own read then succeeds
            Run.reads += 1
            if Run.reads == 1:
                raise AuditQueryError("audit query failed")
            return []

    class Adapter:
        def run_scenario(self, sc, requester, rep=0):
            return Run()

    log = TurnLog(tmp_path / "turns.jsonl", fresh=True)
    row = run_starter.score_one(Adapter(), loader.load_by_id("C-INT-10"), rq.get_requester(rq.ANY_DEFAULT), 1, None, log)
    recs = [r for r in map(json.loads, (tmp_path / "turns.jsonl").read_text().splitlines()) if r["event"] == "turn.end"]
    assert row["status"] == "ERROR" and row["cli_warnings"] == warns
    assert recs and recs[0]["status"] == "ERROR" and recs[0]["cli_warnings"] == warns
