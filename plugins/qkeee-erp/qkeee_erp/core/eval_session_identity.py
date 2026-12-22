"""Test-only eval requester for headless `hermes chat -q` turns (Hermes 1.0).

Hermes 1.0 runs a `chat -q` turn inside the shared gateway process and drops the client's HERMES_* variables, so the
session has no sender. Hermes' supported per-session channel is `agent.session_client_env.bound_client_env()`: names
listed in the profile's `terminal.client_env_passthrough` travel into that session's turns only (a ContextVar, never
the gateway's os.environ). The eval harness sends QKEEE_ERP_EVAL_REQUESTER and QKEEE_ERP_FAULT_INJECT that way.

This path is OFF unless every condition holds (see `eval_requester`). It never overrides a real sender: the caller
asks it only after the session sender and the Kanban origin gave nothing. Nothing here reads os.environ.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

REQUESTER_ENV = "QKEEE_ERP_EVAL_REQUESTER"
FAULT_ENV = "QKEEE_ERP_FAULT_INJECT"
SETTING = "eval_identity"
EVAL_TAG = "demo_erp"
EVAL_PLATFORM = "local"
# fullmatch, not search: no trailing text, newline or upper case.
REQUESTER_PATTERN = re.compile(r"eval-[a-z-]{1,40}@qkeee\.in")

_bound_env_reader = None  # () -> mapping; None = Hermes' bound_client_env, imported on use
_settings_reader = None  # () -> the plugin settings dict
_logged: set = set()  # (requester, tag, platform) already logged: one INFO line per session, not per resolution


def set_bound_env_reader(reader) -> None:
    """Install `reader() -> mapping` as the bound client env; None restores Hermes' own."""
    global _bound_env_reader
    _bound_env_reader = reader


def set_settings_reader(reader) -> None:
    """Install `reader() -> dict` returning `plugins.entries.qkeee-erp.settings`; None = no settings (path off)."""
    global _settings_reader
    _settings_reader = reader


def _settings() -> dict:
    try:
        value = _settings_reader() if _settings_reader else {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _bound(name: str) -> str:
    try:
        reader = _bound_env_reader
        if reader is None:
            from agent.session_client_env import bound_client_env as reader
        value = (reader() or {}).get(name)
    except Exception:  # Hermes missing or older: the path is off
        return ""
    return value if isinstance(value, str) else ""


def active_tag() -> str:
    """The plugin's default Instance tag, for callers that have no tool `tag` argument."""
    tag = _settings().get("active_env")
    return tag if isinstance(tag, str) else ""


def enabled(tag: str, platform: str) -> bool:
    return (_settings().get(SETTING) is True and (tag or active_tag()) == EVAL_TAG
            and (platform or "").strip().lower() == EVAL_PLATFORM)


def eval_requester(tag: str, platform: str) -> str:
    """The eval requester email for this session, or "" when the path is off or the value is not an eval address."""
    if not enabled(tag, platform):
        return ""
    value = _bound(REQUESTER_ENV)
    if not REQUESTER_PATTERN.fullmatch(value):
        return ""
    key = (value, tag or active_tag(), platform)
    if key not in _logged:
        _logged.add(key)
        logger.info("qkeee-erp: eval requester %s used (eval_identity on, tag %s, platform %s)", *key)
    return value


def fault_inject(tag: str, platform: str) -> str:
    """QKEEE_ERP_FAULT_INJECT from the bound client env under the same conditions, else ""."""
    return _bound(FAULT_ENV) if enabled(tag, platform) else ""
