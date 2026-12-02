"""Progress notifier. Reads ONE file, `<run dir>/STATUS.md`, and posts a short block to chat.

It never reads turns.jsonl. It is off unless EVAL_NOTIFY is truthy. It never fails the run: every error is caught and logged.
A post counts as sent only when the send command exited 0 (and its JSON, if any, has no error). Every attempt is
appended to `<run dir>/notify-sends.jsonl` with a timestamp and the real result."""
from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("evals.notifier")
VERDICTS = ("PASS", "FAIL", "NO_RECORDING", "TIMEOUT")
TRUTHY = ("1", "true", "yes", "on")


def _tally(text: str) -> dict:
    return {k: int(v) for k, v in re.findall(r"([A-Z_]+)=(\d+)", text)}


def parse_status(text: str) -> dict:
    """Parse STATUS.md (as written by TurnLog._write_status) into a dict. Missing lines give None or zero."""
    kv = {}
    for line in text.splitlines():
        m = re.match(r"- ([^:]+): ?(.*)$", line)
        if m:
            kv.setdefault(m.group(1).strip(), m.group(2).strip())
    done = re.match(r"(\d+)/(\d+)", kv.get("cases done", ""))
    el = re.match(r"([\d.]+)s(?: of ([\d.]+)s cap)?", kv.get("elapsed", ""))
    num = lambda k, pat=r"([\d.]+)s": (lambda m: float(m.group(1)) if m else None)(re.match(pat, kv.get(k, "")))
    reps = kv.get("reps completed", "")
    return {
        "run_id": kv.get("run_id", ""), "state": kv.get("state", ""),
        "cases_done": int(done.group(1)) if done else 0, "cases_total": int(done.group(2)) if done else 0,
        "current_case": kv.get("current case", "none"),
        "elapsed_s": float(el.group(1)) if el else None, "cap_s": float(el.group(2)) if el and el.group(2) else None,
        "reps_completed": int(reps) if reps.isdigit() else 0,
        "rep_verdicts": {k: _tally(kv.get("rep verdicts", "")).get(k, 0) for k in VERDICTS},
        "case_counts": {k: _tally(kv.get("case counts", "")).get(k, 0) for k in VERDICTS},
        "last_tool": kv.get("last tool call", "none"), "event_age_s": num("event age"),
        "last_turn_s": num("last turn duration"),
        "stalled": bool(re.search(r"^- STALLED:", text, re.M)),
        "finished": kv.get("state") == "finished",
    }


def render_block(st: dict, reason: str = "") -> str:
    v = st["rep_verdicts"]
    cap = f" of {st['cap_s']:.0f}s cap" if st.get("cap_s") else ""
    elapsed = f"{st['elapsed_s']:.0f}s{cap}" if st.get("elapsed_s") is not None else "unknown"
    last = f"{st['last_turn_s']:.1f}s" if st.get("last_turn_s") is not None else "none yet"
    head = {"stall": "STALLED", "run.end": "FINISHED"}.get(reason, "")
    return "\n".join([
        f"Eval run {st['run_id']}" + (f" [{head}]" if head else ""),
        f"cases done {st['cases_done']}/{st['cases_total']} · current: {st['current_case']}",
        f"elapsed {elapsed}",
        f"reps completed {st['reps_completed']}: PASS {v['PASS']} · FAIL {v['FAIL']} · NO_RECORDING {v['NO_RECORDING']}"
        + (f" · TIMEOUT {v['TIMEOUT']}" if v["TIMEOUT"] else ""),
        f"last turn {last}",
    ])


def _fingerprint(st: dict, marker: str) -> str:
    keys = ("run_id", "state", "cases_done", "cases_total", "current_case", "reps_completed", "rep_verdicts",
            "case_counts", "last_turn_s")
    return json.dumps([st[k] for k in keys] + [marker], sort_keys=True)


