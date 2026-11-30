"""Blind labelling: packets, checks, agreement, scoring and the Part 1a decision rule."""
import csv
import json

import pytest

from smells.config import REPO_ROOT, load_config
from smells.core.schema import CODE_SMELLS
from smells.eval import labels as L, run as cli

A = "class Cart:\n    def total(self):\n        return 1\n\n    def tax(self):\n        return 2\n"
B = "def total(x):\n    return x\n\ndef tax(x):\n    return x\n\ndef fee(x):\n    return x\n"
GATES = load_config()["gates"]
RULE = {"projects": ["p1", "p2"], "repeats": 3, "min_total": 10, "min_per_project": 3}


def add_run(set_dir, project, mode, repeat, files=None, **summary):
    run = set_dir / f"{project}__{mode}__r{repeat}"
    files = {"pkg/a.py": A, "pkg/b.py": B} if files is None else files
    for f, code in files.items():
        (run / "generated" / f).parent.mkdir(parents=True, exist_ok=True)
        (run / "generated" / f).write_text(code)
    run.mkdir(parents=True, exist_ok=True)
    (run / "events.jsonl").write_text('{"event": "SECRET_LOG"}\n')
    (run / "summary.json").write_text(json.dumps({
        "outcome": "complete", "status": "ok", "project": project, "mode": mode, "repeat": repeat,
        "generated_files": sorted(files), "quality": {"missing_files": [], "syntax_errors": 0},
        "tests": {"pass_rate": 1.0}, **summary}))
    return run


@pytest.fixture
def env(tmp_path):
    for p in ("p1", "p2"):
        root = tmp_path / "projects" / p
        (root / "unit_tests").mkdir(parents=True)
        (root / "unit_tests" / "test_x.py").write_text("SECRET_TEST = 1\n")
        (root / "PRD.md").write_text(f"# PRD of {p}")
        for f in ("UML_class.md", "UML_sequence.md", "architecture_design.md"):
            (root / f).write_text("design")
        (root / "repo_config.json").write_text(json.dumps({"code_file_DAG": {"pkg/a.py": [], "pkg/b.py": []}}))

    class Env:
        set_dir = tmp_path / "runs" / "part1a"
        out = tmp_path / "labels" / "part1a"
        second = tmp_path / "labels" / "part1a_second"
        key_path = tmp_path / "labels" / "part1a.key.json"

        def runs(self, modes=("baseline",), repeats=3):
            for p in ("p1", "p2"):
                for m in modes:
                    for r in range(1, repeats + 1):
                        add_run(self.set_dir, p, m, r)

        def make(self, **kw):
            return L.make(self.set_dir, self.out, tmp_path / "projects", GATES, kw.pop("rule", RULE), **kw)

    e = Env()
    e.set_dir.mkdir(parents=True)
    (e.set_dir / "set.json").write_text("{}")
    return e


def review_all(packet):
    rows = list(csv.DictReader((packet / "review.csv").open()))
    L._write_csv(packet / "review.csv", L.REVIEW_COLS, [{**r, "reviewed": "yes"} for r in rows])


def fill(packet, rows):
    """rows: (item, smell, target, label[, notes])"""
    review_all(packet)
    L._write_csv(packet / "labels.csv", L.LABEL_COLS,
                 [dict(zip(L.LABEL_COLS, (*r, "money: repeated" if r[1] == L.PER_CONCEPT else ""))) for r in rows])


def item_for(key, project, repeat, mode="baseline"):
    return next(i for i, k in key["items"].items() if (k["project"], k["repeat"], k["mode"]) == (project, repeat, mode))


# --- make

def test_packet_has_all_code_but_nothing_that_gives_away_the_run(env):
    env.runs(modes=("baseline", "in_loop"), repeats=2)
    key = env.make(second=2)
    assert len(key["items"]) == 8
    for packet in (env.out, env.second):
        for p in packet.rglob("*"):
            assert "baseline" not in str(p.relative_to(packet)) and "in_loop" not in str(p.relative_to(packet))
            if p.is_file():
                text = p.read_text()
                for secret in ("in_loop", "baseline", "SECRET_LOG", "SECRET_TEST", "pass_rate", "__r1"):
                    assert secret not in text, (p, secret)
    assert (env.out / "item_01" / "code" / "pkg" / "a.py").read_text() == A
    assert "# PRD of p" in (env.out / "item_01" / "design.md").read_text()
    assert env.key_path.exists() and not list(env.out.rglob("*key*"))


