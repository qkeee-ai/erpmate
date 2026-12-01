from evals.scripts import check_env_access as cea


def test_unreachable_items_give_nonzero_exit(capsys):
    rc = cea.main(["--dev-host", "127.0.0.1", "--dev-port", "9", "--demo-url", "http://127.0.0.1:9",
                   "--admin-email", "a@eval.invalid", "--hermes-cmd", "no-such-hermes-binary"])
    out = capsys.readouterr().out
    assert rc == 1 and "[FAIL] Operator CLI" in out and "0/6 items ok" in out