class StatusNotifier:
    def __init__(self, status_path, send, *, interval: float = 300, stall: float = 600, poll: float = 1.0,
                 retry: float = 30, clock=time.monotonic, sleep=None):
        self.path, self.send, self.interval, self.stall, self.poll, self.retry = Path(status_path), send, interval, stall, poll, retry
        self.clock = clock
        self._stop = threading.Event()
        self._sleep = sleep or self._stop.wait
        self._thread: threading.Thread | None = None
        self._raw = None
        self._changed_at = self._last_ok = self._last_try = None
        self._last_fp = None
        self._failed = False
        self._last_done = 0
        self._stall_open = False
        self.sent: list[dict] = []  # successful posts: {"reason", "text", "result"}

    def tick(self) -> None:
        try:
            self._tick()
        except Exception:  # never reach the run
            log.exception("notifier tick failed")

    def _tick(self) -> None:
        now = self.clock()
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        if self._changed_at is None:
            self._changed_at = self._last_ok = now
        if raw != self._raw:
            self._raw, self._changed_at = raw, now
        st = parse_status(raw)
        stalled = st["stalled"] or (not st["finished"] and now - self._changed_at > self.stall)
        if not stalled:
            self._stall_open = False
        reason = ""
        if st["finished"]:
            reason = "run.end"
        elif stalled and not self._stall_open:
            reason = "stall"
        elif st["cases_done"] > self._last_done:
            reason = "case.end"
        elif now - self._last_ok >= self.interval:
            reason = "interval"
        if not reason:
            return
        marker = "finished" if st["finished"] else ("stall" if stalled else "")
        fp = _fingerprint(st, marker)
        if fp == self._last_fp:
            return
        if self._failed and now - self._last_try < self.retry:
            return  # a send just failed; wait before trying again
        text = render_block(st, reason)
        self._last_try = now
        try:
            result = self.send(text, reason)
        except Exception as e:
            log.exception("send raised")
            result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        ok = result.get("ok") if isinstance(result, dict) else bool(getattr(result, "ok", False))
        self._failed = not ok
        if not ok:
            log.warning("progress post (%s) was NOT delivered: %s", reason, result)
            return
        self._last_ok, self._last_fp, self._last_done = now, fp, st["cases_done"]
        if stalled:
            self._stall_open = True
        self.sent.append({"reason": reason, "text": text, "result": result})

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="status-notifier")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.tick()
            try:
                self._sleep(self.poll)
            except Exception:
                log.exception("notifier sleep failed")
                return

    def stop(self) -> None:
        """Stop the thread, then take one last look (posts the run.end block if the run finished)."""
        try:
            self._stop.set()
            if self._thread:
                self._thread.join(timeout=5)
            self.tick()
        except Exception:
            log.exception("notifier stop failed")


def make_sender(cmd: str, log_path, *, timeout: float = 60):
    """Return send(text, reason) -> dict. Runs `cmd` in a shell with the block on stdin and records each attempt."""
    log_path = Path(log_path)

    def send(text: str, reason: str = "") -> dict:
        rec = {"ts": datetime.now(timezone.utc).isoformat(), "reason": reason, "ok": False, "exit_code": None,
               "payload": None, "stdout": "", "stderr": ""}
        try:
            p = subprocess.run(cmd, shell=True, input=text, capture_output=True, text=True, timeout=timeout)
            rec.update(exit_code=p.returncode, stdout=p.stdout.strip()[:2000], stderr=p.stderr.strip()[:2000])
            try:
                rec["payload"] = json.loads(p.stdout) if p.stdout.strip() else None
            except ValueError:
                pass
            pl = rec["payload"]
            bad = isinstance(pl, dict) and (pl.get("error") not in (None, False, "") or pl.get("success") is False
                                            or pl.get("ok") is False)
            rec["ok"] = p.returncode == 0 and not bad
        except Exception as e:
            rec["stderr"] = f"{type(e).__name__}: {e}"
        try:
            with log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        except OSError:
            log.exception("could not write %s", log_path)
        return rec

    return send


def maybe_start(status_path, env) -> StatusNotifier | None:
    """Start the notifier when EVAL_NOTIFY is truthy. Returns None (and starts nothing) otherwise. Never raises."""
    try:
        if str(env.get("EVAL_NOTIFY", "")).strip().lower() not in TRUTHY:
            return None
        cmd = env.get("EVAL_NOTIFY_CMD", "").strip()
        if not cmd:
            log.warning("EVAL_NOTIFY is set but EVAL_NOTIFY_CMD is empty: progress notifier stays off")
            return None
        path = Path(status_path)
        n = StatusNotifier(path, make_sender(cmd, path.parent / "notify-sends.jsonl"),
                           interval=float(env.get("EVAL_NOTIFY_INTERVAL", 300)),
                           stall=float(env.get("EVAL_NOTIFY_STALL", 600)))
        n.start()
        return n
    except Exception:
        log.exception("progress notifier could not start")
        return None
