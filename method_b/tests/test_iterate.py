"""Feature and iterative repair commands, with fake models and real hidden-test runs."""
import json
import re
import sys

import httpx
import pytest

from smells.config import load_config
from smells.core.models import ChatResult, FakeChatModel
from smells.eval.scan import collect_files
from smells.fixing import features as F, iterate as I
from smells.fixing.common import Meter, dependency_order, run_hidden_tests

CFG = load_config()
PKG = {"pkg/__init__.py": "",
       "pkg/one.py": "def total(xs):\n    return sum(xs)\n",
       "pkg/two.py": "from pkg.one import total\n\n\ndef cost(xs):\n    return total(xs) * 2\n"}


@pytest.fixture
def tests(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "test_base.py").write_text(
        "from pkg.two import cost\n\n\ndef test_cost():\n    SECRET_TEST = 4\n    assert cost([1, 1]) == SECRET_TEST\n")
    return base


def block(path, code):
    return f"### FILE: {path}\n```python\n{code}```\n"


def finding(smell, *targets):
    return {"smell": smell, "targets": list(targets), "severity": "medium", "evidence": "EVIDENCE", "fix": "FIX"}


# --- shared helpers

def test_order_puts_dependencies_first_and_survives_cycles():
    order = dependency_order(PKG)
    assert order.index("pkg/one.py") < order.index("pkg/two.py") and sorted(order) == sorted(PKG)
    cycle = {"p/a.py": "import p.b\n", "p/b.py": "import p.a\n"}
    assert sorted(dependency_order(cycle)) == ["p/a.py", "p/b.py"]


def test_meter_counts_failed_calls_and_keeps_waits_out_of_model_time():
    class Waits:
        name, _waited = "m", 0.0

        def chat(self, messages, tools=None, json_mode=False):
            raise httpx.ReadTimeout("slow")

    m = Meter(Waits())
    with pytest.raises(httpx.ReadTimeout):
        m.chat([])
    assert m.totals()["calls"] == 1 and m.totals()["tokens_in"] == 0


def test_two_test_folders_cannot_overwrite_each_other(tests):
    with pytest.raises(ValueError, match="test_base.py"):
        run_hidden_tests(PKG, [tests, tests], sys.executable)


# --- features

@pytest.fixture
def feature(tmp_path):
    (tmp_path / "spec.md").write_text("Add double(x) to pkg/three.py.")
    ft = tmp_path / "ft"
    ft.mkdir()
    (ft / "test_f1.py").write_text("from pkg.three import double\n\n\ndef test_double():\n    assert double(2) == 4\n")
    return tmp_path / "spec.md", ft


def add(llm, tests, feature, out):
    return F.add_features(llm, dict(PKG), "pkg", [feature[0]], tests, [feature[1]], out, sys.executable)


def test_features_keep_the_first_attempt_that_passes_everything(tmp_path, tests, feature):
    good = block("pkg/three.py", "def double(x):\n    return 2 * x\n")
    replies = iter(["no files",
                    good + block("pkg/one.py", "def total(xs):\n    return 0\n"),  # breaks an existing test
                    good])
    llm = FakeChatModel(lambda *a: ChatResult(text=next(replies), tokens_in=7))
    res = add(llm, tests, feature, tmp_path / "out")
    f = res["features"][0]
    assert f["accepted"] == 3 and res["completed"] == 1 and res["llm"]["calls"] == 3
    assert f["attempts"][0]["problem"] == "no files in the reply" and f["attempts"][1]["passed"] == 1
    assert collect_files(tmp_path / "out" / "final").keys() == PKG.keys() | {"pkg/three.py"}
    prompts = [m[-1]["content"] for m in llm.calls]
    assert len(set(prompts)) == 1  # no feedback between attempts
    assert "SECRET_TEST" not in prompts[0] and "smell" not in (prompts[0] + F.SYSTEM).lower()


