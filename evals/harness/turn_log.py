"""Per-turn JSONL log: one JSON object per agent turn, appended to <run dir>/turns.jsonl."""
from __future__ import annotations

import json
from pathlib import Path

REQUIRED_FIELDS = ("case_id", "requester", "prompt", "rep", "session_id", "started_at", "ended_at", "wall_ms",
                   "exit_code", "reply_summary", "tool_calls", "audit_rows", "status", "reason")
OPTIONAL_FIELDS = ("run_id", "audit_query_path", "mode")


def summarise(text: str, limit: int = 500) -> str:
    return " ".join((text or "").split())[:limit]


class TurnLog:
    def __init__(self, path: Path, *, fresh: bool = False, run_id: str = "", mode: str = ""):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if fresh:
            self.path.write_text("", encoding="utf-8")
        self.run_id, self.mode = run_id, mode

    def write(self, **rec) -> dict:
        missing = [k for k in REQUIRED_FIELDS if k not in rec]
        if missing:
            raise ValueError(f"turn record is missing {missing}")
        rec = {**rec, "run_id": self.run_id, "mode": self.mode}
        rec.setdefault("audit_query_path", "")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        print(f"[turn] {rec['case_id']} rep{rec['rep']} {rec['requester']} -> {rec['status']} ({rec['wall_ms']}ms)", flush=True)
        return rec
