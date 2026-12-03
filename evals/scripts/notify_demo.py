"""Offline demo of the progress notifier. Drives a TurnLog through a scripted run and posts through the real sender.

    python evals/scripts/notify_demo.py --run-dir /tmp/notify-demo
    python evals/scripts/notify_demo.py --run-dir /tmp/notify-demo --send-cmd 'my-chat-send-cmd' --kill-mid-case

It writes turns.jsonl, STATUS.md and notify-sends.jsonl in --run-dir. It does not touch any shared target.
Signals are not caught: kill it (SIGTERM or SIGINT) mid-case and read the last posted block."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evals.harness.notifier import StatusNotifier, make_sender  # noqa: E402
from evals.harness.turn_log import TurnLog  # noqa: E402


def turn(tl: TurnLog, case: str, rep: int, status: str, wall_ms: int, delay: float) -> None:
    tl.emit("turn.start", case_id=case, rep=rep, requester="demo")
    time.sleep(delay)
    tl.write(case_id=case, requester="demo", prompt="demo", rep=rep, session_id="demo", started_at="", ended_at="",
             wall_ms=wall_ms, exit_code=0, reply_summary="", tool_calls=[], audit_rows=0, status=status, reason="demo")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--send-cmd", default="tee -a notify-demo-chat.txt", help="shell command; the block is on stdin")
    ap.add_argument("--delay", type=float, default=2.0, help="seconds each turn takes")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--stall", type=float, default=8.0, help="notifier stall threshold (s)")
    ap.add_argument("--idle", type=float, default=12.0, help="idle time before run.end, to trigger a stall")
    ap.add_argument("--kill-mid-case", action="store_true", help="after two reps of case 2, wait so you can kill the process")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    a.run_dir.mkdir(parents=True, exist_ok=True)
    tl = TurnLog(a.run_dir / "turns.jsonl", fresh=True, run_id="demo-run", mode="demo", run_cap=600, total_cases=2)
    tl.emit("run.start", total_cases=2, run_cap_s=600)
    note = StatusNotifier(tl.status_path, make_sender(a.send_cmd, a.run_dir / "notify-sends.jsonl"),
                          interval=a.interval, stall=a.stall, poll=0.5)
    note.start()
    tl.emit("case.start", case_id="DEMO-1", requester="demo")
    turn(tl, "DEMO-1", 0, "PASS", 1800, a.delay)
    turn(tl, "DEMO-1", 1, "FAIL", 2400, a.delay)
    tl.emit("case.end", case_id="DEMO-1", status="FAIL", reason="demo", reps=2)
    tl.emit("case.start", case_id="DEMO-2", requester="demo")
    turn(tl, "DEMO-2", 0, "PASS", 1500, a.delay)
    turn(tl, "DEMO-2", 1, "NO_RECORDING", 900, a.delay)
    if a.kill_mid_case:
        print("mid-case: kill me now", flush=True)
        time.sleep(3600)
    time.sleep(a.idle)  # no events: the notifier sees an unchanged STATUS.md and posts a stall
    tl.emit("case.end", case_id="DEMO-2", status="NO_RECORDING", reason="demo", reps=2)
    tl.emit("run.end", counts={}, capped=False)
    note.stop()
    print(f"sends: {a.run_dir / 'notify-sends.jsonl'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
