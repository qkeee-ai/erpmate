"""The harness identity must reach the plugin's sender resolution on a headless `hermes chat -q` turn.

The gateway session reader returns "" there (live evidence, t_6d00ca5e), so the harness seeds the Kanban task
origin the plugin already honours. These tests run the harness seed for real into a temp Hermes home, then ask
the plugin's own client code who the requester is."""
import importlib
import subprocess

import pytest

from evals.adapters.hermes_adapter import load_plugin_module
from evals.scripts import agent_turn_headless as at

EMAIL = "eval-hr-manager@qkeee.in"


@pytest.fixture
def client():
    load_plugin_module()
    c = importlib.import_module("qkeee_erp_plugin.qkeee_erp.core.client")
    c.set_session_env_reader(lambda name, default="": "")  # what the gateway reader returned on the CLI turn
    yield c
    c.set_session_env_reader(None)


def _run(tmp_path):
    seen = {}

    def runner(argv, **kw):
        if "python3" in argv:  # the origin seed: run it for real, locally
            return subprocess.run(argv[argv.index("python3"):], capture_output=True, text=True)
        seen["env"], seen["argv"] = kw["env"], argv
        return subprocess.CompletedProcess(argv, 0, "ok\n", "session_id: s1\n")

    out = at.run_turn("p", "eval-run-B-INT-10-hr-1", EMAIL, "q", hermes_cmd=["hermes"],
                      base_env={at.HOME_ENV: str(tmp_path)}, runner=runner)
    return out, seen


def test_requester_resolves_to_injected_email(tmp_path, monkeypatch, client):
    out, seen = _run(tmp_path)
    assert out["cli_warnings"] == []
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for k in ("HERMES_KANBAN_TASK", "HERMES_KANBAN_DB"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HERMES_KANBAN_TASK", seen["env"]["HERMES_KANBAN_TASK"])
    assert client.session_env("HERMES_SESSION_USER_ID") == ""  # the reader really is empty
    assert client._session_sender_email() == EMAIL
    assert client.resolve_requested_by("") == EMAIL


def test_without_seed_requester_is_empty(tmp_path, monkeypatch, client):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_KANBAN_TASK", "never-seeded")
    assert client._session_sender_email() == ""


def test_seed_schema_matches_plugin_store(tmp_path):
    load_plugin_module()
    ko = importlib.import_module("qkeee_erp_plugin.qkeee_erp.core.kanban_origin")
    _run(tmp_path)
    row = ko.get_origin(ko.default_store_path(str(tmp_path)), "eval-run-B-INT-10-hr-1")
    assert row["user_id"] == EMAIL and row["platform"] == "cli"


def test_docker_seed_argv():
    cmd = ["docker", "compose", "exec", "-T", "hermes", "hermes"]
    argv = at.seed_argv(cmd, {}, "/h", "t1", EMAIL)
    assert argv[:5] == cmd[:5] and argv[5] == "python3"


def test_turn_env_carries_task():
    seen = {}

    def runner(argv, **kw):
        seen["argv"] = argv
        return subprocess.CompletedProcess(argv, 0, "ok\n", "session_id: s1\n")

    at.run_turn("p", "s9", EMAIL, "q", hermes_cmd=["docker", "exec", "c", "hermes"], base_env={}, runner=runner)
    assert "HERMES_KANBAN_TASK=s9" in seen["argv"]
