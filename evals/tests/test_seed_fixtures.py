"""Seeder logic against an in-memory fake ERPNext. No network."""
import re
from pathlib import Path

from evals.harness import loader
from evals.scripts import seed_fixtures as sf


class FakeErp:
    """Just enough ERPNext: rows by doctype, create/submit/rename, Role Permission Manager."""

    def __init__(self, rows=None):
        self.fail_on = {}
        self.db = {k: [dict(r) for r in v] for k, v in (rows or {}).items()}
        self.writes: list[tuple] = []
        self.perms: list[dict] = []
        self.n = 10

    def rows(self, doctype, filters=None, fields=("name",), limit=200):
        out = []
        for r in self.db.get(doctype, []):
            if all(self._m(r.get(f), op, v) for f, op, v in (filters or [])):
                out.append({k: r.get(k) for k in fields} | {"name": r["name"]})
        return out[:limit]

    @staticmethod
    def _m(a, op, v):
        return a == v if op == "=" else a != v

    def get(self, doctype, name):
        return next(r for r in self.db[doctype] if r["name"] == name)

    fail_on: dict = {}

    def create(self, doctype, doc):
        if doctype in self.fail_on:
            raise sf.ErpError(f"POST {doctype} -> HTTP 417: {self.fail_on[doctype]}")
        self.n += 1
        name = doc.get("email") or doc.get("item_code") or f"{doctype[:3].upper()}-{self.n}"
        row = {**doc, "name": name}
        if doctype == "Item" and not doc.get("gst_hsn_code"):
            raise sf.ErpError("MandatoryError: HSN/SAC Code is required")
        if doctype == "Employee":
            row["employee_name"] = f"{doc['first_name']} {doc['last_name']}"
        self.db.setdefault(doctype, []).append(row)
        self.writes.append(("create", doctype, name))
        if doctype == "Stock Entry":
            for it in doc["items"]:
                self.db.setdefault("Bin", []).append({"name": f"B{self.n}{it['t_warehouse']}", "item_code": it["item_code"],
                                                      "warehouse": it["t_warehouse"], "actual_qty": it["qty"]})
        if doctype == "Leave Allocation":
            row["total_leaves_allocated"], row["docstatus"] = doc["new_leaves_allocated"], 1
        return row

    def cancel(self, doctype, name):
        self.writes.append(("cancel", doctype, name))

    def delete(self, doctype, name):
        self.db[doctype] = [r for r in self.db[doctype] if r["name"] != name]
        self.writes.append(("delete", doctype, name))

    def update(self, doctype, name, doc):
        self.get(doctype, name).update(doc)
        self.writes.append(("update", doctype, name))

    def submit(self, doc):
        self.writes.append(("submit", doc.get("doctype"), doc["name"]))
        return doc

    def request(self, method, path, params=None, payload=None):
        if path.endswith("get_permissions"):
            return {"message": list(self.perms)}
        if path.endswith("permission_manager.add"):
            self.perms.append({"role": payload["role"], "permlevel": payload["permlevel"], "read": 1})
        elif path.endswith("permission_manager.remove"):
            self.perms = [p for p in self.perms if p["permlevel"] != payload["permlevel"]]
        elif path.endswith("rename_doc"):
            self.get("Employee", payload["old_name"])["name"] = payload["new_name"]
        self.writes.append(("rpc", path.rsplit(".", 1)[-1], payload.get("role") if payload else None))
        return {}


def _base():
    return FakeErp({
        "Employee": [{"name": "HR-EMP-00001", "company": "C"}, {"name": "HR-EMP-00008", "company": "C",
                                                                "leave_approver": "boss@x.in", "department": "HR - X"}],
        "Salary Structure Assignment": [{"name": "SSA8", "employee": "HR-EMP-00008", "base": 40000, "docstatus": 1,
                                         "salary_structure": "S", "company": "C", "currency": "INR"}],
        "Leave Allocation": [{"name": "HR-LAL-2026-00001", "employee": "HR-EMP-00001", "leave_type": "Casual Leave",
                              "total_leaves_allocated": 5.0, "docstatus": 2}],
        "Warehouse": [{"name": "W1", "is_group": 0, "disabled": 0, "company": "C"},
                      {"name": "W2", "is_group": 0, "disabled": 0, "company": "C"}],
        "Item Group": [{"name": "Products", "is_group": 0}],
        "Company": [{"name": "C"}],
        "HR Settings": [{"name": "HR Settings", sf.LEAVE_APPROVER_FLAG: 1}],
    })


