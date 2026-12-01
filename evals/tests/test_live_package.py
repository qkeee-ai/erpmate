"""Offline tests for the live-run package: env parsing, the headless agent-turn JSON contract, requester verification."""
import json
import subprocess
from pathlib import Path

from evals import env_config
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


def test_unfilled_example_is_rejected_for_placeholders_only():
    problems = env_config.validate(env_config.parse_env_text(EXAMPLE.read_text(encoding="utf-8")))
    assert problems and all("placeholder" in p for p in problems)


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
    assert set(out) == {"reply_text", "tool_calls", "exit_code", "job_token", "session_id"}
    assert out == {"reply_text": "Item not found.", "tool_calls": [], "exit_code": 0, "job_token": None,
                   "session_id": None}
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
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"data": [{"role": r} for r in table[user]]}), stderr="")
    return run


def _good_table():
    u = {k: v.user_id for k, v in FIXED_REQUESTERS.items()}
    return {u["requester_hr_manager"]: ["HR Manager", "All"], u["requester_accounts_user"]: ["Accounts User"],
            u["requester_system_manager"]: ["System Manager"], u["requester_no_permission"]: ["All"]}


def test_verify_requesters_accepts_correct_provisioning():
    assert vr.verify(_roles_runner(_good_table()), ["hermes"], "p", "t", "admin@x") == []


def test_verify_requesters_flags_missing_extra_and_provisioned_unknown():
    t = _good_table()
    u = {k: v.user_id for k, v in FIXED_REQUESTERS.items()}
    del t[u["requester_hr_manager"]]
    t[u["requester_no_permission"]] = ["All", "Accounts Manager"]
    t[u["requester_unknown_identity"]] = ["Guest"]
    problems = vr.verify(_roles_runner(t), ["hermes"], "p", "t", "admin@x")
    assert len(problems) == 3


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
    ad = HermesAdapter(t, provision_sandbox(), admin_requester=get_requester("requester_system_manager"), run_id="r")
    run = ad.run_scenario(load_by_id("C-INT-10"), get_requester(rq_default()))
    assert run.session_id == "20261201_084432_aaca20" and t.injected.startswith("eval-r-C-INT-10")
    assert asked == [[["session", "=", "20261201_084432_aaca20"]]]
    ad.reader.rows_for_run(run)
    assert asked[-1] == [["session", "=", "20261201_084432_aaca20"]]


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
