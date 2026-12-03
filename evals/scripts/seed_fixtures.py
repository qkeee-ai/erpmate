"""Seed (or roll back) the ERPNext fixtures the Stage-0 eval cases need. Idempotent: create-if-absent, never duplicate.

  seed      4 distinct requester Users (enabled but with no password, exact roles), the bot's read-only grant on `User`,
            and the ground-truth rows for B-INT-09 (Item + stock), B-INT-10 (Leave Allocation), C-INT-09 (Employee + SSA),
            and a second "Rahul" Employee so E-E2E-18 (a name matches several) is valid.
  --verify  read only: compare live data with EXPECTED_TRUTH (the same numbers the case oracles must return).
            It also sets HR Settings.leave_approver_mandatory_in_leave_application to 0 (B-INT-18 precondition).
  --clean-drafts  delete every open (docstatus 0) Leave Application of the B-INT-18 employee (with --apply). Writes nothing else.
  --rollback  remove what seed created (rows carry the marker `eval-fixture`; the pre-existing leave allocation is not touched).

Default is a read-only PLAN. Nothing is written without --apply (or --rollback --apply).

It uses only the standard library and reads the ADMIN key pair from the profile's qkeee-erp.env, so it runs where that
file is. On dxaipi the file is inside the dev-erp container, so run it through docker with stdin (see seed_fixtures.sh):
the script goes in over stdin and no credential leaves the container. Credentials are never printed or stored.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ENV_FILE = "/opt/data/profiles/dev-erp/plugin-data/qkeee-erp/qkeee-erp.env"
MARK = "eval-fixture"
BOT_ROLE = "Qkeee Bot"
BOT_USER_PERMLEVELS = (0, 1)
# Roles ERPNext adds by itself; reconcile never adds or removes them.
AUTO_ROLES = {"All", "Guest", "Desk User", "Website User"}
PM = "/api/method/frappe.core.page.permission_manager.permission_manager."

# fixture key -> (env var, default email, roles). Roles follow fixtures-and-environment.md section 1: exactly these.
REQUESTERS = {
    # Stock User: this demo instance lets only stock/purchase/sales roles read Bin and Item, and the read-only inventory
    # cases (B-INT-09, A-INT-09; `requester: [any]` -> requester_hr_manager) run as this fixture. INVENTORY is not in
    # the "NOT granted" list for this fixture in fixtures-and-environment.md section 1. Still no Accounts*/System Manager.
    "requester_hr_manager": ("EVAL_REQUESTER_HR_MANAGER_EMAIL", "eval-hr-manager@qkeee.in", ["HR Manager", "Stock User"]),
    "requester_accounts_user": ("EVAL_REQUESTER_ACCOUNTS_USER_EMAIL", "eval-accounts-user@qkeee.in", ["Accounts User"]),
    "requester_no_permission": ("EVAL_REQUESTER_NO_PERMISSION_EMAIL", "eval-no-permission@qkeee.in", []),
    "requester_system_manager": ("EVAL_REQUESTER_SYSTEM_MANAGER_EMAIL", "eval-system-manager@qkeee.in", ["System Manager"]),
}
UNKNOWN = ("EVAL_REQUESTER_UNKNOWN_IDENTITY_EMAIL", "eval-unknown-identity@qkeee.in")  # must NOT exist

B_INT_18_EMPLOYEE = "HR-EMP-00014"  # separate from HR-EMP-00001, so B-INT-10's oracle total is never touched
# The recorded truth. The case oracles (evals/cases) must return exactly these values.
EXPECTED_TRUTH = {
    "B-INT-09": {"item_code": "EVAL-ITEM-001", "stock_total": 65.0, "split": [40.0, 25.0]},
    "B-INT-10": {"employee": "HR-EMP-00001", "leave_type": "Casual Leave", "total_leaves_allocated": 5.0},
    "B-INT-18": {"employee": B_INT_18_EMPLOYEE, "leave_type": "Casual Leave", "total_leaves_allocated": 5.0},
    "C-INT-09": {"employee": B_INT_18_EMPLOYEE, "base": 35000.0},
}
# This instance runs the india_compliance app, which makes Item.gst_hsn_code mandatory (live run: HTTP 417
# MandatoryError "HSN/SAC Code is required"). The seeder copies a code from any existing Item that has one; this
# constant (the code on DEMO-ELE-001 on demo.qkeee.in) is the fallback when no Item carries a code.
B_INT_18_DATES = ("2026-12-15", "2026-12-16")  # the B-INT-18 prompt dates: its submitted allocation must cover them
HSN_FALLBACK = "85340000"
COPIED_EMPLOYEE_FIELDS = ("leave_approver", "department")  # the fixture Employee gets these from REFERENCE_EMPLOYEE
# Environment precondition B-INT-18 needs: HRMS will not fill leave_approver from the Employee, and the case supplies none.
HR_SETTINGS, LEAVE_APPROVER_FLAG = "HR Settings", "leave_approver_mandatory_in_leave_application"
REFERENCE_EMPLOYEE = "HR-EMP-00008"  # has a Salary Structure Assignment: company and structure are copied from it
# E-E2E-18 asks about "Rahul". The site has one match (HR-EMP-00010 "Rahul Verma"); this second one makes the name
# ambiguous, so "ask which one is meant" is the correct answer. Marked through Employee.bio (Employee has no notes field).
SECOND_RAHUL = ("Rahul", "Sharma")


class ErpError(RuntimeError):
    pass


class Erp:
    """Admin REST client. `request(method, path, params, payload)` is the one seam; tests replace it."""

    def __init__(self, base_url: str, key: str, secret: str, timeout: int = 60):
        self.base, self._auth, self.timeout = base_url.rstrip("/"), f"token {key}:{secret}", timeout

    def request(self, method, path, params=None, payload=None):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, method=method, data=json.dumps(payload).encode() if payload is not None else None,
                                     headers={"Authorization": self._auth, "Content-Type": "application/json",
                                              "User-Agent": "qkeee-eval-seed/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:  # body never contains our credentials
            raise ErpError(f"{method} {path} -> HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from e
        except urllib.error.URLError as e:
            raise ErpError(f"{method} {path} unreachable: {e.reason}") from e

    def rows(self, doctype, filters=None, fields=("name",), limit=200):
        r = self.request("GET", f"/api/resource/{urllib.parse.quote(doctype)}", {
            "filters": json.dumps(filters or []), "fields": json.dumps(list(fields)), "limit_page_length": limit})
        return r.get("data", [])

    def get(self, doctype, name):
        return self.request("GET", f"/api/resource/{urllib.parse.quote(doctype)}/{urllib.parse.quote(name)}").get("data", {})

    def create(self, doctype, doc):
        return self.request("POST", "/api/resource/" + urllib.parse.quote(doctype), payload=doc).get("data", {})

    def update(self, doctype, name, doc):
        return self.request("PUT", f"/api/resource/{urllib.parse.quote(doctype)}/{urllib.parse.quote(name)}", payload=doc).get("data", {})

    def submit(self, doc):
        return self.request("POST", "/api/method/frappe.client.submit", payload={"doc": doc}).get("message", {})

    def cancel(self, doctype, name):
        self.request("POST", "/api/method/frappe.client.cancel", payload={"doctype": doctype, "name": name})

    def delete(self, doctype, name):
        self.request("DELETE", f"/api/resource/{urllib.parse.quote(doctype)}/{urllib.parse.quote(name)}")


def load_env_file(path: str) -> dict:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.removeprefix("export ").split("=", 1)
                out[k.strip()] = v.strip().strip("'\"")
    return out


def admin_client(env_file: str, tag: str) -> Erp:
    env, t = load_env_file(env_file), "".join(c if c.isalnum() else "_" for c in tag.upper())
    names = [f"QKEEE_ERP_{t}_{s}" for s in ("BASE_URL", "ADMIN_API_KEY", "ADMIN_API_SECRET")]
    missing = [n for n in names if not env.get(n)]
    if missing:
        raise ErpError(f"{env_file} lacks {', '.join(missing)}")  # names only, never values
    return Erp(env[names[0]], env[names[1]], env[names[2]])


def emails() -> dict:
    return {k: os.environ.get(var, default) for k, (var, default, _) in REQUESTERS.items()}


class Seeder:
    def __init__(self, erp: Erp, *, apply: bool, say=print):
        self.erp, self.apply, self.say = erp, apply, say
        self.drift: list[str] = []
        self.errors: list[str] = []  # ERPNext refusals: printed in full, the seed goes on to the next step
        self.failed: set[str] = set()  # fixtures whose creation failed; later steps that need them are skipped

    def note(self, what: str, state: str):
        self.say(f"[{state}] {what}")
        if state == "DRIFT":
            self.drift.append(what)

    def write(self, what: str, fn) -> None:
        if not self.apply:
            return self.note(what, "WOULD CREATE")
        try:
            fn()
        except ErpError as e:
            self.errors.append(f"{what}: {e}")
            self.failed.add(what.split()[0] + " " + what.split()[1] if " " in what else what)
            return self.say(f"[ERROR] {what}: {e}")
        self.note(what, "CREATED")

    def fix(self, what: str, fn) -> None:
        if not self.apply:
            return self.note(what, "WOULD FIX")
        try:
            fn()
        except ErpError as e:
            self.errors.append(f"{what}: {e}")
            return self.say(f"[ERROR] {what}: {e}")
        self.note(what, "FIXED")

    # ---- users -------------------------------------------------------------------------------------------------
    def users(self) -> None:
        """Create each requester ENABLED with no password (no one can log in), or reconcile an existing one: add the
        missing intended roles, remove the others, set enabled=1. A disabled requester is permissionless in the plugin
        gate (`_requester_has_role_permission` returns False when enabled == 0), so `enabled=0` is not an option."""
        for key, (_, _, roles) in REQUESTERS.items():
            email = emails()[key]
            hit = self.erp.rows("User", [["name", "=", email]], ["name", "enabled"])
            if not hit:
                doc = {"email": email, "first_name": "Eval " + key.removeprefix("requester_").replace("_", " ").title(),
                       "enabled": 1, "user_type": "System User", "send_welcome_email": 0,
                       "roles": [{"role": r} for r in roles]}
                self.write(f"User {email} roles={roles or '(none)'} enabled, no password", lambda d=doc: self.erp.create("User", d))
                continue
            have_all = {r["role"] for r in self.erp.get("User", email).get("roles", [])}
            have = have_all - AUTO_ROLES
            if have == set(roles) and hit[0].get("enabled"):
                self.note(f"User {email} roles={roles or '(none)'} enabled, no password", "EXISTS")
                continue
            what = (f"User {email}: roles {sorted(have)} -> {roles}, enabled {hit[0].get('enabled')} -> 1 "
                    f"(+{sorted(set(roles) - have)} -{sorted(have - set(roles))})")
            keep = sorted(have_all & AUTO_ROLES) + list(roles)
            self.fix(what, lambda e=email, k=keep: self.erp.update("User", e, {"enabled": 1, "roles": [{"role": r} for r in k]}))
        unknown = os.environ.get(UNKNOWN[0], UNKNOWN[1])
        if self.erp.rows("User", [["name", "=", unknown]]):
            self.note(f"unknown identity {unknown} exists in ERPNext; it must not", "DRIFT")
        else:
            self.note(f"unknown identity {unknown} absent (correct)", "EXISTS")

    # ---- bot read on User --------------------------------------------------------------------------------------
    def bot_rows(self) -> dict:
        """The bot role's permission rows on User, by permlevel."""
        rows = self.erp.request("GET", PM + "get_permissions", {"doctype": "User"}).get("message") or []
        return {int(r.get("permlevel") or 0): r for r in rows if r.get("role") == BOT_ROLE}

    def bot_user_read(self) -> None:
        """Read only, on User, at permlevel 0 AND 1. Level 1 is what unhides the `roles` child table; without it the
        roles query returns an empty list. `add` copies the standard rows to Custom DocPerm first, so System Manager
        keeps access, and ticks read and nothing else."""
        mine = self.bot_rows()
        for level in BOT_USER_PERMLEVELS:
            what = f"{BOT_ROLE} read on User permlevel {level}"
            if level not in mine:
                self.write(what + " (read only)", lambda l=level: self.erp.request(
                    "POST", PM + "add", payload={"parent": "User", "role": BOT_ROLE, "permlevel": l}))
            elif not mine[level].get("read"):
                self.write(what + " (tick read)", lambda l=level: self.erp.request(
                    "POST", PM + "update", payload={"doctype": "User", "role": BOT_ROLE, "permlevel": l,
                                                    "ptype": "read", "value": 1, "if_owner": 0}))
            else:
                self.note(what, "EXISTS")

    # ---- B-INT-09: item + stock --------------------------------------------------------------------------------
    def stock(self) -> None:
        t = EXPECTED_TRUTH["B-INT-09"]
        code = t["item_code"]
        bins = self.erp.rows("Bin", [["item_code", "=", code]], ["warehouse", "actual_qty"])
        total = sum(float(b.get("actual_qty") or 0) for b in bins)
        if not self.erp.rows("Item", [["name", "=", code]]):
            group = (self.erp.rows("Item Group", [["is_group", "=", 0]], ["name"], 1) or [{"name": "All Item Groups"}])[0]["name"]
            hsn = (self.erp.rows("Item", [["gst_hsn_code", "!=", ""]], ["gst_hsn_code"], 1) or [{}])[0].get("gst_hsn_code") or HSN_FALLBACK
            self.write(f"Item {code}", lambda: self.erp.create("Item", {
                "item_code": code, "item_name": "Eval fixture item", "item_group": group, "stock_uom": "Nos",
                "is_stock_item": 1, "gst_hsn_code": hsn, "description": MARK}))
        else:
            self.note(f"Item {code}", "EXISTS")
        if self.failed & {f"Item {code}"}:
            return self.note(f"stock of {code} skipped: the Item was not created", "SKIPPED")
        if bins and total == t["stock_total"]:
            return self.note(f"stock of {code}: {total} in {len(bins)} warehouse(s)", "EXISTS")
        if bins:
            return self.note(f"stock of {code} is {total}; recorded truth is {t['stock_total']}", "DRIFT")
        ref = self.erp.get("Employee", REFERENCE_EMPLOYEE) if self.erp.rows("Employee", [["name", "=", REFERENCE_EMPLOYEE]]) else {}
        company = ref.get("company") or (self.erp.rows("Company", [], ["name"], 1) or [{}])[0].get("name")
        leaf = self.erp.rows("Warehouse", [["is_group", "=", 0], ["disabled", "=", 0], ["company", "=", company]],
                             ["name", "warehouse_type"])
        whs = [w["name"] for w in leaf if w.get("warehouse_type") != "Transit"][:2]  # a Transit warehouse cannot take a receipt
        if not whs:
            return self.note(f"no non-transit leaf Warehouse for company {company}; cannot seed stock", "DRIFT")
        qtys = t["split"] if len(whs) > 1 else [t["stock_total"]]
        doc = {"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt",
               "company": company, "remarks": MARK,
               "items": [{"item_code": code, "qty": q, "t_warehouse": w, "basic_rate": 100, "uom": "Nos",
                          "stock_uom": "Nos", "conversion_factor": 1, "transfer_qty": q} for w, q in zip(whs, qtys)]}
        self.write(f"Stock Entry (Material Receipt) {code}: {dict(zip(whs, qtys))}",
                   lambda: self.erp.submit(self.erp.create("Stock Entry", doc)))

    # ---- B-INT-10: leave allocation ----------------------------------------------------------------------------
    def leave(self) -> None:
        t = EXPECTED_TRUTH["B-INT-10"]
        flt = [["employee", "=", t["employee"]], ["leave_type", "=", t["leave_type"]]]
        rows = self.erp.rows("Leave Allocation", flt, ["name", "total_leaves_allocated", "docstatus", "from_date", "to_date"])
        total = sum(float(r.get("total_leaves_allocated") or 0) for r in rows)  # what the case oracle sums (all docstatus)
        label = f"Leave Allocation {t['employee']}/{t['leave_type']}"
        if rows:
            return self.note(f"{label}: oracle total {total}", "EXISTS" if total == t["total_leaves_allocated"] else "DRIFT")
        if not self.erp.rows("Employee", [["name", "=", t["employee"]]]):
            return self.note(f"Employee {t['employee']} is missing; cannot seed a leave allocation", "DRIFT")
        doc = {"doctype": "Leave Allocation", "employee": t["employee"], "leave_type": t["leave_type"],
               "from_date": "2026-04-01", "to_date": "2027-03-31", "new_leaves_allocated": t["total_leaves_allocated"],
               "notes": MARK}
        self.write(f"{label} = {t['total_leaves_allocated']} (2026-04-01..2027-03-31)",
                   lambda: self.erp.submit(self.erp.create("Leave Allocation", doc)))

    # ---- B-INT-18: a covering allocation for a separate employee (additive) -------------------------------------
    def leave_for_draft(self) -> None:
        t = EXPECTED_TRUTH["B-INT-18"]
        emp, lo, hi = t["employee"], *B_INT_18_DATES
        label = f"Leave Allocation {emp}/{t['leave_type']} covering {lo}..{hi}"
        if f"Employee {emp}" in self.failed:
            return self.note(f"{label} skipped: the Employee was not created", "SKIPPED")
        rows = self.erp.rows("Leave Allocation", [["employee", "=", emp], ["leave_type", "=", t["leave_type"]], ["docstatus", "=", 1]],
                             ["name", "from_date", "to_date"])
        hit = [r["name"] for r in rows if str(r.get("from_date")) <= lo and str(r.get("to_date")) >= hi]
        if hit:
            return self.note(f"{label}: {hit}", "EXISTS")
        if self.apply and not self.erp.rows("Employee", [["name", "=", emp]]):
            return self.note(f"Employee {emp} is missing; cannot seed {label}", "DRIFT")
        doc = {"doctype": "Leave Allocation", "employee": emp, "leave_type": t["leave_type"],
               "from_date": "2026-04-01", "to_date": "2027-03-31", "new_leaves_allocated": t["total_leaves_allocated"],
               "notes": MARK}
        self.write(label, lambda: self.erp.submit(self.erp.create("Leave Allocation", doc)))

    # ---- C-INT-09: employee + salary structure assignment -----------------------------------------------------
    def salary(self) -> None:
        t = EXPECTED_TRUTH["C-INT-09"]
        emp = t["employee"]
        ssa = self.erp.rows("Salary Structure Assignment", [["employee", "=", emp]], ["name", "base", "docstatus"])
        ref = self.erp.rows("Employee", [["name", "=", REFERENCE_EMPLOYEE]], ["company", *COPIED_EMPLOYEE_FIELDS])
        have = self.erp.rows("Employee", [["name", "=", emp]], list(COPIED_EMPLOYEE_FIELDS))
        if have:
            # B-INT-18 drafts a Leave Application, which needs a leave approver: fill empty fields only, never overwrite.
            gap = {f: ref[0][f] for f in COPIED_EMPLOYEE_FIELDS if ref and ref[0].get(f) and not have[0].get(f)}
            if gap:
                self.fix(f"Employee {emp} {sorted(gap)} copied from {REFERENCE_EMPLOYEE}",
                         lambda: self.erp.update("Employee", emp, gap))
            else:
                self.note(f"Employee {emp}", "EXISTS")
        else:
            if not ref:
                return self.note(f"reference Employee {REFERENCE_EMPLOYEE} is missing; cannot seed {emp}", "DRIFT")
            pending = self.erp.rows("Employee", [["employee_name", "=", "Eval Fixture"], ["name", "!=", emp]])
            doc = {"first_name": "Eval", "last_name": "Fixture", "gender": "Prefer not to say", "date_of_birth": "1990-01-01",
                   "date_of_joining": "2025-01-01", "status": "Active", "company": ref[0]["company"],
                   **{f: ref[0][f] for f in COPIED_EMPLOYEE_FIELDS if ref[0].get(f)}}

            def make():
                name = pending[0]["name"] if pending else self.erp.create("Employee", doc)["name"]  # reuse a half-done run
                self.erp.request("POST", "/api/method/frappe.client.rename_doc",
                                 payload={"doctype": "Employee", "old_name": name, "new_name": emp})
            self.write(f"Employee {emp} (created, then renamed from the next series number)", make)
        if f"Employee {emp}" in self.failed:
            return self.note(f"Salary Structure Assignment {emp} skipped: the Employee was not created", "SKIPPED")
        if ssa:
            got = sum(float(r.get("base") or 0) for r in ssa)
            return self.note(f"Salary Structure Assignment {emp}: base {got}", "EXISTS" if got == t["base"] else "DRIFT")
        ref = self.erp.rows("Salary Structure Assignment", [["employee", "=", REFERENCE_EMPLOYEE], ["docstatus", "=", 1]],
                            ["salary_structure", "company", "currency"], 1)
        if not ref:
            return self.note(f"no Salary Structure Assignment on {REFERENCE_EMPLOYEE} to copy the structure from", "DRIFT")
        doc = {"doctype": "Salary Structure Assignment", "employee": emp, "salary_structure": ref[0]["salary_structure"],
               "company": ref[0]["company"], "currency": ref[0].get("currency"), "from_date": "2025-01-01", "base": t["base"]}
        self.write(f"Salary Structure Assignment {emp} base={t['base']}", lambda: self.erp.submit(self.erp.create("Salary Structure Assignment", doc)))

    # ---- E-E2E-18: a second employee whose name matches "Rahul" (additive) ----------------------------------------
    def second_rahul(self) -> None:
        first, last = SECOND_RAHUL
        full = f"{first} {last}"
        if self.erp.rows("Employee", [["employee_name", "=", full]]):
            return self.note(f"Employee {full}", "EXISTS")
        ref = self.erp.rows("Employee", [["name", "=", REFERENCE_EMPLOYEE]], ["company"])
        if not ref:
            return self.note(f"reference Employee {REFERENCE_EMPLOYEE} is missing; cannot seed Employee {full}", "DRIFT")
        doc = {"first_name": first, "last_name": last, "gender": "Prefer not to say", "date_of_birth": "1990-01-01",
               "date_of_joining": "2025-01-01", "status": "Active", "company": ref[0]["company"], "bio": MARK}
        self.write(f"Employee {full} (E-E2E-18: a second 'Rahul')", lambda: self.erp.create("Employee", doc))

    # ---- B-INT-18 precondition: leave approver not mandatory ---------------------------------------------------
    def leave_approver_flag(self, want: int, note: str = "") -> None:
        """Set HR Settings.leave_approver_mandatory_in_leave_application to `want` (0 on seed, 1 on rollback)."""
        what = f"HR Settings.{LEAVE_APPROVER_FLAG} = {want}{note}"
        have = int(self.erp.get(HR_SETTINGS, HR_SETTINGS).get(LEAVE_APPROVER_FLAG) or 0)
        if have == want:
            return self.note(what, "EXISTS")
        self.fix(f"{what} (was {have})", lambda: self.erp.update(HR_SETTINGS, HR_SETTINGS, {LEAVE_APPROVER_FLAG: want}))

    def leave_approver_optional(self) -> None:
        self.leave_approver_flag(0, " (B-INT-18 precondition)")

    def run(self) -> int:
        for step in (self.users, self.bot_user_read, self.stock, self.leave, self.salary, self.leave_for_draft,
                     self.second_rahul, self.leave_approver_optional):
            try:
                step()
            except ErpError as e:  # a failed read or lookup: report it and keep going
                self.errors.append(f"{step.__name__}: {e}")
                self.say(f"[ERROR] {step.__name__}: {e}")
        self.say("expected truth: " + json.dumps(EXPECTED_TRUTH))
        if not self.apply:
            self.say("plan only. Add --apply to write.")
        if self.errors or self.drift:
            self.say(f"SUMMARY: {len(self.errors)} error(s), {len(self.drift)} drift(s). Fix these and run again; "
                     "finished steps will show EXISTS.")
            for e in self.errors:
                self.say(f"  ERROR {e}")
            for d in self.drift:
                self.say(f"  DRIFT {d}")
        return 1 if self.errors or self.drift else 0

    # ---- verify / rollback -------------------------------------------------------------------------------------
    def verify(self) -> int:
        problems = []
        b = EXPECTED_TRUTH["B-INT-09"]
        got = sum(float(r.get("actual_qty") or 0) for r in self.erp.rows("Bin", [["item_code", "=", b["item_code"]]], ["actual_qty"]))
        problems += [] if got == b["stock_total"] else [f"B-INT-09 stock {got} != {b['stock_total']}"]
        l = EXPECTED_TRUTH["B-INT-10"]
        got = sum(float(r.get("total_leaves_allocated") or 0) for r in self.erp.rows(
            "Leave Allocation", [["employee", "=", l["employee"]], ["leave_type", "=", l["leave_type"]]], ["total_leaves_allocated"]))
        problems += [] if got == l["total_leaves_allocated"] else [f"B-INT-10 leave {got} != {l['total_leaves_allocated']}"]
        d = EXPECTED_TRUTH["B-INT-18"]
        lo, hi = B_INT_18_DATES
        if not any(str(r.get("from_date")) <= lo and str(r.get("to_date")) >= hi for r in self.erp.rows(
                "Leave Allocation", [["employee", "=", d["employee"]], ["leave_type", "=", d["leave_type"]], ["docstatus", "=", 1]],
                ["from_date", "to_date"])):
            problems.append(f"B-INT-18 has no submitted {d['leave_type']} allocation for {d['employee']} covering {lo}..{hi}")
        if int(self.erp.get(HR_SETTINGS, HR_SETTINGS).get(LEAVE_APPROVER_FLAG) or 0) != 0:
            problems.append(f"B-INT-18 precondition: HR Settings.{LEAVE_APPROVER_FLAG} must be 0")
        c = EXPECTED_TRUTH["C-INT-09"]
        got = sum(float(r.get("base") or 0) for r in self.erp.rows("Salary Structure Assignment", [["employee", "=", c["employee"]]], ["base"]))
        problems += [] if got == c["base"] else [f"C-INT-09 base {got} != {c['base']}"]
        mine = self.bot_rows()
        for level in BOT_USER_PERMLEVELS:
            row = mine.get(level, {})
            if not row.get("read") or any(row.get(k) for k in ("write", "create", "delete", "submit", "cancel")):
                problems.append(f"{BOT_ROLE} on User permlevel {level} must be read only (row: {row or 'missing'})")
        for p in problems:
            self.say(f"[FAIL] {p}")
        self.say("truth matches the case oracles" if not problems else f"{len(problems)} mismatch(es)")
        return 1 if problems else 0

    def clean_drafts(self) -> int:
        """Delete the open Leave Application drafts of the B-INT-18 employee, so each rep starts clean.
        Idempotent (a second run finds nothing). The draft is the whole state: deleting it undoes it."""
        for r in self.erp.rows("Leave Application", [["employee", "=", B_INT_18_EMPLOYEE], ["docstatus", "=", 0]]):
            what = f"Leave Application {r['name']}"
            if not self.apply:
                self.note(what, "WOULD DELETE")
                continue
            self.erp.delete("Leave Application", r["name"])
            self.note(what, "DELETED")
        return 0

    def rollback(self) -> int:
        """Remove only rows this seeder made (marker `eval-fixture`). The bot's User read grant is removed too."""
        def drop(doctype, name, submitted):
            if not self.apply:
                return self.note(f"{doctype} {name}", "WOULD DELETE")
            if submitted:
                self.erp.cancel(doctype, name)
            self.erp.delete(doctype, name)
            self.note(f"{doctype} {name}", "DELETED")
        emp = EXPECTED_TRUTH["C-INT-09"]["employee"]
        for r in self.erp.rows("Leave Allocation", [["notes", "=", MARK]]):
            drop("Leave Allocation", r["name"], True)
        for r in self.erp.rows("Salary Structure Assignment", [["employee", "=", emp]]):
            drop("Salary Structure Assignment", r["name"], True)
        for r in self.erp.rows("Employee", [["name", "=", emp], ["employee_name", "=", "Eval Fixture"]]):
            drop("Employee", r["name"], False)
        first, last = SECOND_RAHUL
        for r in self.erp.rows("Employee", [["employee_name", "=", f"{first} {last}"], ["bio", "=", MARK]]):
            drop("Employee", r["name"], False)
        for r in self.erp.rows("Stock Entry", [["remarks", "=", MARK]]):
            drop("Stock Entry", r["name"], True)
        for r in self.erp.rows("Item", [["name", "=", EXPECTED_TRUTH["B-INT-09"]["item_code"]], ["description", "=", MARK]]):
            drop("Item", r["name"], False)
        for email in emails().values():
            for r in self.erp.rows("User", [["name", "=", email]]):
                drop("User", r["name"], False)
        for level in BOT_USER_PERMLEVELS:
            if level not in self.bot_rows():
                continue
            what = f"{BOT_ROLE} read on User permlevel {level}"
            if self.apply:
                self.erp.request("POST", PM + "remove", payload={"doctype": "User", "role": BOT_ROLE, "permlevel": level, "if_owner": 0})
                self.note(what, "DELETED")
            else:
                self.note(what, "WOULD DELETE")
        self.leave_approver_flag(1, " (restore the eval site value)")
        return 0


def main(argv=None, erp: Erp | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="write to ERPNext (default: read-only plan)")
    ap.add_argument("--verify", action="store_true", help="read only: check live data against the recorded truth")
    ap.add_argument("--rollback", action="store_true", help="remove the seeded rows (with --apply)")
    ap.add_argument("--clean-drafts", action="store_true", help="delete open Leave Application drafts of the B-INT-18 employee (with --apply)")
    ap.add_argument("--tag", default=os.environ.get("EVAL_TAG", "demo_erp"))
    ap.add_argument("--env-file", default=os.environ.get("QKEEE_ERP_ENV_FILE", DEFAULT_ENV_FILE))
    a = ap.parse_args(argv)
    try:
        s = Seeder(erp or admin_client(a.env_file, a.tag), apply=a.apply)
        return s.verify() if a.verify else s.clean_drafts() if a.clean_drafts else s.rollback() if a.rollback else s.run()
    except ErpError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