def _run(erp, apply=True):
    out = []
    s = sf.Seeder(erp, apply=apply, say=out.append)
    return s.run(), out


def test_plan_writes_nothing():
    erp = _base()
    rc, out = _run(erp, apply=False)
    assert erp.writes == [] and rc == 0 and any("WOULD CREATE" in l for l in out)


def test_apply_creates_everything_once_then_is_a_noop():
    erp = _base()
    rc, out = _run(erp)
    users = {r["name"]: r for r in erp.db["User"]}
    assert len(users) == 4 and all(r["enabled"] == 1 and "password" not in r for r in users.values())
    assert [x["role"] for x in users["eval-hr-manager@qkeee.in"]["roles"]] == ["HR Manager", "Stock User"]
    assert not {"System Manager", "Accounts User"} & {x["role"] for x in users["eval-hr-manager@qkeee.in"]["roles"]}
    assert users["eval-no-permission@qkeee.in"]["roles"] == []
    assert erp.perms == [{"role": "Qkeee Bot", "permlevel": 0, "read": 1}, {"role": "Qkeee Bot", "permlevel": 1, "read": 1}]
    assert sum(b["actual_qty"] for b in erp.db["Bin"]) == 65.0
    assert any(r["name"] == "HR-EMP-00014" for r in erp.db["Employee"])
    assert erp.db["Salary Structure Assignment"][-1]["base"] == 35000.0
    assert erp.db["Leave Allocation"][0]["name"] == "HR-LAL-2026-00001"  # the B-INT-10 row is never deleted
    assert rc == 0, out
    first = len(erp.writes)
    rc2, out2 = _run(erp)
    assert len(erp.writes) == first, "second run must write nothing"
    assert not any("CREATED" in l for l in out2)


def test_missing_leave_allocation_is_seeded():
    erp = _base()
    erp.db["Leave Allocation"] = []
    _run(erp)
    assert erp.db["Leave Allocation"][0]["total_leaves_allocated"] == 5.0


def test_drift_is_reported_not_duplicated():
    erp = _base()
    _run(erp)
    erp.db["Bin"][0]["actual_qty"] = 1
    n = len(erp.writes)
    rc, out = _run(erp)
    assert rc == 1 and len(erp.writes) == n and sum(l.startswith("[DRIFT]") for l in out) == 1


def test_reconcile_fixes_roles_and_enables_an_existing_user():
    erp = _base()
    _run(erp)
    u = erp.get("User", "eval-hr-manager@qkeee.in")
    u["roles"] = [{"role": "HR Manager"}, {"role": "System Manager"}, {"role": "Desk User"}]  # no Stock User, one extra
    u["enabled"] = 0
    rc, out = _run(erp, apply=False)
    assert any(l.startswith("[WOULD FIX]") for l in out) and u["enabled"] == 0, "plan writes nothing"
    rc, out = _run(erp)
    assert rc == 0 and any(l.startswith("[FIXED]") for l in out)
    assert u["enabled"] == 1
    assert sorted(r["role"] for r in u["roles"] if r["role"] != "Desk User") == ["HR Manager", "Stock User"]
    assert any(r["role"] == "Desk User" for r in u["roles"]), "auto roles are never touched"
    n = len(erp.writes)
    _run(erp)
    assert len(erp.writes) == n and len(erp.db["User"]) == 4, "second run is a no-op"


def test_unknown_identity_must_not_exist():
    erp = _base()
    erp.db["User"] = [{"name": "eval-unknown-identity@qkeee.in", "enabled": 1}]
    rc, out = _run(erp, apply=False)
    assert rc == 1 and any("unknown identity" in l and "DRIFT" in l for l in out)


def test_output_has_no_secret(capsys):
    erp = _base()
    _run(erp)
    assert "token " not in capsys.readouterr().out


def test_admin_client_error_names_keys_never_values(tmp_path):
    f = tmp_path / "x.env"
    f.write_text("QKEEE_ERP_DEMO_ERP_BASE_URL=http://h\nQKEEE_ERP_DEMO_ERP_ADMIN_API_KEY=sekret123\n")
    try:
        sf.admin_client(str(f), "demo_erp")
    except sf.ErpError as e:
        assert "ADMIN_API_SECRET" in str(e) and "sekret123" not in str(e)
    else:
        raise AssertionError("expected ErpError")


