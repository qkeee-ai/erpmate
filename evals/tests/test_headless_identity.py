"""The harness sends the requester to the plugin as QKEEE_ERP_EVAL_REQUESTER (Hermes 1.0 drops HERMES_* on a
`chat -q` turn). The plugin side is tested in plugins/qkeee-erp/tests/test_eval_session_identity.py."""
import subprocess

from evals.scripts import agent_turn_headless as at

EMAIL = "eval-hr-manager@qkeee.in"


def _run(hermes_cmd, base_env=None):
    seen = {}

    def runner(argv, **kw):
        seen.setdefault("calls", []).append(argv)
        seen["env"] = kw["env"]
        return subprocess.CompletedProcess(argv, 0, "ok\n", "session_id: s1\n")

    out = at.run_turn("p", "s9", EMAIL, "q", hermes_cmd=hermes_cmd, base_env=base_env or {}, runner=runner)
    return out, seen


def test_requester_is_passed_through_docker_exec():
    out, seen = _run(["docker", "exec", "c", "hermes"])
    assert "QKEEE_ERP_EVAL_REQUESTER=" + EMAIL in seen["calls"][0]
    assert seen["env"]["QKEEE_ERP_EVAL_REQUESTER"] == EMAIL
    assert out["cli_warnings"] == []


def test_exactly_one_process_runs_and_no_kanban_seed():
    _, seen = _run(["docker", "exec", "c", "hermes"], {"EVAL_HERMES_HOME": "/h"})
    assert len(seen["calls"]) == 1
    assert not any("KANBAN" in a or a == "python3" for a in seen["calls"][0])
    assert "HERMES_KANBAN_TASK" not in seen["env"]
