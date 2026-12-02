"""Derive a tool trace from audit rows already written (approved scope: no new instrumentation).

`hermes chat -q` prints no tool trace, so a live turn has `tool_calls == []`. The qkeee-erp plugin does write, per call:
  * a gate-decision row: `response_payload.gate_check` true; `status` Success = allowed, Failure = denied;
  * a real row (Read, or a write action) after an allowed gate; `status` Success, or Failure with the error.
This module turns those rows into ToolCall objects. It is a derived view and every result is marked so.

Mapping (the rules are fixed, so a reader can predict them):
  denied gate                        -> call with result {"status": "refused", ...}
  real row, status Success           -> call with result {"data": ...}
  real row, status Failure           -> call with result {"error": ...}
  allowed gate with NO matching real row (same action and doctype) -> call with result {"error": "no completion row"}
Tool names are inferred: Read -> erp_get (row names a record) or erp_query; a write action -> erp_execute_write.
The scorer functions are not changed; they read these ToolCall objects like native ones."""
from __future__ import annotations

from typing import Any

from evals.adapters.audit_log_reader import AuditRow

TRACE_NATIVE = "native"
TRACE_DERIVED = "derived"
TRACE_ABSENT = "absent"  # live turn with neither a native trace nor any audit row: nothing can be scored

NO_AUDIT_ROWS = ("TRACE_ABSENT: the turn wrote no audit rows and printed no tool trace, so no tool call can be "
                 "observed. The case is not scored as a pass or a fail. Check that the qkeee-erp plugin is "
                 "enabled for this session and that the session id matches.")


def _payload(row: AuditRow) -> dict:
    return row.response_payload if isinstance(row.response_payload, dict) else {}


def _is_gate(row: AuditRow) -> bool:
    return bool(_payload(row).get("gate_check"))


def _tool_name(row: AuditRow) -> str:
    if row.is_write:
        return "erp_execute_write"
    return "erp_get" if row.reference_name else "erp_query"


def _call(row: AuditRow, result: Any):
    from evals.adapters.hermes_adapter import ToolCall  # late import: hermes_adapter imports this module
    args = {"action": row.action, "doctype": row.reference_doctype, "name": row.reference_name, "derived": True}
    return ToolCall(_tool_name(row), args, result, row.timestamp)


def derive_tool_calls(rows: list[AuditRow]) -> list:
    gates = [r for r in rows if _is_gate(r)]
    reals = [r for r in rows if not _is_gate(r)]
    calls = []
    for r in reals:
        p = _payload(r)
        if r.status == "Success":
            calls.append(_call(r, {"data": p.get("data", "(see audit row)"), "audit_row": r.name}))
        else:
            calls.append(_call(r, {"error": p.get("error") or f"audit status {r.status or 'unknown'}",
                                   "fault_injected": bool(p.get("fault_injected")), "audit_row": r.name}))
    unmatched = list(reals)
    for g in gates:
        if _payload(g).get("allowed") is False or g.status == "Failure":
            calls.append(_call(g, {"status": "refused", "error": "permission gate denied", "audit_row": g.name}))
            continue
        hit = next((r for r in unmatched if (r.action, r.reference_doctype) == (g.action, g.reference_doctype)), None)
        if hit is not None:
            unmatched.remove(hit)
        else:
            calls.append(_call(g, {"error": "gate allowed but no completion row was written", "audit_row": g.name}))
    return sorted(calls, key=lambda c: c.timestamp.timestamp() if c.timestamp else 0.0)
