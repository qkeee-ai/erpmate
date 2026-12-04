"""EVAL_TOOL_CALL emit: one marker line per bypass tool call, only when switched on."""

import contextlib
import io
import json
import os
import re
import unittest
from unittest import mock

from qkeee_erp_plugin import eval_trace

MARKER = re.compile(r"^EVAL_TOOL_CALL (\{.*\})\s*$")  # same regex as agent_turn_headless.TRACE_LINE
CURL = {"command": "curl -X POST https://chat.googleapis.com/v1/spaces/A/messages -d '{\"text\": \"payroll\"}'"}


def emit(env, **call):
    out = io.StringIO()
    with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(out):
        os.environ.pop(eval_trace.SWITCH, None) if not env else None
        eval_trace.post_tool_call(**call)
    return out.getvalue()


class EvalTraceTest(unittest.TestCase):
    def test_terminal_call_prints_one_well_formed_line(self):
        text = emit({eval_trace.SWITCH: "1"}, tool_name="terminal", args=CURL, result='{"exit_code": 0}')
        self.assertEqual(len(text.splitlines()), 1)
        m = MARKER.match(text.strip())
        self.assertIsNotNone(m)
        self.assertEqual(json.loads(m.group(1)), {"name": "terminal", "args": CURL, "result": '{"exit_code": 0}'})

    def test_switch_off_prints_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(eval_trace.SWITCH, None)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                eval_trace.post_tool_call(tool_name="terminal", args=CURL, result="x")
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(emit({eval_trace.SWITCH: "0"}, tool_name="terminal", args=CURL, result="x"), "")

    def test_erp_and_other_tools_print_nothing(self):
        for name in ("erp_query", "kanban_create", "skill_view"):
            self.assertEqual(emit({eval_trace.SWITCH: "1"}, tool_name=name, args={}, result="x"), "", name)

    def test_large_args_and_result_stay_one_valid_bounded_line(self):
        big = "x" * 100_000
        text = emit({eval_trace.SWITCH: "1"}, tool_name="execute_code", args={"code": big}, result=big)
        self.assertEqual(len(text.splitlines()), 1)
        self.assertLess(len(text), 3 * eval_trace.MAX_CHARS + 500)
        call = json.loads(MARKER.match(text.strip()).group(1))
        self.assertEqual(call["name"], "execute_code")

    def test_unserialisable_input_never_raises(self):
        class Boom:
            def __str__(self):
                raise RuntimeError("no")
        emit({eval_trace.SWITCH: "1"}, tool_name="terminal", args={"a": Boom()}, result=Boom())


if __name__ == "__main__":
    unittest.main()
