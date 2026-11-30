"""Shared Part 1b / Part 2 code, with fake models only."""
import json
import sys

import pytest

from smells.config import load_config
from smells.core.models import ChatResult, FakeChatModel, failure_kind
from smells.core.schema import CODE_SMELLS
from smells.core.skills import skill_for
from smells.fixing import llm_reviewer as R
from smells.fixing.guard import PromptTruncated, TruncationGuard
from smells.fixing.pair_fix import fix_pair, import_errors, imports_module, parse_pair

GATES = load_config()["gates"]


# --- prompt guard

def guarded(chars, tokens):
    g = TruncationGuard(FakeChatModel(lambda *a: ChatResult(text="ok", tokens_in=tokens)))
    return g, lambda: g.chat([{"role": "user", "content": "x" * chars}])


def test_guard_uses_the_measured_ollama_numbers():
    # the `smells check` prompt: about 5792 x 4 characters, 8410 real tokens
    assert guarded(23168, 8410)[1]().text == "ok"
    for kept in (4098, 2050):  # cut at 8192 and 4096
        with pytest.raises(PromptTruncated) as e:
            guarded(23168, kept)[1]()
        assert failure_kind(e.value) == "pipeline"  # fix the setup; never count it as "no smell"


def test_guard_allows_text_and_short_prompts_and_counts_missing_usage():
    guarded(45000, 10000)[1]()  # 4.5 characters per token
    guarded(100, 1)[1]()
    g, call = guarded(45000, 0)
    call()
    assert g.unchecked == 1


# --- LLM reviewer

FILES = {"pkg/a.py": "class A:\n    def f(self, x):\n        return x\n",
         "pkg/b.py": "def g(x):\n    return x\n",
         "pkg/c.py": "SECRET_UNRELATED = 1\n"}


def finding(smell="flag_argument", targets=("pkg/a.py::A.f",), **kw):
    return {"smell": smell, "targets": list(targets), "severity": "medium", "evidence": "e", "fix": "f", **kw}


def reply(*items):
    return json.dumps({"findings": list(items)})


def test_review_prompt_has_every_definition_but_nothing_about_candidates():
    p = R.build_prompt("pkg/a.py", FILES, ["pkg/b.py", "pkg/a.py"], GATES)
    for s in CODE_SMELLS:
        assert skill_for(s).section in p
    assert "def g(x)" in p and "SECRET_UNRELATED" not in p and p.count("class A:") == 1
    for leak in ("static analyser", "flagged ONE candidate", "Static facts", "The static facts"):
        assert leak not in p
    assert "more than 50 lines or complexity above 10" in p and "more than 5 parameters" in p


def test_bad_findings_are_dropped_without_losing_good_ones():
    good, pair = finding(), finding("duplicated_logic", ("pkg/a.py::A.f", "pkg/b.py::g"))
    bad = [finding("god_class"), finding(severity="critical"), finding(evidence=""),
           finding(targets=["pkg/a.py::A.nope"]), finding(targets=[]), finding(targets=["pkg/b.py::g"]),
           finding("duplicated_logic"), finding(targets=["pkg/a.py::A", "pkg/a.py::A.f"]), good, "text"]
    found, dropped = R.parse_review(reply(good, pair, *bad), "pkg/a.py", FILES)
    assert [f["smell"] for f in found] == ["flag_argument", "duplicated_logic"]
    assert len(dropped) == len(bad)


def test_review_retries_once_filters_severity_and_counts_all_costs():
    replies = iter(["not json", reply(finding(), finding("magic_numbers", severity="low"))])
    llm = FakeChatModel(lambda *a: ChatResult(text=next(replies), tokens_in=10, tokens_out=2))
    r = R.review_file(llm, "pkg/a.py", FILES, GATES)
    assert [f["smell"] for f in r.findings] == ["flag_argument"]
    assert (r.calls, r.tokens_in, r.tokens_out, r.invalid_replies, r.failed) == (2, 20, 4, 1, False)


def test_an_unusable_review_is_not_reported_as_clean():
    r = R.review_file(FakeChatModel(lambda *a: "nope"), "pkg/a.py", FILES, GATES)
    assert r.failed and r.calls == 2 and r.findings == []
    clean = R.review_file(FakeChatModel(lambda *a: reply()), "pkg/a.py", FILES, GATES)
    assert not clean.failed and clean.findings == []


def test_merge_keeps_a_cross_file_finding_once():
    a = finding("duplicated_logic", ("pkg/a.py::A.f", "pkg/b.py::g"))
    b = finding("duplicated_logic", ("pkg/b.py::g", "pkg/a.py::A.f"))
    assert R.merge([R.ReviewResult([a]), R.ReviewResult([b, finding()])]) == [a, finding()]


# --- cross-file fixes

ONE, TWO = "pkg/one.py", "pkg/two.py"
CODE = {"pkg/__init__.py": "",
        ONE: "def total(xs):\n    return sum(xs)\n",
        TWO: "def cost(xs):\n    return sum(xs)\n",
        "pkg/three.py": "from pkg.two import cost\n"}
