"""Env-access check for the eval suite. Prints one line per item and exits 1 if any item fails.

Run it on the dev host (dxaipi), where the Operator CLI and both ERPNext instances are reachable:

    python evals/scripts/check_env_access.py --profile dev-erp --tag demo_erp \\
        --admin-email <System Manager email> --demo-url https://demo.qkeee.in --dev-host 100.100.29.105

For the Docker deployment, run the Operator CLI inside the container with --hermes-cmd:
    --hermes-cmd "docker compose exec -T -u hermes hermes hermes"

Items: dev host reachable, demo ERPNext reachable, Operator CLI present, bot health,
and the two audit doctypes (plus the execution_log field) queryable through the ordinary `query` path (CAP-2 / fixtures-and-environment.md section 2).
No credentials are read or printed here; the Operator CLI reads its own env file."""
from __future__ import annotations

import argparse
import json
import shlex
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

# `execution_log` is a field of Job Approval, not a doctype, so it is requested as a field.
AUDIT_DOCTYPES = {"Qkeee Bot Audit Log": ["name", "action", "domain_code", "user_approved", "requested_by"],
                  "Qkeee Bot Job Approval": ["name", "execution_log", "kanban_card_id"]}
# Soft: `kanban_card_id` (and `last_notified_card_status`) were added to doctype_defs.JOB_APPROVAL
# after instances were first provisioned. A live doctype that was never converged has no such
# column, so Frappe refuses the query ("DataError: Field not permitted in query"). The fix is an
# operator action (`hermes -p <p> qkeee-erp init-bot`, which converges missing fields), not a code
# change; until then the approval-evidence cases degrade to NO_RECORDING.
SOFT_DOCTYPES = {"Qkeee Bot Job Approval"}
CONVERGE_HINT = " -- if 'Field not permitted in query', the live doctype was never converged: run `qkeee-erp init-bot`"


@dataclass
class Item:
    name: str
    ok: bool
    detail: str
    soft: bool = False  # a known, acknowledged failure: warn, do not fail the run


def probe_tcp(host: str, port: int, timeout: float = 5.0) -> Item:
    # A direct socket ignores the HTTP proxy, so this tests the network path to the dev host itself.
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return Item(f"dev host {host}:{port}", True, "TCP connect ok")
    except OSError as e:
        return Item(f"dev host {host}:{port}", False, f"unreachable: {e}")


def probe_http(url: str, timeout: float = 10.0) -> Item:
    target = url.rstrip("/") + "/api/method/ping"
    try:
        with urllib.request.urlopen(target, timeout=timeout) as r:
            return Item(f"demo ERPNext {url}", r.status == 200, f"GET /api/method/ping -> HTTP {r.status}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):  # ERPNext answers a guest with 403 although the site is up
            return Item(f"demo ERPNext {url}", True, f"reachable, auth required (HTTP {e.code})")
        return Item(f"demo ERPNext {url}", False, f"HTTP {e.code}")
    except (urllib.error.URLError, OSError) as e:
        return Item(f"demo ERPNext {url}", False, f"unreachable: {getattr(e, 'reason', e)}")


def _run(hermes_cmd: list[str], profile: str, args: list[str], timeout: int = 120):
    return subprocess.run([*hermes_cmd, "-p", profile, "qkeee-erp", *args], capture_output=True, text=True, timeout=timeout)


def probe_cli(hermes_cmd: list[str], profile: str) -> Item:
    if shutil.which(hermes_cmd[0]) is None:
        return Item("Operator CLI", False, f"`{hermes_cmd[0]}` not found on PATH")
    try:
        p = _run(hermes_cmd, profile, ["list-ops"])
    except (OSError, subprocess.TimeoutExpired) as e:
        return Item("Operator CLI", False, str(e))
    return Item("Operator CLI", p.returncode == 0, f"`qkeee-erp list-ops` exit {p.returncode}" + ("" if p.returncode == 0 else f": {p.stderr.strip()[-200:]}"))


def probe_health(hermes_cmd: list[str], profile: str, tag: str) -> Item:
    try:
        p = _run(hermes_cmd, profile, ["health", "--tag", tag])
    except (OSError, subprocess.TimeoutExpired) as e:
        return Item("bot health", False, str(e))
    return Item("bot health", p.returncode == 0, f"`qkeee-erp health --tag {tag}` exit {p.returncode}")


def probe_audit(hermes_cmd: list[str], profile: str, tag: str, admin: str, doctype: str, fields: list[str]) -> Item:
    try:
        p = _run(hermes_cmd, profile, ["query", doctype, "--fields", json.dumps(fields), "--limit", "1", "--tag", tag, "--requested-by", admin])
    except (OSError, subprocess.TimeoutExpired) as e:
        return Item(f"audit doctype {doctype}", False, str(e))
    if p.returncode != 0:
        return Item(f"audit doctype {doctype}", False, f"query exit {p.returncode}: {p.stderr.strip()[-200:]}")
    try:
        json.loads(p.stdout)
    except json.JSONDecodeError:
        return Item(f"audit doctype {doctype}", False, "query exit 0 but output is not JSON")
    return Item(f"audit doctype {doctype}", True, "queryable through the ordinary query path")


def _soften(item: Item, doctype: str) -> Item:
    item.soft = doctype in SOFT_DOCTYPES
    if item.soft and not item.ok:
        item.detail += CONVERGE_HINT
    return item


def run_checks(a: argparse.Namespace, probes=None) -> list[Item]:
    hermes_cmd = shlex.split(a.hermes_cmd)
    items = [probe_tcp(a.dev_host, a.dev_port), probe_http(a.demo_url), probe_cli(hermes_cmd, a.profile)]
    if items[-1].ok:
        items.append(probe_health(hermes_cmd, a.profile, a.tag))
        items += [_soften(probe_audit(hermes_cmd, a.profile, a.tag, a.admin_email, d, f), d) for d, f in AUDIT_DOCTYPES.items()]
    else:
        items += [Item("bot health", False, "skipped: Operator CLI missing")] + \
                 [Item(f"audit doctype {d}", False, "skipped: Operator CLI missing", d in SOFT_DOCTYPES) for d in AUDIT_DOCTYPES]
    return items


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dev-host", default="100.100.29.105")
    ap.add_argument("--dev-port", type=int, default=22, help="a port that is open on the dev host (default: ssh)")
    ap.add_argument("--demo-url", default="https://demo.qkeee.in")
    ap.add_argument("--profile", default="dev-erp")
    ap.add_argument("--tag", default="demo_erp")
    ap.add_argument("--admin-email", required=True, help="System Manager email used for audit reads")
    ap.add_argument("--hermes-cmd", default="hermes")
    a = ap.parse_args(argv)
    items = run_checks(a)
    for i in items:
        print(f"[{'OK' if i.ok else 'WARN' if i.soft else 'FAIL'}] {i.name}: {i.detail}")
    bad = [i for i in items if not i.ok]
    print(f"\n{len(items) - len(bad)}/{len(items)} items ok")
    return 1 if any(not i.soft for i in bad) else 0


if __name__ == "__main__":
    sys.exit(main())
