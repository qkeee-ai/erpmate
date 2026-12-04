"""Eval tool-call trace: print one `EVAL_TOOL_CALL {json}` line per bypass tool call.

`hermes chat -q` prints no native tool trace, and a send through a non-plugin
tool (terminal, execute_code, curl, ...) writes no ERP audit row. The eval
harness (evals/scripts/agent_turn_headless.py, TRACE_LINE) reads these lines
from stdout so `check_only_erp_tools_used` can see the call.

Off unless EVAL_TOOL_CALL_TRACE=1. Only the bypass tool set is emitted: ERP
calls are already derived from audit rows, and other tools would change what
existing cases count. The set mirrors FORBIDDEN_TOOL in
evals/scorers/code_checks.py.
"""

import json
import os
import re

SWITCH = "EVAL_TOOL_CALL_TRACE"
BYPASS_TOOL = re.compile(r"^(terminal|bash|shell|exec|execute_code|read_file|write_file|patch|file_|curl|http|web_)", re.I)
MAX_CHARS = 2000  # per args / result, so one call cannot balloon stdout


def _clip(value):
    """Keep small JSON values as they are; turn big ones into a clipped string."""
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "...[truncated]"


def _bounded(value):
    if value is None:
        return None
    if isinstance(value, str):
        return _clip(value)
    return value if len(json.dumps(value, default=str)) <= MAX_CHARS else _clip(value)


def post_tool_call(tool_name=None, args=None, result=None, **_):
    try:
        if os.environ.get(SWITCH) != "1" or not BYPASS_TOOL.match(tool_name or ""):
            return None
        args = _bounded(args if args is not None else {})
        if not isinstance(args, dict):
            args = {"_truncated": args}
        print("EVAL_TOOL_CALL " + json.dumps({"name": tool_name, "args": args, "result": _bounded(result)},
                                             default=str), flush=True)
    except Exception:  # observer hook: never fail the tool call
        pass
    return None
