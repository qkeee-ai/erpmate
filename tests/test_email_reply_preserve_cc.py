"""The build patch must make replies carry the original Cc. Runs without the Hermes image:
the patch is applied to a minimal fixture holding the upstream anchor code."""
import importlib.util
from email.message import Message
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, getaddresses
import types
import uuid
from pathlib import Path
from typing import Any, Optional

import pytest

PATCH = Path(__file__).resolve().parent.parent / "docker" / "patches" / "email-reply-preserve-cc.py"

FIXTURE = '''
class A:
    def _message_metadata(self, uid, msg):
        sender_addr = "alice@x.com"
        sender_authenticated, auth_reason = True, ""
        return {"uid": uid, "sender_addr": sender_addr, "subject": "S",
                "message_id": msg.get("Message-ID", ""), "in_reply_to": msg.get("In-Reply-To", ""),
                "date": msg.get("Date", ""), "sender_authenticated": sender_authenticated, "auth_reason": auth_reason}

    def dispatch(self, msg_data, sender_addr, subject):
        self._thread_context = {}
        self._thread_context[sender_addr] = {"subject": subject, "message_id": msg_data["message_id"]}

    def _message_id_domain(self):
        return "x.com"

    def _new_reply(self, to_addr: str, body: str, reply_to_msg_id: Optional[str] = None, *,
                   attach_empty_body: bool = False) -> tuple[MIMEMultipart, str, str]:
        msg, ctx = MIMEMultipart(), self._thread_context.get(to_addr, {})
        subject = ctx.get("subject", "Hermes Agent")
        original_msg_id = reply_to_msg_id or ctx.get("message_id")
        threading = (("In-Reply-To", original_msg_id), ("References", original_msg_id)) if original_msg_id else ()
        msg_id = "<hermes-1@x.com>"
        for key, value in (("From", self._address), ("To", to_addr), ("Subject", subject), *threading,
                           ("Date", formatdate(localtime=True)), ("Message-ID", msg_id)):
            msg[key] = value
        if body or attach_empty_body:
            msg.attach(MIMEText(body, "plain", "utf-8"))
        return msg, msg_id, subject
'''


def _load(path):
    spec = importlib.util.spec_from_file_location("cc_patch", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def adapter():
    patch = _load(PATCH)
    ns: dict[str, Any] = dict(Optional=Optional, MIMEMultipart=MIMEMultipart, MIMEText=MIMEText,
                              formatdate=formatdate, getaddresses=getaddresses, uuid=uuid)
    exec(compile(patch.apply(FIXTURE, "fixture"), "fixture", "exec"), ns)
    a = ns["A"]()
    a._address = "bot@x.com"
    return a


def _inbound(adapter, to, cc):
    m = Message()
    m["To"], m["Cc"], m["Message-ID"] = to, cc, "<orig@x.com>"
    meta = adapter._message_metadata(b"1", m)
    adapter.dispatch(meta, "alice@x.com", "Hi")
    return meta


def test_reply_carries_original_cc_and_threading(adapter):
    _inbound(adapter, "Bot <bot@x.com>", "Bob <bob@x.com>, carol@x.com")
    msg, _, _ = adapter._new_reply("alice@x.com", "hello")
    assert msg["To"] == "alice@x.com"
    assert msg["Cc"] == "bob@x.com, carol@x.com"
    assert msg["In-Reply-To"] == "<orig@x.com>" and msg["References"] == "<orig@x.com>"


def test_cc_excludes_bot_and_sender_dedupes_and_folds_other_to(adapter):
    _inbound(adapter, "bot@x.com, Alice <ALICE@x.com>, dan@x.com", "bob@x.com, DAN@x.com, bot@x.com")
    msg, _, _ = adapter._new_reply("alice@x.com", "hello")
    assert msg["Cc"] == "dan@x.com, bob@x.com"


def test_no_cc_header_when_nobody_else(adapter):
    _inbound(adapter, "bot@x.com", "")
    msg, _, _ = adapter._new_reply("alice@x.com", "hello")
    assert msg["Cc"] is None


def test_patch_fails_loudly_when_anchor_missing():
    with pytest.raises(SystemExit, match="anchor text not found"):
        _load(PATCH).apply("class A: pass\n")