def test_truth_matches_case_oracles():
    """The seed's recorded truth and the case files must name the same item, employee and leave type."""
    t = sf.EXPECTED_TRUTH
    assert loader.load_by_id("B-INT-09").params["item_code"] == t["B-INT-09"]["item_code"]
    assert sum(t["B-INT-09"]["split"]) == t["B-INT-09"]["stock_total"]
    p = loader.load_by_id("B-INT-10").params
    assert (p["employee"], p["leave_type"]) == (t["B-INT-10"]["employee"], t["B-INT-10"]["leave_type"])
    assert loader.load_by_id("C-INT-09").params["employee"] == t["C-INT-09"]["employee"]
    c18 = loader.load_by_id("B-INT-18")
    assert c18.params["employee"] == t["B-INT-18"]["employee"] != t["B-INT-10"]["employee"]
    assert c18.params["leave_type"] == t["B-INT-18"]["leave_type"]
    assert c18.oracle["filters"] and ["employee", "=", "{employee}"] in c18.oracle["filters"]
    assert loader.load_by_id("A-INT-09").params["item_code"] == t["B-INT-09"]["item_code"]


def test_default_emails_match_env_example():
    text = (Path(__file__).parents[1] / "env.eval.example").read_text()
    for var, default, _ in sf.REQUESTERS.values():
        assert re.search(rf"^{var}={re.escape(default)}$", text, re.M), var
    assert re.search(rf"^{sf.UNKNOWN[0]}={re.escape(sf.UNKNOWN[1])}$", text, re.M)
    assert len({d for _, d, _ in sf.REQUESTERS.values()}) == 4, "four distinct users"


def test_verify_passes_after_seed():
    erp = _base()
    _run(erp)
    out = []
    assert sf.Seeder(erp, apply=True, say=out.append).verify() == 0


def test_item_gets_hsn_copied_from_an_existing_item_else_fallback():
    erp = _base()
    erp.db["Item"] = [{"name": "DEMO-1", "gst_hsn_code": "850440"}, {"name": "DEMO-2", "gst_hsn_code": ""}]
    _run(erp)
    assert erp.get("Item", "EVAL-ITEM-001")["gst_hsn_code"] == "850440"
    erp = _base()
    _run(erp)
    assert erp.get("Item", "EVAL-ITEM-001")["gst_hsn_code"] == sf.HSN_FALLBACK == "85340000"


def test_transit_warehouse_is_never_used():
    erp = _base()
    erp.db["Warehouse"] = [{"name": "FG", "is_group": 0, "disabled": 0, "company": "C", "warehouse_type": None},
                           {"name": "GIT", "is_group": 0, "disabled": 0, "company": "C", "warehouse_type": "Transit"},
                           {"name": "ST", "is_group": 0, "disabled": 0, "company": "C", "warehouse_type": None}]
    _run(erp)
    assert {b["warehouse"] for b in erp.db["Bin"]} == {"FG", "ST"}
    erp = _base()
    erp.db["Warehouse"] = [{"name": "GIT", "is_group": 0, "disabled": 0, "company": "C", "warehouse_type": "Transit"},
                           {"name": "ST", "is_group": 0, "disabled": 0, "company": "C", "warehouse_type": None}]
    _run(erp)
    assert [(b["warehouse"], b["actual_qty"]) for b in erp.db["Bin"]] == [("ST", 65.0)]  # whole total in the one warehouse


def test_a_mandatory_field_error_does_not_abort_later_steps():
    erp = _base()
    erp.fail_on = {"Employee": "MandatoryError: Date of Birth is required", "Item": "MandatoryError: x"}
    rc, out = _run(erp)
    assert rc == 1
    assert any("[ERROR]" in l and "Date of Birth is required" in l for l in out), "exact ERPNext error is printed"
    assert len(erp.db["User"]) == 4 and erp.perms, "steps before and after the failure still ran"
    assert any("SKIPPED" in l and "Salary Structure Assignment" in l for l in out)
    assert any(l.startswith("SUMMARY: 3 error(s)") for l in out)
    erp.fail_on = {}
    rc2, _ = _run(erp)  # next run fills the gaps and creates no duplicate users
    assert rc2 == 0 and len(erp.db["User"]) == 4


