"""Progress notifier: offline, deterministic, fast."""
import json
import os
import subprocess
import sys

from evals.harness import notifier
from evals.harness.notifier import StatusNotifier, make_sender, maybe_start, parse_status, render_block
from evals.harness.turn_log import TurnLog


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def make(tmp_path, **kw):
    tl = TurnLog(tmp_path / "turns.jsonl", fresh=True, run_id="r1", run_cap=1200, total_cases=3)
    tl.emit("run.start")
    calls, clock = [], Clock()

    def send(text, reason=""):
        calls.append((reason, text))
        return {"ok": True}
    n = StatusNotifier(tl.status_path, kw.pop("send", send), interval=kw.pop("interval", 300), stall=kw.pop("stall", 600), clock=clock, **kw)
    return tl, n, calls, clock


def turn(tl, case, rep, status, ms=1500):
    tl.emit("turn.start", case_id=case, rep=rep)
    tl.write(case_id=case, requester="x", prompt="p", rep=rep, session_id="s", started_at="", ended_at="", wall_ms=ms,
             exit_code=0, reply_summary="", tool_calls=[], audit_rows=0, status=status, reason="")


def test_status_has_last_turn_duration_and_parses(tmp_path):
    tl, n, calls, clock = make(tmp_path)
    turn(tl, "A", 0, "PASS", 2500)
    st = parse_status(tl.status_path.read_text())
    assert st["last_turn_s"] == 2.5 and st["run_id"] == "r1" and st["cases_total"] == 3 and st["cap_s"] == 1200
    assert st["rep_verdicts"]["PASS"] == 1 and st["reps_completed"] == 1


def test_disabled_starts_nothing(tmp_path):
    assert maybe_start(tmp_path / "STATUS.md", {}) is None
    assert maybe_start(tmp_path / "STATUS.md", {"EVAL_NOTIFY": "0", "EVAL_NOTIFY_CMD": "cat"}) is None
    assert maybe_start(tmp_path / "STATUS.md", {"EVAL_NOTIFY": "1"}) is None  # no command: silent, no error
    assert not (tmp_path / "notify-sends.jsonl").exists()


def test_interval_fires_only_when_state_changed(tmp_path):
    tl, n, calls, clock = make(tmp_path)
    n.tick()
    clock.t = 100
    n.tick()
    assert calls == []
    turn(tl, "A", 0, "PASS")
    clock.t = 301
    n.tick()
    assert [c[0] for c in calls] == ["interval"]
    clock.t = 700  # same state again: suppressed (and not a stall: stall fires once, tested below)
    tl.emit("tool.call", case_id="A", rep=0, tool="t")
    n.tick()


def test_case_end_fires_immediately(tmp_path):
    tl, n, calls, clock = make(tmp_path)
    n.tick()
    tl.emit("case.start", case_id="A")
    turn(tl, "A", 0, "PASS")
    tl.emit("case.end", case_id="A", status="PASS")
    n.tick()
    assert [c[0] for c in calls] == ["case.end"] and "cases done 1/3" in calls[0][1]


def test_stall_fires_once_per_episode(tmp_path):
    tl, n, calls, clock = make(tmp_path, stall=600)
    n.tick()
    clock.t = 601
    n.tick()
    clock.t = 650
    n.tick()
    assert [c[0] for c in calls] == ["stall"]
    turn(tl, "A", 0, "PASS")  # activity ends the episode
    clock.t = 700
    n.tick()
    clock.t = 1400
    n.tick()
    assert [c[0] for c in calls].count("stall") == 2


def test_run_end_fires_once(tmp_path):
    tl, n, calls, clock = make(tmp_path)
    n.tick()
    tl.emit("run.end")
    n.tick()
    n.tick()
    assert [c[0] for c in calls] == ["run.end"] and "FINISHED" in calls[0][1]


def test_identical_repost_suppressed(tmp_path):
    tl, n, calls, clock = make(tmp_path, interval=10)
    turn(tl, "A", 0, "PASS")
    n.tick()
    clock.t = 11
    n.tick()
    assert [c[0] for c in calls] == ["interval"]
    clock.t = 40
    n.tick()
    clock.t = 80
    n.tick()
    assert len(calls) == 1


def test_mid_case_status_posts_rep_counts_not_zeros(tmp_path):
    tl, n, calls, clock = make(tmp_path, interval=10)
    n.tick()
    tl.emit("case.start", case_id="A")
    turn(tl, "A", 0, "PASS")
    turn(tl, "A", 1, "PASS")
    turn(tl, "A", 2, "FAIL")  # run is killed here: no case.end
    clock.t = 11
    n.tick()
    text = calls[-1][1]
    assert "reps completed 3: PASS 2 · FAIL 1" in text and "cases done 0/3" in text


def test_failed_send_not_counted_and_retried_later(tmp_path):
    results = [{"ok": False, "exit_code": 1}, {"ok": True}]
    seen = []

    def send(text, reason=""):
        seen.append(reason)
        return results.pop(0)
    tl, n, calls, clock = make(tmp_path, send=send, retry=30)
    n.tick()
    tl.emit("run.end")
    n.tick()
    assert n.sent == []
    clock.t = 5
    n.tick()  # inside the retry gap
    assert len(seen) == 1
    clock.t = 31
    n.tick()
    assert len(seen) == 2 and len(n.sent) == 1


def test_raising_sender_does_not_propagate(tmp_path):
    def send(text, reason=""):
        raise RuntimeError("boom")
    tl, n, calls, clock = make(tmp_path, send=send)
    n.tick()
    tl.emit("run.end")
    n.tick()
    assert n.sent == []
    n.stop()  # also safe


def test_missing_status_file_is_quiet(tmp_path):
    n = StatusNotifier(tmp_path / "nope.md", lambda t, r="": {"ok": True}, clock=Clock())
    n.tick()
    assert n.sent == []


def test_sender_records_real_result(tmp_path):
    log = tmp_path / "notify-sends.jsonl"
    ok = make_sender("cat >/dev/null; echo '{\"message_id\": 42}'", log)("hi", "interval")
    bad_json = make_sender("cat >/dev/null; echo '{\"error\": \"no chat\"}'", log)("hi", "stall")
    bad_exit = make_sender("cat >/dev/null; exit 3", log)("hi", "run.end")
    assert ok["ok"] and ok["payload"] == {"message_id": 42}
    assert not bad_json["ok"] and not bad_exit["ok"] and bad_exit["exit_code"] == 3
    rows = [json.loads(l) for l in log.read_text().splitlines()]
    assert [r["ok"] for r in rows] == [True, False, False] and all(r["ts"] and "reason" in r for r in rows)


def test_run_starter_dry_run_stays_silent_when_off(tmp_path, monkeypatch):
    monkeypatch.delenv("EVAL_NOTIFY", raising=False)
    from evals import run_starter
    run_starter.main(["--dry-run", "--ids", "B-INT-13", "--out", str(tmp_path)])
    assert not (tmp_path / "notify-sends.jsonl").exists()


def test_run_starter_dry_run_posts_when_on(tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_NOTIFY", "1")
    monkeypatch.setenv("EVAL_NOTIFY_CMD", "cat >/dev/null; echo '{}'")
    from evals import run_starter
    run_starter.main(["--dry-run", "--ids", "B-INT-13", "--out", str(tmp_path)])
    rows = [json.loads(l) for l in (tmp_path / "notify-sends.jsonl").read_text().splitlines()]
    assert rows and rows[-1]["reason"] == "run.end" and rows[-1]["ok"]