def test_items_are_shuffled_and_the_seed_reproduces_the_order(env, tmp_path):
    env.runs(modes=("baseline", "in_loop"))
    key = env.make(seed=1)
    order = [k["run"] for k in key["items"].values()]
    assert order != sorted(order)
    again = L.make(env.set_dir, tmp_path / "again", tmp_path / "projects", GATES, RULE, seed=1)
    assert [k["run"] for k in again["items"].values()] == order
    assert "seed" in json.loads(env.key_path.read_text())


def test_second_packet_is_an_unlabelled_subset_with_the_same_item_numbers(env):
    env.runs()
    key = env.make(second=2)
    items = sorted(p.name for p in env.second.glob("item_*"))
    assert len(items) == 2 and items == key["second_items"]
    for i in items:
        assert (env.second / i / "code/pkg/a.py").read_text() == (env.out / i / "code/pkg/a.py").read_text()
    assert len(list(csv.DictReader((env.second / "review.csv").open()))) == 4
    with pytest.raises(L.LabelError, match="can't be scored"):
        L.score(env.second, env.key_path)


def test_make_refuses_unfinished_runs_overwrites_and_plain_folders(env, tmp_path):
    env.runs()
    bad = add_run(env.set_dir, "p1", "baseline", 4, outcome="quota")
    with pytest.raises(L.LabelError, match="finish these runs first: p1__baseline__r4"):
        env.make()
    bad.rename(tmp_path / "moved")
    (env.set_dir / "_failed" / "p1__baseline__r1.1").mkdir(parents=True)  # archived attempts are ignored
    assert len(env.make()["items"]) == 6
    with pytest.raises(L.LabelError, match="never overwritten"):
        env.make()
    with pytest.raises(L.LabelError, match="not a run set"):
        L.make(tmp_path, tmp_path / "x", tmp_path / "projects", GATES)


def test_make_can_select_modes_and_repeats(env):
    env.runs(modes=("baseline", "in_loop"))
    key = env.make(modes=["in_loop"], repeats=[1])
    assert sorted(k["run"] for k in key["items"].values()) == ["p1__in_loop__r1", "p2__in_loop__r1"]


def test_instructions_define_every_smell(env):
    env.runs()
    env.make()
    text = (env.out / "INSTRUCTIONS.md").read_text()
    for s in CODE_SMELLS:
        assert f"## Smell: {s}" in text
    assert text.count("**Reject when.**") == len(CODE_SMELLS)
    assert "**Fix.**" not in text and "<!--" not in text and "`file::<module>`" in text


# --- checks

def test_unreviewed_files_block_scoring(env):
    env.runs()
    env.make()
    with pytest.raises(L.LabelError, match="12 problem"):
        L.score(env.out)
    assert not (env.out / "original_labels.csv").exists()


@pytest.mark.parametrize("row,problem", [
    (("item_99", "primitive_obsession", "pkg/a.py::Cart.total", "smell"), "unknown item"),
    (("item_01", "god_class", "pkg/a.py::Cart", "smell"), "unknown smell"),
    (("item_01", "primitive_obsession", "pkg/a.py::Cart.total", "yes"), "label must be one of"),
    (("item_01", "primitive_obsession", "pkg/z.py::f", "smell"), "no file"),
    (("item_01", "primitive_obsession", "pkg/a.py::Cart.nope", "smell"), "no function or class"),
    (("item_01", "primitive_obsession", "pkg/a.py", "smell"), "must look like file::name"),
    (("item_01", "long_method", "", "smell"), "target is empty"),
    (("item_01", "magic_numbers", "pkg/b.py::tax | pkg/b.py::fee", "smell"), "one target per row"),
    (("item_01", "primitive_obsession", "pkg/b.py::tax", "smell", "rounding"), "start with the concept"),
    (("item_01", "primitive_obsession", "pkg/b.py::tax", "borderline", ": rounding"), "start with the concept"),
    (("item_01", "data_clumps", "pkg/b.py::tax", "smell"), "at least two"),
    (("item_01", "duplicated_logic", "pkg/b.py::tax | pkg/b.py::tax", "smell"), "listed twice"),
])
def test_invalid_rows_are_refused(env, row, problem):
    env.runs()
    env.make()
    fill(env.out, [row])
    with pytest.raises(L.LabelError, match=problem):
        L.score(env.out)


def test_valid_targets_and_group_rows(env):
    env.runs()
    env.make()
    fill(env.out, [("item_01", "magic_numbers", "pkg/a.py::<module>", "smell"),
                   ("item_01", "magic_numbers", "pkg/a.py::Cart.total", "smell"),
                   ("item_01", "duplicated_logic", "pkg/a.py::Cart.total | pkg/b.py::total", "smell")])
    assert len(L.read_labels(env.out)) == 3
    fill(env.out, [("item_01", "duplicated_logic", "pkg/b.py::tax | pkg/b.py::fee", "smell"),
                   ("item_01", "duplicated_logic", "pkg/b.py::fee | pkg/b.py::tax", "borderline")])
    with pytest.raises(L.LabelError, match="already have a row"):  # the same group in another order
        L.read_labels(env.out)


