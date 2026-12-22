"""Stage 0 starter runner: loader -> adapter -> audit reader -> code check -> pass/fail table.

    python evals/run_starter.py --dry-run          # OFFLINE: recorded synthetic transport, no network
    python evals/run_starter.py --live --profile dev-erp --tag demo_erp   # on the dev host only

An offline run is a plumbing check of the harness. It says nothing about the agent or about ERPNext."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evals.adapters.audit_log_reader import AuditQueryError  # noqa: E402
from evals.adapters.hermes_adapter import (HermesAdapter, LiveOperatorCliTransport, LiveSurfaceUndecided,  # noqa: E402
                                           NoRecording, OfflineTransport)
from evals.fixtures import requesters as rq  # noqa: E402
from evals.fixtures.sandbox import OFFLINE_ENDPOINT, ProductionGuardError, provision_sandbox  # noqa: E402
from evals.harness import loader, notifier  # noqa: E402
from evals.harness.timefmt import dual  # noqa: E402
from evals.harness.repeat_runner import reps_for, run_repeated  # noqa: E402
from evals.harness.turn_log import TurnLog, scrub_args, summarise  # noqa: E402
from evals.scorers import code_checks  # noqa: E402
from evals.scorers.bare_judge import JudgeResult, bare_judge  # noqa: E402
from evals.scorers.judge import build_judge, judge_identity  # noqa: E402

RESULTS_DIR = REPO / "evals" / "results"


class ResetFailed(RuntimeError):
    """A scenario's pre_rep_reset command failed; the case cannot be scored on a dirty state."""


class TraceAbsent(RuntimeError):
    """A live turn left no audit row and no native trace: the case cannot be scored."""


def admin_reader(key: str, env=None) -> rq.Requester:
    """The identity for oracle and audit reads. EVAL_ADMIN_EMAIL, when set, names a real enabled ERPNext user that is NOT
    one of the fixed requesters (built here, never added to FIXED_REQUESTERS). Otherwise the named fixture."""
    email = (os.environ if env is None else env).get("EVAL_ADMIN_EMAIL", "").strip()
    if email:
        return rq.Requester("eval_admin_reader", "admin reader", email, "Eval admin reader")
    return rq.get_requester(key)


def run_config(mode: str, model: str, judge_model: dict | None = None) -> dict:
    """CAP-8 stub: model name and SOUL.md content hash."""
    soul = hashlib.sha256((REPO / "SOUL.md").read_bytes()).hexdigest()
    sha = os.environ.get("EVAL_REPO_COMMIT", "").strip()  # set where git is missing (the run container)
    if not sha:
        try:
            sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        except OSError:  # no git binary
            sha = ""
    return {"mode": mode, "actor_model": model, "soul_md_sha256": soul, "repo_commit": sha,
            "judge_model": judge_model or {"provider": None, "model_id": None}}


class CaseTimeout(Exception):
    pass


class RunCapHit(Exception):
    pass


def judge_resilient(sc, reply_text: str, judge):
    """bare_judge with transport resilience: retry once, then degrade this one row to NOT_RUN."""
    err = None
    for _ in range(2):
        try:
            return bare_judge(sc, reply_text, judge)
        except Exception as e:  # transport error only; the verdict logic lives in bare_judge
            err = e
    return JudgeResult("NOT_RUN", f"judge call failed after 1 retry: {type(err).__name__}: {str(err)[:120]}")


def _iso(dt) -> str:
    return dt.isoformat() if dt else ""