def test_later_features_see_the_docs_and_earlier_specs_but_not_later_ones(tmp_path, tests, feature):
    for name in ("docs", "second"):
        (tmp_path / f"{name}.md").write_text(f"TEXT_OF_{name}")
    empty = tmp_path / "ft2"
    empty.mkdir()
    (empty / "test_f2.py").write_text("def test_ok():\n    pass\n")
    llm = FakeChatModel(lambda *a: block("pkg/three.py", "def double(x):\n    return 2 * x\n"))
    F.add_features(llm, dict(PKG), "pkg", [feature[0], tmp_path / "second.md"], tests, [feature[1], empty],
                   tmp_path / "out", sys.executable, docs=[tmp_path / "docs.md"])
    first, second = (m[-1]["content"] for m in llm.calls)
    assert "TEXT_OF_docs" in first and "TEXT_OF_second" not in first
    assert all(x in second for x in ("TEXT_OF_docs", "Add double(x)", "TEXT_OF_second"))


def test_failed_features_keep_the_last_passing_code(tmp_path, tests, feature):
    res = add(FakeChatModel(lambda *a: block("pkg/three.py", "def other():\n    pass\n")), tests, feature, tmp_path / "out")
    assert res["completed"] == 0 and len(res["features"][0]["attempts"]) == 3
    assert collect_files(tmp_path / "out" / "final") == PKG


@pytest.mark.parametrize("text,problem", [
    (block("other/x.py", "x = 1\n"), "outside"), (block("pkg/../x.py", "x = 1\n"), "outside"),
    (block("/pkg/x.py", "x = 1\n"), "outside"), (block("pkg/x.py", "def f(:\n"), "syntax error"),
    (block("pkg/x.py", "x = 1\n") * 2, "twice"), ("", "no files"),
])
def test_unusable_feature_replies_are_refused(text, problem):
    with pytest.raises(ValueError, match=problem):
        F.parse_files(text, "pkg")


# --- repair

def echo(messages, *a):
    """Fixer that adds a comment to the file, so the edit is safe."""
    text = messages[-1]["content"]
    code = re.search(r"Current content of `[^`]+`:\n```python\n(.*?)```", text, re.S).group(1)
    return ChatResult(text=f"```python\n# edited\n{code}```", tokens_in=3, tokens_out=1)


def is_review(messages):
    return "You are a strict code reviewer" in messages[0]["content"]


def run(tmp_path, tests, llm, method="llm_only", files=PKG, **kw):
    return I.iterate(CFG, dict(files), method, tmp_path / "run", [tests], sys.executable, llm, **kw)


def test_llm_only_reviews_all_files_then_only_edited_ones(tmp_path, tests):
    reviewed = []

    def llm(messages, *a):
        if is_review(messages):
            path = re.search(r"Review `([^`]+)`", messages[0]["content"]).group(1)
            reviewed.append(path)
            first = reviewed.count(path) == 1
            hits = [finding("flag_argument", "pkg/one.py::total")] if path == "pkg/one.py" and first else []
            return ChatResult(text=json.dumps({"findings": hits}), tokens_in=3, tokens_out=1)
        return echo(messages)

    model = FakeChatModel(llm)
    res = run(tmp_path, tests, model)
    assert reviewed == ["pkg/one.py", "pkg/two.py", "pkg/one.py"]  # the empty __init__.py is skipped
    assert res["outcome"] == "complete" and res["stop"] == "no findings" and res["slm"] is None
    assert res["rounds"][0]["edited"] == ["pkg/one.py"] and res["rounds"][0]["tests"]["still_passing"] == 1
    assert res["llm"]["calls"] == 4 and res["llm"]["tokens_in"] == 12  # reviews and fixes
    assert (tmp_path / "run/round_1/pkg/one.py").read_text().startswith("# edited")
    assert not any("SECRET_TEST" in m["content"] for c in model.calls for m in c)


