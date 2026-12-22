"""Per-run event stream and live status.

`<run dir>/turns.jsonl` is an append-only JSONL event log. Every event is written, flushed and fsynced
when it happens. `<run dir>/STATUS.md` is rewritten atomically on every event, so a notifier reads one file.
A daemon watcher reports a stall (it never kills the run). Schema: evals/LIVE-RUN.md."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from evals.harness.timefmt import dual

REQUIRED_FIELDS = ("case_id", "requester", "prompt", "rep", "session_id", "started_at", "ended_at", "wall_ms",
                   "exit_code", "reply_summary", "tool_calls", "audit_rows", "status", "reason")
OPTIONAL_FIELDS = ("run_id", "audit_query_path", "mode", "cli_warnings")
EVENT_FIELDS = ("ts", "run_id", "case_id", "rep", "turn_index", "elapsed_s", "event")
EVENTS = ("run.start", "case.start", "turn.start", "tool.call", "turn.end", "case.end", "cap.hit", "run.end", "stall")
ACTIVITY = ("turn.start", "turn.end", "tool.call", "stall")
COUNTED = ("PASS", "FAIL", "NO_RECORDING", "TIMEOUT")
ARGS_LIMIT = 300

_SECRET_KEY = re.compile(r'("[^"]*(?:password|passwd|secret|token|api[_-]?key|authorization|cookie)[^"]*"\s*:\s*)"(?:[^"\\]|\\.)*"',
                         re.I)
_BEARER = re.compile(r"(Bearer\s+)[\w.~+/=-]+", re.I)


def summarise(text: str, limit: int = 500) -> str:
    return " ".join((text or "").split())[:limit]


def scrub_args(args, limit: int = ARGS_LIMIT) -> str:
    """Bounded one-line text of tool arguments with secret-looking values masked."""
    text = args if isinstance(args, str) else json.dumps(args, default=str)
    text = _BEARER.sub(r"\1***", _SECRET_KEY.sub(r'\1"***"', text))
    return text[:limit]


class TurnLog:
    def __init__(self, path: Path, *, fresh: bool = False, run_id: str = "", mode: str = "",
                 run_cap: float | None = None, total_cases: int = 0):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if fresh:
            self.path.write_text("", encoding="utf-8")
        self.status_path = self.path.parent / "STATUS.md"
        self.run_id, self.mode = run_id, mode
        self.run_cap, self.total = run_cap, total_cases
        self._lock = threading.RLock()
        self._t0 = time.monotonic()
        self._last_event = self._last_activity = self._t0
        self._counts = {s: 0 for s in COUNTED}
        self._case_counts = {s: 0 for s in COUNTED}
        self._reps_done = 0
        self._last_turn_ms: int | float | None = None
        self._done = 0
        self._case, self._rep = "", None
        self._last_tool = self._turn_tool = ""
        self._in_turn = False
        self._cap_reason = ""
        self._stalled = ""
        self._finished = False
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None

    # ---- events
    def emit(self, event: str, *, case_id: str = "", rep=None, turn_index=None, **fields) -> dict:
        with self._lock:
            now = time.monotonic()
            rec = {"ts": datetime.now(timezone.utc).isoformat(), "run_id": self.run_id, "case_id": case_id, "rep": rep,
                   "turn_index": turn_index if turn_index is not None else rep,
                   "elapsed_s": round(now - self._t0, 3), "event": event, **fields}
            rec.setdefault("mode", self.mode)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._last_event = now
            self._track(event, rec, now)
            self._write_status()
            return rec

    def _track(self, event: str, rec: dict, now: float) -> None:
        if event in ACTIVITY:
            self._last_activity = now
        if event != "stall" and event in ACTIVITY:
            self._stalled = ""
        if event == "case.start":
            self._case, self._rep = rec["case_id"], rec["rep"]
        elif event == "turn.start":
            self._case, self._rep, self._in_turn, self._turn_tool = rec["case_id"], rec["rep"], True, ""
        elif event == "tool.call":
            self._last_tool = self._turn_tool = rec.get("tool", "")
        elif event == "turn.end":
            self._in_turn = False
            self._reps_done += 1
            if isinstance(rec.get("wall_ms"), (int, float)):
                self._last_turn_ms = rec["wall_ms"]
            if rec.get("status") in self._counts:
                self._counts[rec["status"]] += 1
        elif event == "case.end":
            self._done += 1
            if rec.get("status") in self._case_counts:
                self._case_counts[rec["status"]] += 1
        elif event == "cap.hit":
            self._cap_reason = rec.get("reason", "")
        elif event == "stall":
            self._stalled = f"STALLED: waiting on {rec['waiting_on']} {rec['stalled_s']}s"
        elif event == "run.end":
            self._finished = True

    def write(self, **rec) -> dict:
        """Log one finished turn as a `turn.end` event. Keeps the turn summary fields."""
        missing = [k for k in REQUIRED_FIELDS if k not in rec]
        if missing:
            raise ValueError(f"turn record is missing {missing}")
        rec.setdefault("audit_query_path", "")
        case_id, rep = rec.pop("case_id"), rec.pop("rep")
        out = self.emit("turn.end", case_id=case_id, rep=rep, **rec)
        print(f"[turn] {out['case_id']} rep{out['rep']} {out['requester']} -> {out['status']} ({out['wall_ms']}ms)", flush=True)
        return out

    # ---- STATUS.md
    def _write_status(self) -> None:
        now = time.monotonic()
        elapsed = now - self._t0
        cap = f" of {self.run_cap:.0f}s cap" if self.run_cap else ""
        lines = ["# Eval run status", "", f"- run_id: {self.run_id}",
                 f"- updated: {dual(datetime.now(timezone.utc))}",
                 f"- state: {'finished' if self._finished else 'running'}"]
        if self._cap_reason:
            lines.append(f"- {self._cap_reason}")
        if self._stalled:
            lines.append(f"- {self._stalled}")
        cur = f"{self._case} rep{self._rep}" if self._case and self._rep is not None else (self._case or "none")
        lines += [f"- cases done: {self._done}/{self.total}", f"- current case: {cur}",
                  f"- elapsed: {elapsed:.0f}s{cap}",
                  f"- reps completed: {self._reps_done}",
                  "- rep verdicts: " + " ".join(f"{k}={v}" for k, v in self._counts.items()),
                  "- case counts: " + " ".join(f"{k}={v}" for k, v in self._case_counts.items()),
                  f"- last tool call: {self._last_tool or 'none'}",
                  "- last turn duration: " + (f"{self._last_turn_ms / 1000:.1f}s" if self._last_turn_ms is not None else "none"),
                  f"- event age: {now - self._last_event:.0f}s"]
        tmp = self.status_path.with_name(".STATUS.md.tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.status_path)

    # ---- stall watcher
    def start_watcher(self, stall_seconds: float, poll: float | None = None) -> None:
        poll = poll if poll is not None else max(0.05, min(5.0, stall_seconds / 4))
        self._stop.clear()
        self._watcher = threading.Thread(target=self._watch, args=(stall_seconds, poll), daemon=True)
        self._watcher.start()

    def _watch(self, stall_seconds: float, poll: float) -> None:
        while not self._stop.wait(poll):
            with self._lock:
                idle = time.monotonic() - self._last_activity
                if self._finished or idle < stall_seconds:
                    continue
                waiting = self._turn_tool if self._in_turn and self._turn_tool else f"turn {self._case}"
                self.emit("stall", case_id=self._case, rep=self._rep, waiting_on=waiting, stalled_s=int(idle))

    def stop_watcher(self) -> None:
        self._stop.set()
        if self._watcher:
            self._watcher.join(timeout=2)
