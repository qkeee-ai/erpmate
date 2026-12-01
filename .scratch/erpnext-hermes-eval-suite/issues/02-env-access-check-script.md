# Env-access check script

Status: resolved (script written and tested offline; the real check is in issue 04)
Type: task
Blocked by: none
Triage: done

## Change

`evals/scripts/check_env_access.py` probes the dev host, the demo ERPNext, the Operator CLI, bot `health`, and the audit doctypes through the ordinary `query` path. It prints one line per item and exits 1 if any item fails.

## Not run against the real hosts

The build sandbox cannot reach `dxaipi` or `demo.qkeee.in` (the proxy answers 403 on CONNECT). It was not pointed at them. The test runs it against a closed local port and checks for a nonzero exit.

Command for the dev host:

```
python evals/scripts/check_env_access.py --profile dev-erp --tag demo_erp --admin-email <System Manager email>
```
