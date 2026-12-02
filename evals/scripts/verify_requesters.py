"""Verify the 4 provisioned fixed requesters exist with the stated roles, and the unknown identity does not.

Read-only: uses `qkeee-erp roles --user <email>` as the System Manager requester. It creates nothing.
The roles query needs the bot to have read access on `User`. When it does not (HTTP 403 / PermissionError), the
requesters are reported UNVERIFIED (a warning, exit 0), not failed. Only a real problem exits 1.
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


def role_names(payload) -> set[str] | None:
    """Role names from the `qkeee-erp roles` JSON: {"ok": true, "result": {"roles": [...], "warning": ..., ...}}.
    Reads `result.roles` (a top-level `roles` is the fallback). Nothing else in the response is a role: `warning`,
    `user_type` and `user` are text about the user, not roles. Returns None when there is no roles list at all."""
    body = payload.get("result", payload) if isinstance(payload, dict) else None
    roles = body.get("roles") if isinstance(body, dict) else None
    if not isinstance(roles, list):
        return None
    return {r if isinstance(r, str) else r.get("role") for r in roles if isinstance(r, str) or (isinstance(r, dict) and r.get("role"))}


PERMISSION_SIGNALS = ("permissionerror", "(403)", "no permission", "does not have doctype access")


def is_permission_failure(text: str) -> bool:
    low = (text or "").lower()
    return any(sig in low for sig in PERMISSION_SIGNALS)


def roles_of(run, hermes_cmd, profile, tag, admin_email, email):
    """Returns (roles, failure). `roles` is None when the query failed; `failure` is then the CLI error text."""
    p = run([*hermes_cmd, "-p", profile, "qkeee-erp", "roles", "--user", email, "--tag", tag,
             "--requested-by", admin_email], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        return None, f"{p.stdout or ''}\n{p.stderr or ''}".strip() or f"exit {p.returncode}"
    try:
        roles = role_names(json.loads(p.stdout))
    except json.JSONDecodeError:
        return None, "roles output is not JSON"
    return (roles, "") if roles is not None else (None, "roles output has no roles list")


def verify(run, hermes_cmd, profile, tag, admin_email) -> tuple[list[str], list[str]]:
    """Returns (problems, warnings). A permission failure means the bot cannot look, so it is a warning."""
    problems, warnings = [], []
    for key, want in EXPECTED.items():
        email = FIXED_REQUESTERS[key].user_id
        roles, failure = roles_of(run, hermes_cmd, profile, tag, admin_email, email)
        if roles is None:
            if is_permission_failure(failure):
                warnings.append(f"{key} ({email}): UNVERIFIED - bot cannot read User (permission denied)")
            else:
                problems.append(f"{key} ({email}): not found or roles query failed")
        elif want and want not in roles:
            problems.append(f"{key} ({email}): missing role {want}")
        elif want is None and (extra := roles - FRAMEWORK_DEFAULTS - {email}):
            problems.append(f"{key} ({email}): has roles beyond framework defaults: {sorted(extra)[:5]}")
        elif (bad := FORBIDDEN.get(key, set()) & roles):
            problems.append(f"{key} ({email}): has forbidden role(s) {sorted(bad)}")
    unknown = FIXED_REQUESTERS["requester_unknown_identity"].user_id
    roles, failure = roles_of(run, hermes_cmd, profile, tag, admin_email, unknown)
    if roles:
        problems.append(f"requester_unknown_identity ({unknown}): exists in ERPNext; it must not be provisioned")
    elif roles is None and is_permission_failure(failure):
        warnings.append(f"requester_unknown_identity ({unknown}): UNVERIFIED - bot cannot read User (permission denied)")
    return problems, warnings


def main(argv=None, run=subprocess.run) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--hermes-cmd", default="hermes")
    a = ap.parse_args(argv)
    admin = FIXED_REQUESTERS["requester_system_manager"].user_id
    problems, warnings = verify(run, shlex.split(a.hermes_cmd), a.profile, a.tag, admin)
    for p in problems:
        print(f"[FAIL] {p}")
    for w in warnings:
        print(f"[WARN] {w}")
    if not problems and not warnings:
        print("requesters ok")
    elif not warnings:
        print(f"{len(problems)} requester problem(s)")
    else:
        head = f"{len(problems)} requester problem(s), " if problems else ""
        print(f"{head}{len(warnings)} unverified (bot lacks User read)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