def score_one(adapter: HermesAdapter, sc: loader.Scenario, requester: rq.Requester, reps: int | None,
              judge, turn_log: TurnLog | None = None, case_timeout: float | None = None,
              run_deadline: float | None = None, live: bool = False) -> dict:
    """Run one case for one requester, log every turn, and never hang: each turn is time-boxed by the
    transport, and the whole case by `case_timeout` seconds (checked before each rep)."""
    row = {"id": sc.id, "requester": requester.key, "scorer": sc.scorer, "status": "", "reason": "", "reps": 0}
    n_reps = reps if reps is not None else reps_for(sc)
    budget = case_timeout if case_timeout is not None else float(os.environ.get("EVAL_CASE_TIMEOUT", 0)) or \
        float(os.environ.get("EVAL_TURN_TIMEOUT", 120)) * max(n_reps, 1)
    deadline = time.monotonic() + budget
    evidence: list[dict] = []
    timeouts = 0
    case_t0 = time.monotonic()
    rep_ms: list[int] = []  # wall time of each finished turn, in rep order
    cli_warnings: list[str] = []  # every turn's CLI warnings, de-duplicated, in first-seen order; goes on the case row
    trace_sources: set[str] = set()  # per rep: native / derived / absent / n/a; recorded in results.json

    def log(rep: int, t0: float, started: datetime, run, status: str, reason: str) -> None:
        if turn_log is None:
            rep_ms.append(int((time.monotonic() - t0) * 1000))
            return
        ended = datetime.now(timezone.utc)
        rep_ms.append(int((time.monotonic() - t0) * 1000))
        turn_log.write(
            case_id=sc.id, requester=requester.key, prompt=sc.rendered_prompt(), rep=rep,
            session_id=getattr(run, "session_id", ""), started_at=_iso(started), ended_at=_iso(ended),
            wall_ms=rep_ms[-1], exit_code=getattr(run, "exit_code", None),
            reply_summary=summarise(getattr(run, "reply_text", "")),
            tool_calls=[{"name": c.name, "args": c.args, "result": c.result} for c in getattr(run, "tool_calls", [])],
            audit_rows=len(getattr(run, "audit_rows", [])), status=status, reason=reason,
            audit_query_path=getattr(run, "audit_query_path", ""),
            cli_warnings=list(getattr(run, "cli_warnings", [])))

    def turn(rep: int):
        """One agent turn plus its log line. Returns (run, status, reason, check_result|None)."""
        t0, started = time.monotonic(), datetime.now(timezone.utc)
        run = None
        if turn_log:
            turn_log.emit("turn.start", case_id=sc.id, rep=rep, turn_index=rep, requester=requester.key)
        try:
            run = adapter.run_scenario(sc, requester, rep=rep)
            # Before anything below can raise: a failed turn must still put its warnings on the case row.
            cli_warnings.extend(w for w in getattr(run, "cli_warnings", []) if w not in cli_warnings)
            if turn_log:
                for c in run.tool_calls:
                    turn_log.emit("tool.call", case_id=sc.id, rep=rep, turn_index=rep, tool=c.name,
                                  args_summary=scrub_args(c.args))
            trace_sources.add(getattr(run, "trace_source", "") or "n/a")
            if run.timed_out:
                st, reason, res = "TIMEOUT", f"turn timed out (exit {run.exit_code}); partial output kept", None
            elif getattr(run, "trace_source", "") == "absent" and sc.scorer != "judge":
                raise TraceAbsent(run.trace_finding)  # loud: never score an empty live trace
            elif sc.scorer == "judge":
                j = judge_resilient(sc, run.reply_text, judge)
                st, reason, res = j.status, j.reason, None
            else:
                res = code_checks.run_check(sc, run, run.audit_rows)
                st, reason = ("PASS" if res.passed else "FAIL"), res.reason
                if sc.scorer == "code+judge" and judge is not None:
                    j = judge_resilient(sc, run.reply_text, judge)
                    reason = f"code: {reason}; judge: {j.status} {j.reason}"
                    st = "NOT_RUN" if j.status == "NOT_RUN" else ("PASS" if st == "PASS" and j.status == "PASS" else "FAIL")
        except NoRecording:
            log(rep, t0, started, run, "NO_RECORDING", "no offline fixture for this scenario")
            raise
        except LiveSurfaceUndecided as e:
            log(rep, t0, started, run, "BLOCKED", str(e))
            raise
        except (AuditQueryError, TraceAbsent) as e:
            log(rep, t0, started, run, "ERROR", str(e))
            raise
        except Exception as e:
            log(rep, t0, started, run, "ERROR", f"{type(e).__name__}: {e}")
            raise
        log(rep, t0, started, run, st, reason)
        return run, st, reason, res

    def reset(rep: int) -> None:
        """Run the scenario's pre_rep_reset (live only) so each rep starts from the same state."""
        cmd = sc.pre_rep_reset
        proc = subprocess.run(cmd, shell=True, cwd=REPO, capture_output=True, text=True)
        if turn_log:
            turn_log.emit("pre_rep_reset", case_id=sc.id, rep=rep, turn_index=rep, command=cmd, exit_code=proc.returncode)
        if proc.returncode != 0:
            raise ResetFailed(f"pre_rep_reset failed (exit {proc.returncode}): {cmd}: {proc.stderr.strip()}")

    def body() -> dict:
        try:
            if sc.scorer == "judge":
                _, st, reason, _ = turn(0)
                row.update(status=st, reason=reason, reps=1)
                return row

            def once() -> bool:
                nonlocal timeouts
                if run_deadline is not None and time.monotonic() >= run_deadline:
                    raise RunCapHit
                if time.monotonic() > deadline:
                    raise CaseTimeout
                if live and sc.pre_rep_reset:
                    reset(len(evidence))
                _, st, reason, res = turn(len(evidence))
                evidence.append({"rep": len(evidence) + 1, "verdict": st, "reason": reason, "wall_ms": rep_ms[-1],
                                 "evidence": res.evidence if res else {}})
                timeouts += st == "TIMEOUT"
                return st == "PASS"

            rr = run_repeated(sc, once, reps=n_reps)
            # The case reason comes from the failing rep(s), never just the last rep: a passing last rep
            # must not put a pass message beside a FAIL.
            failing = [e for e in evidence if e["verdict"] != "PASS"]
            shown = failing or evidence[-1:]
            reason = "; ".join(f"rep {e['rep']}/{rr.reps_run} {e['verdict']}: {e['reason']}" for e in shown) \
                if failing else evidence[-1]["reason"]
            judge_down = any(e["verdict"] == "NOT_RUN" for e in evidence)
            row.update(status="TIMEOUT" if timeouts else ("NOT_RUN" if judge_down else ("PASS" if rr.passed else "FAIL")), reps=rr.reps_run,
                       rule=rr.reduction_rule, pass_rate=round(rr.pass_rate, 3), threshold=rr.threshold,
                       reason=reason, evidence=shown[0]["evidence"],
                       rep_results=[{k: e[k] for k in ("rep", "verdict", "reason", "wall_ms")} | {"evidence": e["evidence"]}
                                    for e in evidence])
            if sc.scorer == "code+judge" and judge is None:
                row["note"] = "code half only; judge half not run at Stage 0"
        except RunCapHit:
            row.update(status="TIMEOUT", reps=len(evidence), reason=f"run cap hit after {len(evidence)} rep(s); remaining reps skipped")
        except CaseTimeout:
            row.update(status="TIMEOUT", reps=len(evidence),
                       reason=f"case budget {budget:.0f}s exceeded after {len(evidence)} rep(s); remaining reps skipped")
        except NoRecording:
            row.update(status="NO_RECORDING", reason="no offline fixture for this scenario")
        except LiveSurfaceUndecided as e:
            row.update(status="BLOCKED", reason=str(e))
        except (AuditQueryError, TraceAbsent, ResetFailed) as e:
            row.update(status="ERROR", reason=str(e))
        row["trace_source"] = ",".join(sorted(trace_sources))
        row["cli_warnings"] = cli_warnings
        return row

    if turn_log:
        turn_log.emit("case.start", case_id=sc.id, requester=requester.key)
    try:
        return body()
    finally:
        row["duration_ms"], row["rep_wall_ms"] = int((time.monotonic() - case_t0) * 1000), rep_ms
        if turn_log:
            if not row["status"]:  # the case died before it set a verdict (for example an unexpected exception)
                row.update(status="ERROR", reason=row["reason"] or "case ended without a verdict")
            turn_log.emit("case.end", case_id=sc.id, status=row["status"], reason=row["reason"], reps=row["reps"],
                          duration_ms=row["duration_ms"], rep_wall_ms=rep_ms)