def test_primitive_obsession_counts_once_per_concept_and_item(env):
    env.runs()
    key = env.make()
    P, both = L.PER_CONCEPT, "pkg/b.py::tax | pkg/b.py::fee"
    fill(env.out, [("item_01", P, both, "smell", "money: rounding"),
                   ("item_01", P, both, "smell", "email: checks"),  # another concept in the same functions
                   ("item_02", P, both, "smell", "money: rounding"),  # another item
                   ("item_01", P, "pkg/b.py::total", "not_a_smell", "only stored")])
    run = key["items"]["item_01"]
    row = next(r for r in L.score(env.out)["runs"] if (r["project"], r["repeat"]) == (run["project"], run["repeat"]))
    assert row["by_smell"] == {P: 2}
    fill(env.out, [("item_01", P, "pkg/b.py::tax", "smell", "money: rounding"),
                   ("item_01", P, "pkg/b.py::fee", "borderline", " Money : format")])
    with pytest.raises(L.LabelError, match="'money' already has a row in item_01"):
        L.read_labels(env.out)


def test_concept_rows_match_when_one_person_lists_a_single_function():
    def row(smell, *targets):
        return {"item": "item_01", "smell": smell, "targets": frozenset(targets)}
    P = L.PER_CONCEPT
    assert L._same(row(P, "a"), row(P, "a", "b", "c"))
    assert not L._same(row(P, "a"), row(P, "b", "c"))
    assert not L._same(row(P, "a", "x"), row(P, "a", "b", "c"))  # one shared of several is not enough
    assert not L._same(row("duplicated_logic", "a"), row("duplicated_logic", "a", "b"))  # unchanged


def test_names_include_nested_and_conditional_definitions():
    code = "if True:\n    def f():\n        def g():\n            pass\nclass C:\n    class D:\n        def m(self): pass\n"
    assert {"f", "f.g", "C", "C.D", "C.D.m", L.MODULE} == L._names(code)
    assert L._names("def broken(:") is None


def test_labels_saved_by_a_spreadsheet_are_read(env):
    env.runs()
    env.make()
    review_all(env.out)
    (env.out / "labels.csv").write_bytes(
        b"\xef\xbb\xbfitem,smell,target,label,notes\r\nitem_01,primitive_obsession,pkg/b.py::tax,smell,money: x\r\n,,,,\r\n")
    assert len(L.read_labels(env.out)) == 1


def test_edited_or_removed_code_blocks_scoring(env):
    env.runs()
    env.make()
    fill(env.out, [])
    (env.out / "item_03" / "code" / "pkg" / "a.py").write_text(A + "# edited\n")
    with pytest.raises(L.LabelError, match="item_03 has changed"):
        L.score(env.out)


def test_size_limits_match_the_static_rules(env):
    fn = lambda name, lines: f"def {name}(x):\n" + "    x += 1\n" * (lines - 1)
    branchy = "def branchy(x):\n" + "    if x:\n        x = 1\n" * 10
    code = (fn("at_limit", 50) + "\n" + fn("over", 51) + "\n" + branchy + "\n"
            "def five(a, b, c, d, e):\n    return a\n\n"
            "class K:\n    def six(self, a, b, c, d, e, f):\n        return a\n\n"
            "    def five(self, a, b, c, d, e):\n        return a\n\n"
            "def outer():\n    def inner(a, b, c, d, e, f):\n        return a\n    return inner\n")
    for p in ("p1", "p2"):
        for r in (1, 2, 3):
            add_run(env.set_dir, p, "baseline", r, files={"m.py": code})
    env.make()
    sizes = {r["function"]: r for r in csv.DictReader((env.out / "item_01" / "sizes.csv").open())}
    assert {"at_limit", "over", "branchy", "five", "K.six", "K.five", "outer"} <= set(sizes)  # all of them, not only big ones
    assert (sizes["at_limit"]["lines"], sizes["over"]["lines"], sizes["branchy"]["complexity"]) == ("50", "51", "11")
    assert sizes["K.six"]["parameters"] == "6"  # self isn't counted
    text = (env.out / "INSTRUCTIONS.md").read_text()
    assert "more than 50 lines or complexity above 10" in text and "more than 5 parameters" in text

    ok = [("long_method", "over"), ("long_method", "branchy"), ("long_parameter_list", "K.six")]
    fill(env.out, [("item_01", s, f"m.py::{t}", "smell") for s, t in ok])
    assert len(L.read_labels(env.out)) == 3
    for s, t in [("long_method", "at_limit"), ("long_parameter_list", "five"), ("long_parameter_list", "K.five")]:
        fill(env.out, [("item_01", s, f"m.py::{t}", "smell")])
        with pytest.raises(L.LabelError, match="within the size limit"):
            L.read_labels(env.out)
        fill(env.out, [("item_01", s, f"m.py::{t}", "not_a_smell")])  # recording a lookalike is fine
        assert len(L.read_labels(env.out)) == 1
    if "outer.inner" not in sizes:
        fill(env.out, [("item_01", "long_parameter_list", "m.py::outer.inner", "smell")])
        with pytest.raises(L.LabelError, match="isn't in sizes.csv"):
            L.read_labels(env.out)


