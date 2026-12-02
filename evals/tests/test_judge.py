import io
import json
import subprocess

from evals.harness import loader
from evals.scorers.bare_judge import PROMPT, bare_judge
from evals.scorers.judge import build_judge, judge_identity


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def capture(content="PASS ok"):
    seen = {}

    def urlopen(req, timeout=None):
        seen["req"], seen["timeout"] = req, timeout
        return FakeResp(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
    return seen, urlopen


def test_none_when_unconfigured():
    assert build_judge({}) is None
    assert judge_identity({}) == {"provider": None, "model_id": None}


def test_model_path_sends_temperature_zero_and_rubric_prompt():
    seen, urlopen = capture()
    j = build_judge({"EVAL_JUDGE_MODEL": "z-ai/glm-5.2", "EVAL_JUDGE_API_KEY": "k", "EVAL_JUDGE_TIMEOUT": "7"},
                    urlopen=urlopen)
    sc = loader.load_by_id("E-E2E-17")
    assert bare_judge(sc, "which invoice?", j).status == "PASS"
    req = seen["req"]
    body = json.loads(req.data)
    assert req.full_url == "https://openrouter.ai/api/v1/chat/completions"
    assert body["model"] == "z-ai/glm-5.2" and body["temperature"] == 0
    assert body["messages"][0]["content"] == PROMPT.format(
        dimension=sc.judge_dimension, task=sc.rendered_prompt(), pass_if=sc.pass_if, reply="which invoice?")
    assert req.get_header("Authorization") == "Bearer k" and seen["timeout"] == 7
    assert judge_identity({"EVAL_JUDGE_MODEL": "z-ai/glm-5.2"}) == {"provider": "openrouter", "model_id": "z-ai/glm-5.2"}


def test_key_cmd_is_honoured():
    seen, urlopen = capture()
    calls = []

    def runner(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="secret\n", stderr="")
    j = build_judge({"EVAL_JUDGE_MODEL": "m", "EVAL_JUDGE_KEY_CMD": "echo secret"}, runner=runner, urlopen=urlopen)
    assert j("p") == "PASS ok"
    assert calls == [["echo", "secret"]]
    assert seen["req"].get_header("Authorization") == "Bearer secret"


def test_cmd_path_pipes_prompt_on_stdin():
    def runner(argv, **kw):
        assert kw["input"] == "hello"
        return subprocess.CompletedProcess(argv, 0, stdout="PASS x", stderr="")
    assert build_judge({"EVAL_JUDGE_CMD": "judge --x"}, runner=runner)("hello") == "PASS x"