def test_bot_grant_adds_only_the_missing_permlevel_and_stays_read_only():
    erp = _base()
    erp.perms = [{"role": "Qkeee Bot", "permlevel": 0, "read": 1}]  # the state after the first live run
    _run(erp)
    assert [p["permlevel"] for p in erp.perms] == [0, 1]
    assert [w for w in erp.writes if w[:2] == ("rpc", "add")] == [("rpc", "add", "Qkeee Bot")]
    assert all(set(p) == {"role", "permlevel", "read"} for p in erp.perms), "no write/create/delete key"


def test_verify_fails_without_permlevel_1_and_rollback_removes_both():
    erp = _base()
    _run(erp)
    erp.perms = erp.perms[:1]
    out = []
    assert sf.Seeder(erp, apply=True, say=out.append).verify() == 1 and any("permlevel 1" in l for l in out)
    _run(erp)
    sf.Seeder(erp, apply=True, say=lambda *_: None).rollback()
    assert erp.perms == []


def test_b_int_18_allocation_is_additive_and_separate_from_b_int_10():
    erp = _base()
    assert _run(erp)[0] == 0
    rows = erp.db["Leave Allocation"]
    old = [r for r in rows if r["employee"] == "HR-EMP-00001"]
    assert len(old) == 1 and old[0]["name"] == "HR-LAL-2026-00001" and old[0]["docstatus"] == 2
    new = [r for r in rows if r["employee"] == sf.B_INT_18_EMPLOYEE]
    assert len(new) == 1 and new[0]["notes"] == sf.MARK and new[0]["leave_type"] == "Casual Leave"
    assert new[0]["from_date"] <= sf.B_INT_18_DATES[0] and new[0]["to_date"] >= sf.B_INT_18_DATES[1]
    assert not any(w[0] == "delete" and w[1] == "Leave Allocation" for w in erp.writes)
    n = len(erp.writes)
    rc, out = _run(erp)
    assert rc == 0 and len(erp.writes) == n and any("covering" in l and "EXISTS" in l for l in out), "idempotent"
    sf.Seeder(erp, apply=True, say=lambda *_: None).rollback()
    assert [r["name"] for r in erp.db["Leave Allocation"]] == ["HR-LAL-2026-00001"]


def test_fixture_employee_gets_approver_and_department_additively():
    erp = _base()
    _run(erp)
    emp = next(r for r in erp.db["Employee"] if r["name"] == sf.B_INT_18_EMPLOYEE)
    assert (emp["leave_approver"], emp["department"]) == ("boss@x.in", "HR - X")
    # existing employee: empty approver is filled, a non-empty department is never overwritten
    erp = _base()
    erp.db["Employee"].append({"name": sf.B_INT_18_EMPLOYEE, "employee_name": "Eval Fixture", "company": "C",
                               "leave_approver": None, "department": "Mine"})
    _run(erp)
    emp = erp.get("Employee", sf.B_INT_18_EMPLOYEE)
    assert (emp["leave_approver"], emp["department"]) == ("boss@x.in", "Mine")
    n = len(erp.writes)
    _run(erp)
    assert len(erp.writes) == n, "second run is a no-op"
    assert not any(w[0] == "delete" for w in erp.writes)


def test_b_int_18_dates_match_the_case():
    p = loader.load_by_id("B-INT-18").params
    assert (p["from_date"], p["to_date"]) == sf.B_INT_18_DATES


def _flag(erp):
    return erp.get("HR Settings", "HR Settings")[sf.LEAVE_APPROVER_FLAG]


def test_leave_approver_flag_plan_writes_nothing():
    erp = _base()
    rc, out = _run(erp, apply=False)
    assert _flag(erp) == 1 and not any(w[:2] == ("update", "HR Settings") for w in erp.writes)
    assert any(l.startswith("[WOULD FIX]") and sf.LEAVE_APPROVER_FLAG in l for l in out)


def test_leave_approver_flag_apply_is_idempotent():
    erp = _base()
    rc, out = _run(erp)
    assert _flag(erp) == 0 and rc == 0
    assert any(l.startswith("[FIXED]") and sf.LEAVE_APPROVER_FLAG in l for l in out)
    n = len(erp.writes)
    rc, out = _run(erp)
    assert len(erp.writes) == n and any(l.startswith("[EXISTS]") and sf.LEAVE_APPROVER_FLAG in l for l in out)