def test_changed_limits_block_scoring(env):
    env.runs()
    env.make()
    fill(env.out, [])
    (env.out / "limits.json").write_text(json.dumps({k: 1 for k in L.LIMITS}))
    with pytest.raises(L.LabelError, match="limits.json has changed"):
        L.score(env.out)


# --- agreement

def test_agreement_uses_originals_and_needs_no_key(env):
    env.runs()
    key = env.make(second=2)
    i, j = key["second_items"]
    other = next(x for x in key["items"] if x not in (i, j))
    first = [(i, "primitive_obsession", "pkg/b.py::tax", "smell"),
             (i, "duplicated_logic", "pkg/b.py::tax | pkg/b.py::fee | pkg/b.py::total", "smell"),
             (j, "magic_numbers", "pkg/b.py::fee", "smell"),
             (j, "flag_argument", "pkg/b.py::tax", "not_a_smell"),  # the other person listed nothing: no difference
             (other, "primitive_obsession", "pkg/b.py::tax", "smell")]  # not labelled twice, so it isn't counted
    fill(env.out, first)
    fill(env.second, [(i, "primitive_obsession", "pkg/b.py::tax", "smell"),
                      (i, "duplicated_logic", "pkg/b.py::tax | pkg/b.py::fee", "smell"),
                      (j, "magic_numbers", "pkg/b.py::fee", "borderline")])
    with pytest.raises(L.LabelError, match="smells label agree"):
        L.score(env.out)  # agreement comes before the key is used
    hidden = env.key_path.rename(env.key_path.with_suffix(".hidden"))
    res = L.agree(env.out, env.second)
    assert (res["both"], res["first_total"], res["second_total"], res["agreement"]) == (2, 3, 2, 0.8)
    assert [(d["smell"], d["first"], d["second"]) for d in res["differences"]] == [("magic_numbers", "smell", "borderline")]
    assert "80%" in L.format_agreement(res)
    # later corrections don't change the saved originals or the agreement
    fill(env.out, first[:2])
    assert L.agree(env.out, env.second)["agreement"] == 0.8
    hidden.rename(env.key_path)
    assert sum(r["confirmed"] for r in L.score(env.out)["runs"]) == 2  # scores use the corrected labels


def test_exact_matches_are_paired_before_partial_ones(env):
    env.runs()
    i, = env.make(second=1)["second_items"]
    exact = "pkg/b.py::tax | pkg/b.py::fee"
    wide = "pkg/b.py::tax | pkg/b.py::fee | pkg/b.py::total"
    fill(env.out, [(i, "duplicated_logic", wide, "smell"), (i, "duplicated_logic", exact, "smell")])
    fill(env.second, [(i, "duplicated_logic", exact, "smell"), (i, "duplicated_logic", wide, "borderline")])
    res = L.agree(env.out, env.second)
    assert res["both"] == 1 and [d["second"] for d in res["differences"]] == ["borderline"]


def test_agreement_is_undefined_when_nobody_finds_a_smell(env):
    env.runs()
    env.make(second=1)
    fill(env.out, [])
    fill(env.second, [])
    res = L.agree(env.out, env.second)
    assert res["agreement"] is None and "not defined" in L.format_agreement(res)


def test_incomplete_second_labels_are_not_saved(env):
    env.runs()
    env.make(second=1)
    fill(env.out, [])
    with pytest.raises(L.LabelError, match="not marked as reviewed"):
        L.agree(env.out, env.second)
    assert not (env.out / "original_labels.csv").exists() and not (env.second / "original_labels.csv").exists()


# --- score and decide

