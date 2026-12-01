"""Round 8: event stream, STATUS.md, stall watcher. Offline."""
import json
import time

from evals import run_starter
from evals.adapters.hermes_adapter import CliResult, HermesAdapter, TurnCapture
from evals.fixtures import requesters as rq
from evals.fixtures.sandbox import provision_sandbox
from evals.harness import loader
from evals.harness.turn_log import EVENT_FIELDS, TurnLog, scrub_args


def events(path):
    return [json.loads(l) for l in (path / "turns.jsonl").read_text().splitlines()]


def adapter_for(turn):
    class T:
        name, live = "fake", True

        def agent_turn(self, **kw):
            return turn()

        def cli(self, args, requester):
            return CliResult(0, {"data": []})
    return HermesAdapter(T(), provision_sandbox(), admin_requester=rq.get_requester("requester_system_manager"),
                         audit_retry_delay=0)


def test_dry_run_event_log_is_valid_jsonl_in_order_and_status_exists(tmp_path):
    assert run_starter.main(["--dry-run", "--ids", "B-INT-13,C-INT-10", "--out", str(tmp_path)]) == 0
    evs = events(tmp_path)
    assert all(set(EVENT_FIELDS) <= set(e) for e in evs)
    names = [e["event"] for e in evs]
    assert names[0] == "run.start" and names[-1] == "run.end"
    first = names[1:names.index("case.end") + 1]
    assert first[0] == "case.start" and first.index("turn.start") < first.index("turn.end") < first.index("case.end")
    assert [e["elapsed_s"] for e in evs] == sorted(e["elapsed_s"] for e in evs)
    st = (tmp_path / "STATUS.md").read_text()
    assert "cases done: 2/2" in st and "PASS=2" in st and "last tool call:" in st and "event age:" in st
    assert not (tmp_path / ".STATUS.md.tmp").exists()


def test_timed_out_turn_still_emits_start_and_end_with_duration(tmp_path):
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True, run_id="r")
    ad = adapter_for(lambda: TurnCapture("partial", [], 124, None, "c", timed_out=True))
    row = run_starter.score_one(ad, loader.load_by_id("C-INT-10"), rq.get_requester(rq.ANY_DEFAULT), 1, None, log)
    assert row["status"] == "TIMEOUT"
    evs = events(tmp_path)
    assert [e["event"] for e in evs] == ["case.start", "turn.start", "turn.end", "case.end"]
    assert evs[2]["status"] == "TIMEOUT" and evs[2]["wall_ms"] >= 0


def test_tool_call_event_has_scrubbed_bounded_args():
    s = scrub_args({"password": "hunter2", "q": "x" * 1000})
    assert "hunter2" not in s and len(s) == 300


def test_run_cap_emits_cap_hit_and_status_line(monkeypatch, tmp_path):
    monkeypatch.setenv("EVAL_RUN_TIMEOUT", "0")
    assert run_starter.main(["--dry-run", "--out", str(tmp_path)]) == 1
    caps = [e for e in events(tmp_path) if e["event"] == "cap.hit"]
    assert len(caps) == 1 and caps[0]["reason"] == "run cap 0s hit after 0/14 cases"
    assert "run cap 0s hit after 0/14 cases" in (tmp_path / "STATUS.md").read_text()


def test_stall_watcher_reports_without_killing_and_resets_on_activity(tmp_path):
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True, run_id="r", total_cases=1)
    log.start_watcher(0.1, poll=0.02)
    log.emit("turn.start", case_id="C-1", rep=0)
    log.emit("tool.call", case_id="C-1", rep=0, tool="erp_get", args_summary="{}")
    time.sleep(0.4)
    assert "STALLED: waiting on erp_get" in (tmp_path / "STATUS.md").read_text()
    assert any(e["event"] == "stall" for e in events(tmp_path))
    log.emit("turn.end", case_id="C-1", rep=0)
    assert "STALLED" not in (tmp_path / "STATUS.md").read_text()
    log.emit("run.end")
    log.stop_watcher()


def test_status_counts_rep_verdicts_before_case_ends(tmp_path):
    log = TurnLog(tmp_path / "turns.jsonl", fresh=True, run_id="r", total_cases=1)
    log.emit("run.start")
    log.emit("case.start", case_id="X", rep=None)
    log.emit("turn.start", case_id="X", rep=0)
    log.emit("turn.end", case_id="X", rep=0, status="PASS")
    st = (tmp_path / "STATUS.md").read_text()
    assert "rep verdicts: PASS=1" in st and "reps completed: 1" in st
    assert "cases done: 0/1" in st and "case counts: PASS=0" in st


def test_fresh_turnlog_restarts_file_with_single_run_start(tmp_path):
    for _ in range(2):
        TurnLog(tmp_path / "turns.jsonl", fresh=True, run_id="r").emit("run.start")
    assert [e["event"] for e in events(tmp_path)] == ["run.start"]