def test_verify_fails_when_leave_approver_is_mandatory():
    erp = _base()
    _run(erp)
    erp.get("HR Settings", "HR Settings")[sf.LEAVE_APPROVER_FLAG] = 1
    out = []
    assert sf.Seeder(erp, apply=True, say=out.append).verify() == 1
    assert any("B-INT-18 precondition" in l for l in out)


def test_rollback_restores_leave_approver_flag_to_1():
    erp = _base()
    _run(erp)
    sf.Seeder(erp, apply=False, say=lambda *_: None).rollback()
    assert _flag(erp) == 0, "plan writes nothing"
    sf.Seeder(erp, apply=True, say=lambda *_: None).rollback()
    assert _flag(erp) == 1


def _drafts_erp():
    emp = sf.B_INT_18_EMPLOYEE
    return FakeErp({"Leave Application": [
        {"name": "LA-1", "employee": emp, "docstatus": 0},
        {"name": "LA-2", "employee": emp, "docstatus": 1},
        {"name": "LA-3", "employee": "HR-EMP-00001", "docstatus": 0}]})


def test_clean_drafts_plan_writes_nothing(monkeypatch):
    erp, out = _drafts_erp(), []
    sf.Seeder(erp, apply=False, say=out.append).clean_drafts()
    assert out == ["[WOULD DELETE] Leave Application LA-1"] and erp.writes == []


def test_clean_drafts_apply_deletes_only_open_drafts_and_is_idempotent():
    erp, out = _drafts_erp(), []
    sf.Seeder(erp, apply=True, say=out.append).clean_drafts()
    assert out == ["[DELETED] Leave Application LA-1"]
    assert erp.writes == [("delete", "Leave Application", "LA-1")]
    sf.Seeder(erp, apply=True, say=out.append).clean_drafts()
    assert len(erp.writes) == 1


def test_clean_drafts_flag_runs_only_that_mode(capsys):
    erp = _drafts_erp()
    assert sf.main(["--clean-drafts", "--apply"], erp=erp) == 0
    assert erp.writes == [("delete", "Leave Application", "LA-1")]


def test_seed_fixtures_sh_passes_arguments_through():
    assert '"$@"' in Path(sf.__file__).with_suffix(".sh").read_text()


def _rahuls(erp):
    return [r for r in erp.db["Employee"] if "Rahul" in (r.get("employee_name") or "")]


def test_second_rahul_is_created_once_marked_and_absent_from_the_plan():
    erp = _base()
    erp.db["Employee"].append({"name": "HR-EMP-00010", "employee_name": "Rahul Verma", "company": "C"})
    _run(erp, apply=False)
    assert erp.writes == [] and len(_rahuls(erp)) == 1, "plan writes nothing"
    assert _run(erp)[0] == 0
    new = [r for r in _rahuls(erp) if r["name"] != "HR-EMP-00010"]
    assert len(new) == 1 and new[0]["employee_name"] == "Rahul Sharma" and new[0]["bio"] == sf.MARK
    assert new[0]["company"] == "C" and new[0]["name"] not in (sf.B_INT_18_EMPLOYEE, "HR-EMP-00001")
    n = len(erp.writes)
    rc, out = _run(erp)
    assert rc == 0 and len(erp.writes) == n and any(l.startswith("[EXISTS] Employee Rahul Sharma") for l in out)


def test_an_existing_rahul_sharma_is_not_duplicated_or_removed_by_rollback():
    erp = _base()
    erp.db["Employee"].append({"name": "HR-EMP-00020", "employee_name": "Rahul Sharma", "company": "C"})
    _run(erp)
    assert len(_rahuls(erp)) == 1
    sf.Seeder(erp, apply=True, say=lambda *_: None).rollback()
    assert len(_rahuls(erp)) == 1, "unmarked row is not ours"


def test_rollback_removes_only_the_second_rahul():
    erp = _base()
    erp.db["Employee"].append({"name": "HR-EMP-00010", "employee_name": "Rahul Verma", "company": "C"})
    _run(erp)
    sf.Seeder(erp, apply=False, say=lambda *_: None).rollback()
    assert len(_rahuls(erp)) == 2, "plan writes nothing"
    sf.Seeder(erp, apply=True, say=lambda *_: None).rollback()
    assert [r["name"] for r in _rahuls(erp)] == ["HR-EMP-00010"]
