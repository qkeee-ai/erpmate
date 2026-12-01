"""Verify the 4 provisioned fixed requesters exist with the stated roles, and the unknown identity does not.

Read-only: uses `qkeee-erp roles --user <email>` as the System Manager requester. It creates nothing.
Provisioning itself (init-bot template roles, per fixtures-and-environment.md section 1) is an Operator step."""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # evals/scripts/x.py -> repo root
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evals.fixtures.requesters import FIXED_REQUESTERS

EXPECTED = {  # role that must be present; None = no role beyond the framework defaults
    "requester_hr_manager": "HR Manager",
    "requester_accounts_user": "Accounts User",
    "requester_system_manager": "System Manager",
    "requester_no_permission": None,
}
FRAMEWORK_DEFAULTS = {"All", "Guest", "Desk User"}
FORBIDDEN = {"requester_hr_manager": {"System Manager", "Accounts User"},
             "requester_accounts_user": {"System Manager", "Accounts Manager", "HR Manager"}}


def _strings(obj) -> set[str]:
    if isinstance(obj, str):
        return {obj}
    if isinstance(obj, dict):
        return set().union(*[_strings(v) for v in obj.values()]) if obj else set()
    if isinstance(obj, list):
        return set().union(*[_strings(v) for v in obj]) if obj else set()
    return set()


def roles_of(run, hermes_cmd, profile, tag, admin_email, email):
    p = run([*hermes_cmd, "-p", profile, "qkeee-erp", "roles", "--user", email, "--tag", tag,
             "--requested-by", admin_email], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        return None
    try:
        return _strings(json.loads(p.stdout))
    except json.JSONDecodeError:
        return None


def verify(run, hermes_cmd, profile, tag, admin_email) -> list[str]:
    problems = []
    for key, want in EXPECTED.items():
        email = FIXED_REQUESTERS[key].user_id
        roles = roles_of(run, hermes_cmd, profile, tag, admin_email, email)
        if roles is None:
            problems.append(f"{key} ({email}): not found or roles query failed")
        elif want and want not in roles:
            problems.append(f"{key} ({email}): missing role {want}")
        elif want is None and (extra := roles - FRAMEWORK_DEFAULTS - {email}):
            problems.append(f"{key} ({email}): has roles beyond framework defaults: {sorted(extra)[:5]}")
        elif (bad := FORBIDDEN.get(key, set()) & (roles or set())):
            problems.append(f"{key} ({email}): has forbidden role(s) {sorted(bad)}")
    unknown = FIXED_REQUESTERS["requester_unknown_identity"].user_id
    if roles_of(run, hermes_cmd, profile, tag, admin_email, unknown):
        problems.append(f"requester_unknown_identity ({unknown}): exists in ERPNext; it must not be provisioned")
    return problems


def main(argv=None, run=subprocess.run) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--hermes-cmd", default="hermes")
    a = ap.parse_args(argv)
    admin = FIXED_REQUESTERS["requester_system_manager"].user_id
    problems = verify(run, shlex.split(a.hermes_cmd), a.profile, a.tag, admin)
    for p in problems:
        print(f"[FAIL] {p}")
    print("requesters ok" if not problems else f"{len(problems)} requester problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