def test_findings_in_unchanged_files_are_kept(tmp_path, tests):
    def llm(messages, *a):
        if is_review(messages):
            path = re.search(r"Review `([^`]+)`", messages[0]["content"]).group(1)
            name = {"pkg/one.py": "total", "pkg/two.py": "cost"}[path]
            return json.dumps({"findings": [finding("flag_argument", f"{path}::{name}")]})
        if "Current content of `pkg/two.py`" in messages[1]["content"]:
            return "I won't change it."
        return echo(messages)

    res = run(tmp_path, tests, FakeChatModel(llm))
    second = res["rounds"][1]
    assert second["find"]["reviewed"] == ["pkg/one.py"] and second["find"]["kept"] == 1
    assert {f["targets"][0] for f in second["findings"]} == {"pkg/one.py::total", "pkg/two.py::cost"}
    assert res["stop"] == "round limit"


def test_a_failed_review_is_retried_and_never_means_clean(tmp_path, tests):
    res = run(tmp_path, tests, FakeChatModel(lambda *a: "not json"))
    assert res["outcome"] == "complete" and res["stop"] == "review failed" and len(res["rounds"]) == 2
    assert res["rounds"][1]["find"]["reviewed"] == ["pkg/one.py", "pkg/two.py"]


def test_tests_do_not_undo_or_stop_repairs(tmp_path, tests):
    def llm(messages, *a):
        if is_review(messages):
            return json.dumps({"findings": [finding("flag_argument", "pkg/one.py::total")]
                               if "Review `pkg/one.py`" in messages[0]["content"] else []})
        return "```python\ndef total(xs):\n    return 0\n```"  # imports, but the behaviour is wrong

    res = run(tmp_path, tests, FakeChatModel(llm))
    assert len(res["rounds"]) == 2 and res["rounds"][0]["tests"]["still_passing"] == 0
    assert "return 0" in (tmp_path / "run/round_2/pkg/one.py").read_text()


@pytest.mark.parametrize("new,status", [
    ("def renamed(xs):\n    return 1\n", "rolled_back"),
    ("import missing_module_xyz\n\n\ndef total(xs):\n    return 1\n", "rolled_back"),
    ("def total(:\n", "failed"), (PKG["pkg/one.py"], "unchanged"),
])
def test_unsafe_file_edits_are_not_kept(new, status):
    llm = FakeChatModel(lambda *a: f"```python\n{new}```")
    files, log = I.fix_file(llm, "pkg/one.py", dict(PKG), [finding("flag_argument", "pkg/one.py::total")],
                            lambda fs: I.import_errors(fs, sys.executable))
    assert files == PKG and log["status"] == status


SMELLY = {**PKG, "pkg/one.py": "def total(xs, rate=1):\n    if rate > 37:\n        return sum(xs) * 0.85 + 12.5\n"
                               "    return sum(xs) * rate\n"}