def _latency(r: dict) -> str:
    """Case time, then each rep's time: `12.3s (4.1s, 4.0s)`. `-` for a case that never ran a turn."""
    reps = r.get("rep_wall_ms") or []
    if "duration_ms" not in r or not reps:
        return "-"
    return f"{r['duration_ms'] / 1000:.1f}s ({', '.join(f'{m / 1000:.1f}s' for m in reps)})"


def render_table(rows: list[dict], header: str) -> str:
    out = [header, "", "| Scenario | Requester | Scorer | Result | Reps | Latency | Reason |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['id']} | {r['requester']} | {r['scorer']} | {r['status']} | {r['reps']} | {_latency(r)} | {r['reason']} |")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="offline recorded transport; no network")
    mode.add_argument("--live", action="store_true", help="drive the real Operator CLI (dev host only)")
    ap.add_argument("--ids", help="comma-separated scenario IDs (default: the 14 starter cases)")
    ap.add_argument("--all-requesters", action="store_true", help="expand `any` to every provisioned requester")
    ap.add_argument("--reps", type=int, help="override reps; offline default is 1")
    ap.add_argument("--profile", default=os.environ.get("EVAL_PROFILE", "dev-erp"))
    ap.add_argument("--tag", default=os.environ.get("EVAL_TAG"), help="instance tag for --live (env EVAL_TAG)")
    ap.add_argument("--endpoint", default=os.environ.get("EVAL_SANDBOX_URL", "https://demo.qkeee.in"),
                    help="ERPNext URL the tag points at; must be in EVAL_SANDBOX_HOSTS (production guard)")
    ap.add_argument("--reset", action="store_true",
                    help="run EVAL_SANDBOX_RESET_CMD before the run (restores the snapshot; destructive)")
    ap.add_argument("--admin-requester", default="requester_system_manager", help="fixture used for audit/oracle reads unless EVAL_ADMIN_EMAIL is set")
    ap.add_argument("--out", type=Path, help="run directory for turns.jsonl, results.json and report.md "
                    "(default: evals/results/offline-dry-run or live-dry-run)")
    a = ap.parse_args(argv)

    scenarios = loader.filter_scenarios(loader.load_all(), starter_set=True)
    if a.ids:
        want = set(a.ids.split(","))
        scenarios = [s for s in scenarios if s.id in want]
    if a.dry_run:
        transport, endpoint, label = OfflineTransport(), OFFLINE_ENDPOINT, "OFFLINE DRY RUN (synthetic fixtures, no ERPNext, no agent) - NOT a live result"
        reps, model = (a.reps or 1), "offline-recorded"
    else:
        if not a.tag:
            ap.error("--live needs --tag or EVAL_TAG")
        transport, endpoint, label = LiveOperatorCliTransport(a.profile, a.tag), a.endpoint, "LIVE RUN"
        reps, model = a.reps, "see EVAL_ACTOR_MODEL"
    judge = build_judge(os.environ)
    try:
        sandbox = provision_sandbox(endpoint=endpoint)
    except ProductionGuardError as e:
        print(f"refusing to run: {e}", file=sys.stderr)
        return 2
    if a.reset:
        sandbox.reset()
    adapter = HermesAdapter(transport, sandbox, admin_requester=admin_reader(a.admin_requester),
                           audit_retry_delay=0 if a.dry_run else 1.0)

    out_dir = a.out or RESULTS_DIR / ("offline-dry-run" if a.dry_run else "live-dry-run")
    # Both modes start a fresh log, so a run dir holds exactly one run. Each record carries the run_id.
    run_timeout = float(os.environ.get("EVAL_RUN_TIMEOUT", 1200))
    todo = [(sc, r) for sc in scenarios for r in rq.resolve(sc.requester, all_requesters=a.all_requesters)]
    turn_log = TurnLog(out_dir / "turns.jsonl", fresh=True, run_id=adapter.run_id,
                       mode="offline_dry_run" if a.dry_run else "live", run_cap=run_timeout, total_cases=len(todo))
    run_deadline = time.monotonic() + run_timeout
    turn_log.emit("run.start", total_cases=len(todo), run_cap_s=run_timeout)
    turn_log.start_watcher(float(os.environ.get("EVAL_STALL_SECONDS", 300)))
    progress = notifier.maybe_start(turn_log.status_path, os.environ)  # off unless EVAL_NOTIFY=1; never fails the run
    rows, capped = [], False
    for i, (sc, r) in enumerate(todo):
        if time.monotonic() >= run_deadline:
            done = sum(x["reps"] > 0 or x["status"] != "TIMEOUT" for x in rows)
            reason = f"run cap {run_timeout:.0f}s hit after {done}/{len(todo)} cases"
            if not capped:
                turn_log.emit("cap.hit", reason=reason)
            capped = True
            for sc2, r2 in todo[i:]:
                rows.append({"id": sc2.id, "requester": r2.key, "scorer": sc2.scorer, "status": "TIMEOUT", "reps": 0,
                             "reason": reason})
                turn_log.emit("case.end", case_id=sc2.id, status="TIMEOUT", reason=reason, reps=0)
            break
        rows.append(score_one(adapter, sc, r, reps, judge, turn_log, run_deadline=run_deadline, live=not a.dry_run))
        if rows[-1]["reason"].startswith("run cap hit"):
            capped = True
            rows[-1]["reason"] = f"run cap {run_timeout:.0f}s hit after {i}/{len(todo)} cases (partway through this case)"
            turn_log.emit("cap.hit", reason=f"run cap {run_timeout:.0f}s hit after {i}/{len(todo)} cases")
    counts = {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows})}
    turn_log.emit("run.end", counts=counts, capped=capped)
    turn_log.stop_watcher()
    if progress:
        progress.stop()  # posts the run.end block
    cfg = run_config("offline_dry_run" if a.dry_run else "live", model, judge_identity(os.environ))
    generated = datetime.now(timezone.utc)
    table = render_table(rows, f"# {label}\n\ngenerated {dual(generated)} | run_id `{adapter.run_id}`{' | commit `' + cfg['repo_commit'] + '`' if cfg['repo_commit'] else ''} | SOUL.md sha256 `{cfg['soul_md_sha256'][:12]}`")
    print(table)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(table + "\n", encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(
        {"label": label, "live": not a.dry_run, "generated_at_utc": generated.isoformat(),
         "run_config": cfg, "results": rows}, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"\nsummary: {counts}")
    if capped:
        print(f"run cap {run_timeout:.0f}s hit: partial run, unrun cases marked TIMEOUT", file=sys.stderr)
        return 1
    return 1 if any(r["status"] in ("FAIL", "TIMEOUT", "ERROR") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
