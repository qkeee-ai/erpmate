"""Per-rep and per-case latency reaches results.json rows, report.md and turns.jsonl."""
import json

from evals import run_starter as rs


def test_report_table_shows_case_and_rep_latency():
    row = {"id": "X", "requester": "r", "scorer": "code", "status": "PASS", "reps": 2, "reason": "ok",
           "duration_ms": 12300, "rep_wall_ms": [4100, 4000]}
    out = rs.render_table([row], "# h")
    assert "Latency" in out and "12.3s (4.1s, 4.0s)" in out
    assert rs._latency({"id": "Y"}) == "-"


def test_dry_run_writes_latency_everywhere(tmp_path):
    rs.main(["--dry-run", "--ids", "B-INT-13", "--out", str(tmp_path)])
    res = json.loads((tmp_path / "results.json").read_text())["results"][0]
    assert res["duration_ms"] >= 0 and len(res["rep_wall_ms"]) == res["reps"] >= 1
    assert all("wall_ms" in r for r in res["rep_results"])
    events = [json.loads(l) for l in (tmp_path / "turns.jsonl").read_text().splitlines()]
    assert all("wall_ms" in e for e in events if e["event"] == "turn.end")
    assert [e["rep_wall_ms"] for e in events if e["event"] == "case.end"] == [res["rep_wall_ms"]]
    assert "Latency" in (tmp_path / "report.md").read_text()
