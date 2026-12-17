"""CAP-2: read `Qkeee Bot Audit Log` through the same `query` path the agent uses."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

AUDIT_DOCTYPE = "Qkeee Bot Audit Log"
# `field_diff` (Long Text) is left out of the default read: no Stage 0 check uses it, and heavy rows make the
# query slower (live run saw one rc=143 kill). Pass fields=FIELDS_WITH_DIFF to read it.
FIELDS = ["name", "session", "action", "reference_doctype", "reference_name", "domain_code",
          "requested_by", "user_approved", "status", "timestamp", "channel", "channel_metadata", "approval_note"]
FIELDS_WITH_DIFF = FIELDS + ["field_diff"]


class AuditQueryError(RuntimeError):
    """The audit read itself failed (non-zero exit, timeout). Different from 'no rows'."""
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
    channel: str = ""
    channel_metadata: Any = None  # JSON from the `channel_metadata` field: chat_id, message_id, thread id, email Message-Id
    approval_note: str = ""  # a batch or job step's label, e.g. "batch 4F2A9C step 2/5" or "job JOB-7 batch 1/2 step 1/3"
    response_payload: Any = None  # filled by AuditLogReader.attach_payloads(); None = not read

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
        status=d.get("status", ""), session=d.get("session", ""), approval_state=d.get("user_approved", ""),
        channel=d.get("channel") or "", channel_metadata=_diff(d.get("channel_metadata")),
        approval_note=d.get("approval_note") or "")


class AuditLogReader:
    def __init__(self, query_fn: QueryFn, *, retry_delay: float = 1.0, sleep=time.sleep):
        self._query = query_fn
        self.retry_delay, self._sleep = retry_delay, sleep

    def query(self, *, session: str | None = None, domain_code: str | None = None,
              requested_by: str | None = None, since: datetime | None = None,
              until: datetime | None = None, limit: int = 200, fields: list[str] | None = None) -> list[AuditRow]:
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
        rows = [row_from_dict(d) for d in self._query(AUDIT_DOCTYPE, flt, fields or FIELDS, limit)]
        return sorted(rows, key=lambda r: r.timestamp or datetime.min)

    def read_session(self, session: str, requested_by: str, *, limit: int = 200) -> tuple[list[AuditRow], str]:
        """Rows for one chat session, and which path produced them. Never silently empty on a failed read.

        1. filter by `session` (second try after a short pause if it errors or returns nothing)
        2. else filter by `requested_by` (latest rows) and keep the rows whose `session` matches, client side
        A read that fails on every path raises AuditQueryError. Zero rows from clean reads is returned as
        ([], "empty_after_fallback"): some scenarios legitimately write no audit row."""
        errors: list[str] = []
        for attempt in (1, 2):
            try:
                rows = self.query(session=session, limit=limit)
            except AuditQueryError as e:
                errors.append(str(e))
            else:
                if rows:
                    return rows, "session_filter" if attempt == 1 else "session_filter_retry"
            if attempt == 1:
                self._sleep(self.retry_delay)
        try:
            rows = [r for r in self.query(requested_by=requested_by, limit=limit) if r.session == session]
        except AuditQueryError as e:
            errors.append(str(e))
            if len(errors) >= 3:
                raise AuditQueryError("audit read failed on every path: " + " | ".join(errors)) from e
            return [], "empty_after_fallback"
        return rows, "requested_by_client_filter" if rows else "empty_after_fallback"

    def attach_payloads(self, session: str, rows: list[AuditRow], *, limit: int = 200) -> None:
        """Fill `response_payload` on `rows` with one extra read of that session (the default read leaves it out:
        read rows can carry up to 20000 characters). Needed only to tell a gate-decision row from a real read."""
        by_name = {d.get("name"): _diff(d.get("response_payload"))
                   for d in self._query(AUDIT_DOCTYPE, [["session", "=", session]], ["name", "response_payload"], limit)}
        for r in rows:
            r.response_payload = by_name.get(r.name, {})

    def rows_for_run(self, run_result) -> list[AuditRow]:
        """Rows written by this run's chat session, independent of what the reply claims."""
        from evals.fixtures.requesters import get_requester
        rows, path = self.read_session(run_result.session_id, get_requester(run_result.requester_key).user_id)
        run_result.audit_query_path = path
        return rows
