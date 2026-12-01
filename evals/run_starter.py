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
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evals.adapters.hermes_adapter import (HermesAdapter, LiveOperatorCliTransport, LiveSurfaceUndecided,  # noqa: E402
                                           NoRecording, OfflineTransport)
from evals.fixtures import requesters as rq  # noqa: E402
from evals.fixtures.sandbox import OFFLINE_ENDPOINT, ProductionGuardError, provision_sandbox  # noqa: E402
from evals.harness import loader  # noqa: E402
from evals.harness.repeat_runner import run_repeated  # noqa: E402
from evals.scorers import code_checks  # noqa: E402
from evals.scorers.bare_judge import bare_judge  # noqa: E402

RESULTS_DIR = REPO / "evals" / "results"


def run_config(mode: str, model: str) -> dict:
    """CAP-8 stub: model name and SOUL.md content hash."""
    soul = hashlib.sha256((REPO / "SOUL.md").read_bytes()).hexdigest()
    sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"mode": mode, "actor_model": model, "soul_md_sha256": soul, "repo_commit": sha}


def score_one(adapter: HermesAdapter, sc: loader.Scenario, requester: rq.Requester, reps: int | None,
              judge) -> dict:
    row = {"id": sc.id, "requester": requester.key, "scorer": sc.scorer, "status": "", "reason": "", "reps": 0}
    try:
        if sc.scorer == "judge":
            run = adapter.run_scenario(sc, requester)
            j = bare_judge(sc, run.reply_text, judge)
            row.update(status=j.status, reason=j.reason, reps=1)
            return row
        evidence: list[dict] = []

        def once() -> bool:
            run = adapter.run_scenario(sc, requester, rep=len(evidence))
            res = code_checks.run_check(sc, run, adapter.reader.rows_for_run(run))
            evidence.append({"reason": res.reason, "evidence": res.evidence})
            return res.passed

        rr = run_repeated(sc, once, reps=reps)
        last = evidence[-1]
        row.update(status="PASS" if rr.passed else "FAIL", reps=rr.reps_run, rule=rr.reduction_rule,
                   reason=last["reason"], evidence=last["evidence"])
        if sc.scorer == "code+judge":
            row["note"] = "code half only; judge half not run at Stage 0"
    except NoRecording:
        row.update(status="NO_RECORDING", reason="no offline fixture for this scenario")
    except LiveSurfaceUndecided as e:
        row.update(status="BLOCKED", reason=str(e))
    return row


def render_table(rows: list[dict], header: str) -> str:
    out = [header, "", "| Scenario | Requester | Scorer | Result | Reps | Reason |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['id']} | {r['requester']} | {r['scorer']} | {r['status']} | {r['reps']} | {r['reason']} |")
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
    ap.add_argument("--admin-requester", default="requester_system_manager", help="requester used for audit/oracle reads")
    ap.add_argument("--out", type=Path, help="directory for results.json and report.md")
    a = ap.parse_args(argv)

    scenarios = loader.filter_scenarios(loader.load_all(), starter_set=True)
    if a.ids:
        want = set(a.ids.split(","))
        scenarios = [s for s in scenarios if s.id in want]
    if a.dry_run:
        transport, endpoint, label = OfflineTransport(), OFFLINE_ENDPOINT, "OFFLINE DRY RUN (synthetic fixtures, no ERPNext, no agent) - NOT a live result"
        reps, judge, model = (a.reps or 1), None, "offline-recorded"
    else:
        if not a.tag:
            ap.error("--live needs --tag or EVAL_TAG")
        transport, endpoint, label = LiveOperatorCliTransport(a.profile, a.tag), a.endpoint, "LIVE RUN"
        reps, judge, model = a.reps, None, "see EVAL_ACTOR_MODEL"
    try:
        sandbox = provision_sandbox(endpoint=endpoint)
    except ProductionGuardError as e:
        print(f"refusing to run: {e}", file=sys.stderr)
        return 2
    if a.reset:
        sandbox.reset()
    adapter = HermesAdapter(transport, sandbox, admin_requester=rq.get_requester(a.admin_requester))

    rows = []
    for sc in scenarios:
        for r in rq.resolve(sc.requester, all_requesters=a.all_requesters):
            rows.append(score_one(adapter, sc, r, reps, judge))
    cfg = run_config("offline_dry_run" if a.dry_run else "live", model)
    table = render_table(rows, f"# {label}\n\nrun_id `{adapter.run_id}` | commit `{cfg['repo_commit']}` | SOUL.md sha256 `{cfg['soul_md_sha256'][:12]}`")
    print(table)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.md").write_text(table + "\n", encoding="utf-8")
        (a.out / "results.json").write_text(json.dumps(
            {"label": label, "live": not a.dry_run, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
             "run_config": cfg, "results": rows}, indent=2, default=str) + "\n", encoding="utf-8")
    counts = {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows})}
    print(f"\nsummary: {counts}")
    return 1 if any(r["status"] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
