"""Build-time patch: keep the original recipients' Cc on agent-worker email replies.

Targets ``/opt/hermes/plugins/platforms/email/adapter.py`` in the base
``nousresearch/hermes-agent`` image. Upstream has no Cc handling at all:
``_message_metadata`` never parses To/Cc, ``_dispatch_message`` stores only the
subject and Message-ID in ``_thread_context``, and ``_new_reply`` sets only
From/To/Subject/In-Reply-To/References/Date/Message-ID. A reply to a thread
that Cc'd a second person therefore goes to the sender alone and the Cc'd
person silently drops out of the conversation.

This re-implements the Cc part of fix d7c25e0efd (issue 01, email-reply
fidelity), which never reached upstream and cannot be merged there (no fork
and no write access). The reply's ``Cc`` is the original To+Cc minus the
bot's own address and minus the primary recipient, in order, de-duplicated.
``To`` stays the single ``to_addr`` and threading headers are untouched.
Known limitation: other original To recipients land in Cc, not To. The body
quote trail from d7c25e0efd is deliberately NOT included.

Fails the build loudly (not a silent skip) if any anchor text below does not
match verbatim. This patches a floating ``:latest`` base image. If it fails
after a base image update, re-capture the live file (``docker exec
<container> cat /opt/hermes/plugins/platforms/email/adapter.py``) and update
the anchors below to match. If upstream adds Cc handling, delete this patch
and its Dockerfile RUN line.
"""
import sys

TARGET = "/opt/hermes/plugins/platforms/email/adapter.py"
NAME = "email-reply-preserve-cc"

REPLACEMENTS = [
    (
        '''"date": msg.get("Date", ""), "sender_authenticated": sender_authenticated, "auth_reason": auth_reason}''',
        '''"date": msg.get("Date", ""), "sender_authenticated": sender_authenticated, "auth_reason": auth_reason,
                "to": self._header_addrs(msg, "To"), "cc": self._header_addrs(msg, "Cc")}''',
    ),
    (
        '''self._thread_context[sender_addr] = {"subject": subject, "message_id": msg_data["message_id"]}''',
        '''self._thread_context[sender_addr] = {"subject": subject, "message_id": msg_data["message_id"],
                                             "to": msg_data.get("to", []), "cc": msg_data.get("cc", [])}''',
    ),
    (
        '''    def _new_reply(self, to_addr: str, body: str, reply_to_msg_id: Optional[str] = None, *,''',
        '''    @staticmethod
    def _header_addrs(msg, name: str) -> list[str]:
        """Bare addresses in every ``name`` header. Imports locally so the patch does not depend on the adapter's imports."""
        from email.utils import getaddresses
        return [a for _, a in getaddresses([str(v) for v in msg.get_all(name, [])]) if a]

    @staticmethod
    def _reply_cc_list(ctx: dict, bot_addr: str, to_addr: str) -> list[str]:
        """Original To+Cc minus the bot and the primary recipient; ordered, de-duplicated."""
        skip = {bot_addr.lower(), to_addr.lower()}
        out: list[str] = []
        for a in [*ctx.get("to", []), *ctx.get("cc", [])]:
            if a.lower() not in skip:
                skip.add(a.lower())
                out.append(a)
        return out

    def _new_reply(self, to_addr: str, body: str, reply_to_msg_id: Optional[str] = None, *,''',
    ),
    (
        '''            msg[key] = value
        if body or attach_empty_body:''',
        '''            msg[key] = value
        if cc := self._reply_cc_list(ctx, self._address, to_addr):
            msg["Cc"] = ", ".join(cc)
        if body or attach_empty_body:''',
    ),
]


def apply(text: str, target: str = TARGET) -> str:
    for old, new in REPLACEMENTS:
        if old not in text:
            raise SystemExit(
                f"{NAME} patch: anchor text not found verbatim in {target}:\n{old!r}\n"
                f"The base image's adapter.py has changed since this patch was written; "
                f"re-capture the live file and update docker/patches/{NAME}.py.")
        if text.count(old) != 1:
            raise SystemExit(f"{NAME} patch: an anchor matches more than once in {target}; refusing.")
        text = text.replace(old, new)
    compile(text, target, "exec")  # fail loudly on a syntax mistake in NEW, not at runtime
    return text


def main(target: str = TARGET) -> int:
    with open(target, encoding="utf-8") as f:
        text = f.read()
    patched = apply(text, target)
    with open(target, "w", encoding="utf-8") as f:
        f.write(patched)
    print(f"{NAME} patch: applied to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