def slm_reply(confirm):
    def reply(messages, *a):
        smell = re.search(r"exactly one smell: \*\*(\w+)\*\*", messages[0]["content"]).group(1)
        hits = [{"smell": smell, "location": "total", "severity": "medium", "evidence": "SLM_EVIDENCE", "fix": "f"}]
        return ChatResult(text=json.dumps({"reject": {}, "findings": hits if confirm else []}),
                          tokens_in=len(messages[0]["content"]) // 4, tokens_out=1)
    return reply


def test_slm_filters_candidates_and_reuses_unchanged_verdicts(tmp_path, tests):
    preds = I.StaticFinder(CFG, None, None).find(SMELLY, None)[0]
    assert "magic_numbers" in {f["smell"] for f in preds}  # all_candidates reports it without a model
    rejecting = FakeChatModel(slm_reply(False))
    res = I.iterate(CFG, dict(SMELLY), "slm", tmp_path / "a", [tests], sys.executable, FakeChatModel(echo), rejecting)
    assert res["stop"] == "no findings" and res["llm"]["calls"] == 0 and res["slm"]["calls"] == len(rejecting.calls) > 0
    llm = FakeChatModel(lambda *a: "```python\n" + SMELLY["pkg/one.py"] + "```")  # never changes anything
    res = I.iterate(CFG, dict(SMELLY), "slm", tmp_path / "b", [tests], sys.executable, llm, FakeChatModel(slm_reply(True)))
    r1, r2 = res["rounds"]
    assert r1["find"]["judged"] > 0 and r2["find"]["judged"] == 0 and r2["find"]["reused"] == r1["find"]["judged"]
    assert res["slm"]["calls"] == r1["find"]["judged"] and "SLM_EVIDENCE" in llm.calls[0][1]["content"]


def test_all_methods_have_the_same_setup_and_only_slm_uses_the_slm(tmp_path, tests):
    def llm(messages, *a):
        return '{"findings": []}' if is_review(messages) else echo(messages)

    res = {m: I.iterate(CFG, dict(SMELLY), m, tmp_path / m, [tests], sys.executable, FakeChatModel(llm),
                        FakeChatModel(slm_reply(True))) for m in I.METHODS}
    assert len({json.dumps(r["setup"], sort_keys=True) for r in res.values()}) == 1
    assert [m for m, r in res.items() if r["slm"]] == ["slm"]


def test_a_relative_python_path_works_in_the_import_check(tmp_path, tests, monkeypatch):
    (tmp_path / "py").symlink_to(sys.executable)
    monkeypatch.chdir(tmp_path)

    def llm(messages, *a):
        hits = [finding("flag_argument", "pkg/one.py::total")] if "Review `pkg/one.py`" in messages[0]["content"] else []
        return json.dumps({"findings": hits}) if is_review(messages) else echo(messages)

    res = I.iterate(CFG, dict(PKG), "llm_only", tmp_path / "run", [tests], "py", FakeChatModel(llm))
    assert res["outcome"] == "complete" and res["rounds"][0]["edits"][0]["status"] == "fixed"


def test_a_stopped_run_keeps_its_costs_but_is_not_complete(tmp_path, tests):
    def quota(messages, *a):
        if "Review `pkg/two.py`" in messages[0]["content"]:
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "http://x"), response=httpx.Response(429))
        return ChatResult(text='{"findings": []}', tokens_in=5)

    res = run(tmp_path, tests, FakeChatModel(quota))
    saved = json.loads((tmp_path / "run/summary.json").read_text())
    assert res["outcome"] == saved["outcome"] == "quota" and saved["llm"]["calls"] == 2 and saved["llm"]["tokens_in"] == 5


def test_cut_off_judge_prompts_stop_the_run(tmp_path, tests):
    cut = FakeChatModel(lambda *a: ChatResult(text='{"reject": {}, "findings": []}', tokens_in=50))
    res = run(tmp_path, tests, FakeChatModel(echo), "slm", SMELLY, slm=cut)
    assert res["outcome"] == "pipeline" and "PromptTruncated" in res["stop"]


def test_cross_file_duplicates_use_the_pair_fix_and_others_are_reported():
    dup = finding("duplicated_logic", "pkg/one.py::total", "pkg/two.py::cost")
    clump = finding("data_clumps", "pkg/one.py::total", "pkg/two.py::cost")
    llm = FakeChatModel(lambda *a: "nothing usable")
    files, edits = I.fix_round(llm, dict(PKG), [dup, clump], lambda fs: None)
    assert files == PKG and [(e["kind"], e["status"]) for e in edits] == [("pair", "failed"), ("unsupported", "skipped")]
    assert "### FILE: pkg/one.py" in llm.calls[0][1]["content"] and len(llm.calls) == 2  # one format retry


def test_pair_targets_become_qualified_names():
    code = {"a.py": "class A:\n    def f(self):\n        pass\n\n\nclass B:\n    def f(self):\n        pass\n"}
    assert I.targets_of("duplicated_logic", "a.py", "a.py::f@2|a.py::f@7", code) == ["a.py::A.f", "a.py::B.f"]
    assert I.targets_of("long_method", "a.py", "A.f", code) == ["a.py::A.f"]
