"""CAP-9 (sandbox half): the 'never run against production' guard and a resettable handle."""
from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from urllib.parse import urlparse

OFFLINE_ENDPOINT = "offline://recorded"


class ProductionGuardError(RuntimeError):
    pass


def allowed_endpoints() -> set[str]:
    """Hosts the owner has declared as the frozen eval sandbox: EVAL_SANDBOX_HOSTS=host1,host2."""
    return {h.strip() for h in os.environ.get("EVAL_SANDBOX_HOSTS", "").split(",") if h.strip()}


def assert_not_production(endpoint: str) -> None:
    """Allow only the offline marker or a host the owner listed in EVAL_SANDBOX_HOSTS."""
    if endpoint == OFFLINE_ENDPOINT:
        return
    host = urlparse(endpoint).hostname or endpoint
    if host not in allowed_endpoints():
        raise ProductionGuardError(
            f"{endpoint!r} is not in EVAL_SANDBOX_HOSTS ({sorted(allowed_endpoints())}); refusing to run.")


@dataclass
class SandboxHandle:
    endpoint: str
    snapshot_tag: str
    reset_cmd: str | None = None  # e.g. a wrapper around `bench restore`; set EVAL_SANDBOX_RESET_CMD

    def reset(self) -> None:
        if self.endpoint == OFFLINE_ENDPOINT:
            return
        if not self.reset_cmd:
            raise RuntimeError("EVAL_SANDBOX_RESET_CMD is not set: no way to restore the snapshot.")
        subprocess.run(shlex.split(self.reset_cmd), check=True)

    def snapshot_id(self) -> str:
        return self.snapshot_tag


def provision_sandbox(snapshot_tag: str = "frozen-dev-demo", endpoint: str = OFFLINE_ENDPOINT) -> SandboxHandle:
    assert_not_production(endpoint)
    return SandboxHandle(endpoint, snapshot_tag, os.environ.get("EVAL_SANDBOX_RESET_CMD"))