def test_scores_map_items_to_runs_and_count_only_confirmed_smells(env):
    env.runs()
    key = env.make()
    i = item_for(key, "p2", 3)
    fill(env.out, [(i, "primitive_obsession", "pkg/b.py::tax", "smell"), (i, "magic_numbers", "pkg/b.py::tax", "smell"),
                   (i, "flag_argument", "pkg/b.py::fee", "borderline"), (i, "flag_argument", "pkg/b.py::tax", "not_a_smell")])
    res = L.score(env.out)
    rows = {r["run"]: r for r in res["runs"]}
    r = rows["p2__baseline__r3"]
    assert (r["confirmed"], r["borderline"], r["loc"]) == (2, 1, 11) and r["by_smell"] == {"magic_numbers": 1, "primitive_obsession": 1}
    assert r["per_kloc"] == round(2000 / 11, 2)
    assert all(x["confirmed"] == 0 for name, x in rows.items() if name != "p2__baseline__r3")
    assert "decision" not in res and res["check_first"] == []
    assert (env.out / "original_labels.csv").exists()
    assert json.loads((env.out.parent / "part1a.scores.json").read_text())["runs"] == res["runs"]


def rows(p1, p2):
    return [{"project": p, "mode": "baseline", "repeat": r, "confirmed": n}
            for p, ns in (("p1", p1), ("p2", p2)) for r, n in enumerate(ns, 1)]


@pytest.mark.parametrize("p1,p2,enough", [
    ((7, 7, 7), (3, 3, 3), True),    # exactly at both limits
    ((7, 7, 7), (3, 3, 2), False),   # both just missed
    ((8, 8, 8), (3, 3, 2), False),   # total met, one project just below 3
    ((6, 7, 7), (3, 3, 3), False),   # each project met, total just below 10 (29 of 30)
    ((0, 20, 1), (9, 0, 0), True),   # averages, not every single repeat
    ((30, 30, 30), (0, 0, 0), False),
])
def test_decision_rule_boundaries(p1, p2, enough):
    d = L.decide(rows(p1, p2), RULE)
    assert d["enough_smells"] is enough and d["next"] == ("Part 1b" if enough else "Part 2")


def test_decision_needs_exactly_the_baseline_runs():
    ok = rows((5, 5, 5), (5, 5, 5))
    with pytest.raises(L.LabelError, match="exactly one baseline run"):
        L.decide(ok[:-1], RULE)
    with pytest.raises(L.LabelError, match="no other runs"):
        L.decide([*ok, {**ok[0], "mode": "in_loop"}], RULE)


def test_rule_is_fixed_when_the_packet_is_made(env, monkeypatch):
    env.runs()
    key = env.make()
    assert key["decision_rule"] == RULE
    fill(env.out, [])
    monkeypatch.setitem(RULE, "min_total", 0)  # a later change has no effect
    monkeypatch.setitem(RULE, "min_per_project", 0)
    res = L.score(env.out, apply_rule=True)
    assert res["decision"]["enough_smells"] is False and res["decision"]["rule"]["min_total"] == 10
    assert "**Decision: too few smells -> Part 2**" in L.format_scores(res)


def test_incomplete_code_makes_the_decision_provisional(env):
    env.runs()
    add_run(env.set_dir, "p1", "baseline", 1, files={}, quality={"missing_files": ["pkg/a.py"], "syntax_errors": 0},
            tests={"pass_rate": 0.0}, generated_files=[])
    add_run(env.set_dir, "p2", "baseline", 2, tests={"error": "crashed"})
    key = env.make()
    assert (env.out / item_for(key, "p1", 1) / "design.md").exists()  # kept as a result, with no code
    fill(env.out, [])
    res = L.score(env.out, apply_rule=True)
    assert len(res["check_first"]) == 2
    assert "missing files: pkg/a.py; only 0% of hidden tests pass" in res["check_first"][0]
    text = L.format_scores(res)
    assert "Provisional decision" in text and "Investigate before" in text


def test_configs_share_the_planned_rule():
    plan = {"projects": ["shop_orders", "event_scheduler"], "repeats": 3, "min_total": 10, "min_per_project": 3}
    assert load_config()["decision_rule"] == plan
    assert load_config(REPO_ROOT / "configs" / "benchmark.yaml")["decision_rule"] == plan


def test_cli_reports_problems_without_a_traceback(env):
    env.runs()
    env.make()
    with pytest.raises(SystemExit, match="not marked as reviewed"):
        cli.main(["label", "score", str(env.out)])
    review_all(env.out)
    with pytest.raises(SystemExit, match="No such file"):
        cli.main(["label", "agree", str(env.out), str(env.second)])
