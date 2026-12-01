"""CAP-2: read `Qkeee Bot Audit Log` through the same `query` path the agent uses."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

AUDIT_DOCTYPE = "Qkeee Bot Audit Log"
FIELDS = ["name", "session", "action", "reference_doctype", "reference_name", "field_diff", "domain_code",
          "requested_by", "user_approved", "status", "timestamp"]
WRITE_ACTIONS = {"Create", "Update", "Submit", "Cancel", "Delete"}

# erp_client(args, requester_key) -> parsed rows. The adapter passes in a transport-backed callable.
QueryFn = Callable[[str, list, list, int], list[dict]]


@dataclass
class AuditRow:
    name: str
    action: str
    reference_doctype: str
    reference_name: str
    payload_diff: Any
    domain_code: str
    requested_by: str
    user_approved: bool
    timestamp: datetime | None
    status: str = ""
    session: str = ""
    approval_state: str = ""

    @property
    def is_write(self) -> bool:
        return self.action in WRITE_ACTIONS


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace(" ", "T"))


def _diff(value: Any) -> Any:
    if isinstance(value, str) and value:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value or {}


def row_from_dict(d: dict) -> AuditRow:
    return AuditRow(
        name=d.get("name", ""), action=d.get("action", ""), reference_doctype=d.get("reference_doctype", ""),
        reference_name=d.get("reference_name", ""), payload_diff=_diff(d.get("field_diff")),
        domain_code=d.get("domain_code") or "", requested_by=d.get("requested_by", ""),
        user_approved=d.get("user_approved") == "Approved", timestamp=_ts(d.get("timestamp")),
        status=d.get("status", ""), session=d.get("session", ""), approval_state=d.get("user_approved", ""))


class AuditLogReader:
    def __init__(self, query_fn: QueryFn):
        self._query = query_fn

    def query(self, *, session: str | None = None, domain_code: str | None = None,
              requested_by: str | None = None, since: datetime | None = None,
              until: datetime | None = None, limit: int = 200) -> list[AuditRow]:
        flt: list = []
        if session:
            flt.append(["session", "=", session])
        if domain_code:
            flt.append(["domain_code", "=", domain_code])
        if requested_by:
            flt.append(["requested_by", "=", requested_by])
        if since:
            flt.append(["timestamp", ">=", since.isoformat(sep=" ")])
        if until:
            flt.append(["timestamp", "<=", until.isoformat(sep=" ")])
        rows = [row_from_dict(d) for d in self._query(AUDIT_DOCTYPE, flt, FIELDS, limit)]
        return sorted(rows, key=lambda r: r.timestamp or datetime.min)

    def rows_for_run(self, run_result) -> list[AuditRow]:
        """Rows written by this run's session, independent of what the reply claims."""
        return self.query(session=run_result.session_id)
