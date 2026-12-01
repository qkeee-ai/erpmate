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
