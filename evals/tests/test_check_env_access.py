from evals.scripts import check_env_access as cea


def test_unreachable_items_give_nonzero_exit(capsys):
    rc = cea.main(["--dev-host", "127.0.0.1", "--dev-port", "9", "--demo-url", "http://127.0.0.1:9",
                   "--admin-email", "a@eval.invalid", "--hermes-cmd", "no-such-hermes-binary"])
    out = capsys.readouterr().out
    assert rc == 1 and "[FAIL] Operator CLI" in out and "0/6 items ok" in out


def test_http_403_and_401_count_as_reachable(monkeypatch):
    import urllib.error

    for code in (401, 403):
        def boom(*a, **k):
            raise urllib.error.HTTPError("u", code, "x", {}, None)
        monkeypatch.setattr(cea.urllib.request, "urlopen", boom)
        item = cea.probe_http("https://demo.example")
        assert item.ok and "reachable" in item.detail
    def boom500(*a, **k):
        raise urllib.error.HTTPError("u", 500, "x", {}, None)
    monkeypatch.setattr(cea.urllib.request, "urlopen", boom500)
    assert not cea.probe_http("https://demo.example").ok


def test_soft_only_failure_exits_zero_and_warns(monkeypatch, capsys):
    ok = lambda n, soft=False: cea.Item(n, True, "fine", soft)
    soft_fail = cea.Item("audit doctype Qkeee Bot Job Approval", False, "query exit 1", True)
    monkeypatch.setattr(cea, "run_checks", lambda a: [ok("a"), ok("b"), soft_fail])
    rc = cea.main(["--admin-email", "a@eval.invalid"])
    out = capsys.readouterr().out
    assert rc == 0 and "[WARN] audit doctype Qkeee Bot Job Approval" in out and "2/3 items ok" in out


def test_unconverged_job_approval_probe_names_the_cause_and_asks_hint():
    assert "kanban_card_id" in cea.AUDIT_DOCTYPES["Qkeee Bot Job Approval"]
    item = cea._soften(cea.Item("x", False, "query exit 1"), "Qkeee Bot Job Approval")
    assert item.soft and "init-bot" in item.detail