NEW_ONE = "def _add(xs):\n    return sum(xs)\n\n\ndef total(xs):\n    return _add(xs)\n"
NEW_TWO = "from pkg.one import _add\n\n\ndef cost(xs):\n    return _add(xs)\n"
DUP = finding("duplicated_logic", (f"{TWO}::cost", f"{ONE}::total"))
ORDER = list(CODE)


def pair_reply(one=NEW_ONE, two=NEW_TWO):
    return f"### FILE: {ONE}\n```python\n{one}```\n### FILE: {TWO}\n```python\n{two}```"


def real_check(files):
    return import_errors(files, sys.executable)


def run_fix(*replies, files=CODE, check=real_check, dup=DUP):
    it = iter(replies)
    before = dict(files)
    llm = FakeChatModel(lambda *a: ChatResult(text=next(it), tokens_in=5, tokens_out=1))
    out, log = fix_pair(llm, files, dup, ORDER, check)
    assert files == before  # the input is never changed
    return out, log


def test_pair_fix_changes_both_files_and_every_module_imports():
    out, log = run_fix(pair_reply())
    assert log["status"] == "fixed" and log["files"] == [ONE, TWO]  # dependency order, not target order
    assert out == {**CODE, ONE: NEW_ONE, TWO: NEW_TWO}


@pytest.mark.parametrize("one,two,reason", [
    (NEW_ONE, "from pkg.one import _missing\n\n\ndef cost(xs):\n    return 1\n", "ImportError"),
    (NEW_ONE, NEW_TWO.replace("def cost", "def price"), "public names removed: pkg/two.py::cost"),
    ("def total(xs):\n    from .two import cost\n    return cost(xs)\n", CODE[TWO], "pkg/one.py imports pkg/two.py"),
])
def test_unsafe_pair_fixes_restore_both_files(one, two, reason):
    out, log = run_fix(pair_reply(one, two))
    assert out == CODE and log["status"] == "rolled_back" and reason in log["reason"]
    assert log["calls"] == 1  # still counted


def test_a_break_in_a_third_module_restores_both_files():
    files = {**CODE, "pkg/three.py": "from pkg.two import _private\n", TWO: CODE[TWO] + "\n\n_private = 1\n"}
    out, log = run_fix(pair_reply(), files=files)
    assert out == files and log["status"] == "rolled_back" and log["reason"].startswith("pkg/three.py")


def test_pair_fix_retries_an_unusable_reply_once():
    out, log = run_fix("no code", pair_reply())
    assert log["status"] == "fixed" and (log["calls"], log["format_retries"], log["tokens_in"]) == (2, 1, 10)
    out, log = run_fix("no code", pair_reply(one="def broken(:\n"))
    assert out == CODE and log["status"] == "failed" and "syntax error" in log["reason"]


def test_pair_fix_makes_no_call_when_it_cannot_be_safe():
    same_file = finding("duplicated_logic", (f"{ONE}::total", f"{ONE}::other"))
    for kw in ({"dup": same_file}, {"check": lambda files: "already broken"},
               {"files": {**CODE, ONE: "from pkg import two\n" + CODE[ONE]}}):
        out, log = run_fix(**kw)
        assert log["status"] == "skipped" and log["calls"] == 0 and out == kw.get("files", CODE)
    assert run_fix(pair_reply(CODE[ONE], CODE[TWO]))[1]["status"] == "unchanged"


def test_pair_replies_must_name_exactly_the_two_files():
    with pytest.raises(ValueError, match="one code block each"):
        parse_pair(pair_reply() + f"\n### FILE: pkg/three.py\n```python\nx = 1\n```", ONE, TWO)
    with pytest.raises(ValueError, match="one code block each"):
        parse_pair(f"### FILE: {ONE}\n```python\nx = 1\n```", ONE, TWO)


@pytest.mark.parametrize("code,expected", [
    ("import pkg.two", True), ("from pkg import two", True), ("from . import two", True),
    ("from .two import cost", True), ("def f():\n    from pkg.two import cost", True),
    ("import pkg", False), ("from pkg import twofold", False), ("import pkg.twofold", False), ("from two import x", False),
])
def test_imports_are_detected(code, expected):
    assert imports_module(code, ONE, TWO) is expected


def test_import_check_hides_api_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    assert import_errors({"m.py": "import os\nassert 'GEMINI_API_KEY' not in os.environ\n"}, sys.executable) is None


# --- feedback turns

def test_gemini_thought_signatures_are_sent_back_with_tool_calls(tmp_path):
    from smells.core.codegen import UnitGenerator, WriteOutcome
    from smells.core.models import ToolCall

    extra = {"google": {"thought_signature": "SIG"}}

    class Project:
        def design_docs(self):
            return ""

        def source_files(self):
            return ["m.py"]

    class Log:
        def event(self, *a, **k):
            pass

    def reply(*a):
        return ChatResult(text="", tool_calls=[ToolCall("c1", "write_file", {"path": "m.py", "content": "x = 1"})],
                          raw_message={"tool_calls": [{"id": "c1", "extra_content": extra}]})

    llm = FakeChatModel(reply)
    UnitGenerator(llm, Project(), {}, Log()).generate("m.py", {}, lambda code, i: WriteOutcome("fix it", accept=i == 1))
    sent = next(m for m in llm.calls[1] if m["role"] == "assistant")
    assert sent["tool_calls"][0]["extra_content"] == extra
