"""Run sets: resume, failure kinds, schedule, scoring errors and generation statistics (no network)."""
import json

import httpx
import pytest

from smells.core.design_parser import load_project
from smells.core.models import ChatResult, FakeChatModel, OpenAICompatClient, ToolCall, failure_kind
from smells.config import load_config
from smells.eval import quality, report_stats, run as cli, tests_runner
from smells.generation import driver, runset

CODE = "def add(a, b):\n    return a + b\n"


def http_error(code):
    req = httpx.Request("POST", "https://api.example")
    return httpx.HTTPStatusError(f"{code} error", request=req, response=httpx.Response(code, request=req))


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A one-file project, a fake code-writing model and fake hidden tests."""
    root = tmp_path / "projects" / "calc"
    (root / "calc").mkdir(parents=True)
    (root / "unit_tests").mkdir()
    (root / "calc" / "__init__.py").write_text("")
    (root / "calc" / "core.py").write_text("# reference, must not leak\n")
    (root / "unit_tests" / "test_core.py").write_text("SECRET_TEST = 1\n")
    (root / "PRD.md").write_text("# PRD\nAdd numbers.")
    (root / "UML_class.md").write_text("```mermaid\nclassDiagram\n  class Calc {\n    +add() Int\n  }\n```")
    (root / "UML_sequence.md").write_text("```mermaid\nsequenceDiagram\n  participant U\n```")
    (root / "architecture_design.md").write_text("calc/core.py")
    (root / "repo_config.json").write_text(json.dumps({"code_file_DAG": {"calc/core.py": []}}))
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(json.dumps({"paths": {"projects": str(root.parent), "runs": str(tmp_path / "runs")}}))

    class Env:
        runs = tmp_path / "runs"
        project = load_project(root.parent, "calc")
        config = cfg_path
        error = None  # raised by the next model calls, if set
        reply = ChatResult(text="", tool_calls=[ToolCall("1", "write_file", {"path": "calc/core.py", "content": CODE})])
        tests = {"tests": 2, "passed": 2, "reference_tests": 2, "pass_rate": 1.0}

        def respond(self, *a):
            if self.error:
                raise self.error
            return self.reply

        def run(self, *extra, mode=("baseline",), name="s1"):
            cli.main(["run", "--mode", *mode, "--project", "calc", "--set", name, "--config", str(self.config), *extra])

        def summary(self, rid="calc__baseline__r1", name="s1"):
            return json.loads((self.runs / name / rid / "summary.json").read_text())

    e = Env()
    e.llm = FakeChatModel(e.respond, name="fake-llm")
    monkeypatch.setattr(driver, "get_model", lambda cfg, role: e.llm)
    monkeypatch.setattr(tests_runner, "evaluate_tests", lambda *a: dict(e.tests))
    return e


@pytest.mark.parametrize("exc,kind", [
    (http_error(429), "quota"), (http_error(503), "infrastructure"), (http_error(408), "infrastructure"),
    (httpx.ConnectError("refused"), "infrastructure"), (httpx.ReadTimeout("slow"), "infrastructure"),
    (http_error(400), "pipeline"), (http_error(401), "pipeline"), (KeyError("bug"), "pipeline"),
])
def test_failure_kinds(exc, kind):
    assert failure_kind(exc) == kind


def test_empty_api_reply_is_a_model_failure_not_a_crash():
    c = OpenAICompatClient({"base_url": "https://api.example", "model": "m"})
    for body in ({"choices": []}, {"choices": [{"finish_reason": "stop"}]}):
        c._http = httpx.Client(transport=httpx.MockTransport(lambda req, b=body: httpx.Response(200, json=b)))
        assert c.chat([{"role": "user", "content": "q"}]).text == ""


def test_schedule_finishes_each_repeat_and_rotates_modes():
    got = list(runset.schedule(["p", "q"], ["a", "b", "c"], 2))
    assert got == [(1, "p", "a"), (1, "p", "b"), (1, "p", "c"), (1, "q", "a"), (1, "q", "b"), (1, "q", "c"),
                   (2, "p", "b"), (2, "p", "c"), (2, "p", "a"), (2, "q", "b"), (2, "q", "c"), (2, "q", "a")]


def test_resume_skips_complete_runs_and_adds_missing_repeats(env):
    env.run()
    assert len(env.llm.calls) == 1
    env.run()
    assert len(env.llm.calls) == 1  # nothing generated again
    env.run("--repeats", "2")
    assert len(env.llm.calls) == 2
    s = env.summary("calc__baseline__r2")
    assert (s["set"], s["repeat"], s["outcome"]) == ("s1", 2, "complete")


@pytest.mark.parametrize("exc,kind,hint", [(http_error(429), "quota", "quota"),
                                           (httpx.ConnectError("refused"), "infrastructure", "Network"),
                                           (KeyError("bug"), "pipeline", "Fix it first")])
def test_stopped_run_is_not_scored_and_is_retried(env, exc, kind, hint):
    env.error = exc
    with pytest.raises(SystemExit, match=hint):
        env.run("--repeats", "3")
    assert len(env.llm.calls) == 1  # later repeats were not started
    s = env.summary()
    assert s["outcome"] == kind and "quality" not in s and "tests" not in s
    g = report_stats.generation_stats(env.runs)
    assert g["runs"] == [] and len(g["problems"]) == 1

    env.error = None
    env.run()
    assert env.summary()["outcome"] == "complete"
    assert (env.runs / "s1" / "_failed" / "calc__baseline__r1.1" / "events.jsonl").exists()
    g = report_stats.generation_stats(env.runs)
    assert len(g["runs"]) == 1 and g["problems"] == [] and g["failed_attempts"] == {"s1": 1}
    assert len(cli.load_summaries(env.runs)) == 1  # the archived attempt is not counted


def test_interrupted_run_without_a_summary_is_retried(env):
    stale = env.runs / "s1" / "calc__baseline__r1"
    stale.mkdir(parents=True)
    (stale / "events.jsonl").write_text('{"event": "run_start"}\n')
    env.run()
    assert env.summary()["outcome"] == "complete"
    assert "run_end" in (stale / "events.jsonl").read_text()
    assert "run_end" not in (env.runs / "s1" / "_failed" / "calc__baseline__r1.1" / "events.jsonl").read_text()


def test_model_failure_is_a_result_and_is_not_repeated(env):
    env.reply = ChatResult(text="I cannot do that.")
    env.tests = {"tests": 0, "passed": 0, "reference_tests": 2, "pass_rate": 0.0}
    env.run()
    calls = len(env.llm.calls)
    s = env.summary()
    assert s["outcome"] == "complete" and s["quality"]["missing_files"] == ["calc/core.py"]
    env.run()
    assert len(env.llm.calls) == calls
    r = report_stats.generation_stats(env.runs)["runs"][0]
    assert r["pass_rate"] == 0.0 and r["missing_files"] == 1
    assert "0/2" in "\n".join(report_stats.generation_markdown({"runs": [r], "problems": [], "failed_attempts": {}}))


@pytest.mark.parametrize("module,name,key", [(quality, "quality_metrics", "quality"),
                                             (tests_runner, "evaluate_tests", "tests")])
def test_scoring_error_is_not_a_score_and_is_redone_without_generating(env, monkeypatch, module, name, key):
    def boom(*a):
        raise RuntimeError("tool crashed")
    with monkeypatch.context() as m:
        m.setattr(module, name, boom)
        env.run()
    assert "tool crashed" in env.summary()[key]["error"]
    assert report_stats.generation_stats(env.runs)["runs"] == []
    env.run()
    assert len(env.llm.calls) == 1 and "error" not in env.summary()[key]
    assert len(report_stats.generation_stats(env.runs)["runs"]) == 1


def test_runs_without_tests_can_be_scored_later(env):
    env.run("--no-tests")
    assert "tests" not in env.summary()
    env.run()
    assert env.summary()["tests"]["pass_rate"] == 1.0 and len(env.llm.calls) == 1


def test_a_set_refuses_a_changed_config_or_project(env):
    env.run()
    old = env.config.read_text()
    env.config.write_text(json.dumps({**json.loads(old), "gates": {"long_method_loc": 10}}))
    with pytest.raises(SystemExit, match="changed: config"):
        env.run("--repeats", "2")
    env.config.write_text(old)
    (env.project.root / "unit_tests" / "test_core.py").write_text("CHANGED = 1\n")
    with pytest.raises(SystemExit, match="project:calc"):
        env.run("--repeats", "2")
    assert len(env.llm.calls) == 1
    env.run(name="s2")  # a new set is fine
    assert len(env.llm.calls) == 2


def test_fingerprint_covers_prompts_and_skills_but_not_evaluation_code(tmp_path, monkeypatch):
    src = tmp_path / "src" / "smells"
    for d in ("core/skills/x", "generation", "eval"):
        (src / d).mkdir(parents=True)
    skill, ev = src / "core/skills/x/SKILL.md", src / "eval/stats.py"
    skill.write_text("v1")
    ev.write_text("v1")
    monkeypatch.setattr(runset, "REPO_ROOT", tmp_path)
    cfg = load_config()
    first = runset.fingerprint(cfg)
    ev.write_text("v2")
    assert runset.fingerprint(cfg) == first
    skill.write_text("v2")
    assert runset.fingerprint(cfg)["code:core"] != first["code:core"]


@pytest.mark.parametrize("name", ["../x", "..", ".hidden", "a/b", ""])
def test_invalid_set_names_are_refused(env, name):
    with pytest.raises(SystemExit, match="invalid run set name"):
        env.run(name=name)
    assert env.llm.calls == [] and not env.runs.exists() and not (env.runs.parent / "x").exists()


def test_hidden_content_never_reaches_the_baseline_model(env):
    env.run()
    blob = json.dumps(env.llm.calls)
    assert "SECRET_TEST" not in blob and "must not leak" not in blob


def test_stats_report_mean_and_range():
    base = dict(set="s", project="p", mode="baseline", passed=1, reference_tests=2, missing_files=0, syntax_errors=0,
                loc=100, pylint_per_kloc=10.0, magic_numbers_compared=0, maintainability=50, import_cycles=0,
                llm_calls=1, llm_tokens=10, slm_calls=0, slm_tokens=0, slm_s=0.0, generation_s=1.0)
    runs = [{**base, "repeat": i, "pass_rate": p, "pylint_smells": n} for i, p, n in ((1, 0.5, 1), (2, 1.0, 4))]
    md = "\n".join(report_stats.generation_markdown({"runs": runs, "problems": [], "failed_attempts": {}}))
    assert "75.0% (50.0%–100.0%)" in md and "2.5 (1.0–4.0)" in md


# --- pylint: a failure must never look like clean code

def test_magic_comparisons_split_numbers_from_strings(tmp_path):
    (tmp_path / "a.py").write_text('def f(x, m):\n    if x > 37:\n        return 1\n    if x < 2.5:\n        return 2\n'
                                   '    if m == "fast":\n        return 3\n    return x * 0.18\n')
    q = quality.quality_metrics(tmp_path, ["a.py"], load_config()["gates"])
    assert q["pylint_magic_comparisons"] == {"numbers": 2, "other": 1}
    assert q["pylint_smells"] == 0  # reported separately


def test_clean_and_unparsable_files_do_not_raise(tmp_path):
    (tmp_path / "ok.py").write_text("X = 1\n")
    (tmp_path / "bad.py").write_text("def broken(:\n")
    q = quality.quality_metrics(tmp_path, ["ok.py", "bad.py"], load_config()["gates"])
    assert q["pylint_smells"] == 0 and q["syntax_errors"] == 1


@pytest.mark.parametrize("args", [["--no-such-option"], ["--load-plugins=no.such.plugin", "--enable=too-many-locals"]])
def test_pylint_setup_failures_raise(tmp_path, args):
    (tmp_path / "a.py").write_text("X = 1\n")
    with pytest.raises(quality.PylintError):
        quality._run_pylint(tmp_path, args, [str(tmp_path / "a.py")])
