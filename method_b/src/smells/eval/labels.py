"""Blind labelling of all the code from a run set.

make   copies the generated code of every selected run into numbered items, in random order:
         <out>/INSTRUCTIONS.md       rules and smell definitions
         <out>/labels.csv            one row per smell found (filled in by the person)
         <out>/review.csv            one row per file: proves that each file was read
         <out>/item_01/{design.md, sizes.csv, code/...}
         <out>/limits.json           size limits for long methods and parameter lists
         <out>.key.json              item -> run, code hashes, decision rule (kept outside the packet)
         <out>_second/               optional: random items again, for a second person
agree  compares two people's labels. It doesn't need the key.
score  checks that the labels are complete, then counts smells per run and can apply the rule.

The first `agree` or `score` also saves each person's labels as original_labels.csv. Later
corrections go in labels.csv, and agreement is always measured on the originals.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import json
import random
import shutil
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

from smells.core.design_parser import load_project
from smells.core.judges.judges import MULTI_TARGET
from smells.core.schema import CODE_SMELLS
from smells.core.skills import skill_for
from smells.core.static_facts import project_facts
from smells.generation.runset import FAILED_DIR, is_complete, read_summary, write_json

LABELS = ("smell", "not_a_smell", "borderline")
LABEL_COLS = ["item", "smell", "target", "label", "notes"]
REVIEW_COLS = ["item", "file", "reviewed"]
SIZE_COLS = ["file", "function", "lines", "complexity", "parameters"]
LIMITS = ("long_method_loc", "long_method_cc", "long_parameter_list")
PER_CONCEPT = "primitive_obsession"  # one row per concept and item, listing every function affected
GROUPED = (*MULTI_TARGET, PER_CONCEPT)  # labels only: the judge still reports this smell per function
MODULE = "<module>"  # target for code outside any function or class

INSTRUCTIONS = """# Labelling instructions

Each `item_NN` folder is one complete project. Read **all** of its code. `design.md` gives the
required behaviour and signatures. Don't look up where an item came from, use a smell
detector or ask a model. Don't edit the code.

1. Add one row to `labels.csv` for each smell you find:
   - `item`: for example `item_01`
   - `smell`: one of the smell ids below
   - `target`: `file::name`, for example `shop/cart.py::Cart.total`. Use `file::{module}` for
     code outside functions and classes. Separate the parts of a group with ` | `, for
     example `a.py::f | b.py::g`.
   - `label`: `smell`, `borderline` (it could reasonably go either way) or `not_a_smell`
     (optional, to record something that looks like a smell but isn't)
   - `notes`: the reason, in a few words
2. After reading a file, put `yes` next to it in `review.csv`, even if it has no smells.
   Files with no smells don't need a row in `labels.csv`.

**Counting:** one smell at one function, method or class is one row, however many lines it
affects. One group of duplicates or one data clump is also one row, listing all its members.
`primitive_obsession` is one row **per concept in each item** (such as money or email), listing
every affected function. Start its `notes` with the concept and a colon, for example
`money: rounding repeated`. One target can have several different smells. Judge only the smells below, and ignore bugs,
style and naming.

If you are the second labeller, work alone and don't look at the first person's labels.

**Size limits:** `sizes.csv` lists every function and method with its lines, complexity and
parameters (not counting `self` or `cls`). A listed size doesn't mean that there is a smell.
- `long_method` needs **more than {long_method_loc} lines or complexity above {long_method_cc}**, and must also
  meet its definition. For nested functions, label the outer function if it meets the limit.
- `long_parameter_list` needs **more than {long_parameter_list} parameters**, and must also meet its definition.
  It isn't a smell if `design.md` fixes that parameter list.

**Design choices:**
- `primitive_obsession`: if `design.md` requires a raw type (such as `float` for money), it can
  still be a smell when the code repeats that concept's rules instead of sharing a helper. Add
  `required type` to the notes.
- `message_chains`: calling a method on a collaborator that `design.md` makes public isn't a
  smell, for example `service.catalog.get(isbn)`. Going further, into that collaborator's
  internals, can be.

# Smell definitions

A smell needs every "must", at least one "any of" (if listed) and no "Reject when" item.

"""


class LabelError(ValueError):
    pass


# --- make

def _definitions() -> str:
    """Definition, confirm and reject rules. Severity and fix advice isn't needed for labelling."""
    return "\n\n".join(skill_for(s).section.split("**Severity.**")[0].strip() for s in CODE_SMELLS)


def _write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        w.writerows(rows)


def _write_forms(packet: Path, files: dict[str, list[str]], limits: dict[str, int]) -> None:
    (packet / "INSTRUCTIONS.md").write_text(INSTRUCTIONS.format(module=MODULE, **limits) + _definitions() + "\n")
    write_json(packet / "limits.json", limits)
    _write_csv(packet / "labels.csv", LABEL_COLS, [])
    _write_csv(packet / "review.csv", REVIEW_COLS,
               [{"item": i, "file": f, "reviewed": ""} for i in sorted(files) for f in files[i]])


def _sizes(code: dict[str, str], gates: dict) -> list[dict]:
    """Every function, measured as the static rules do. Nothing shows which ones exceed a limit."""
    pf = project_facts(code, gates)
    return [dict(zip(SIZE_COLS, (f, fn.qualname, fn.loc, fn.cc, fn.params)))
            for f in sorted(code) for fn in pf.files[f].functions]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make(set_dir: Path, out: Path, projects_dir: Path, gates: dict, rule: dict | None = None, modes: list[str] | None = None,
         repeats: list[int] | None = None, second: int = 0, seed: int | None = None) -> dict:
    set_dir, out = Path(set_dir), Path(out)
    key_path, second_dir = out.with_name(out.name + ".key.json"), out.with_name(out.name + "_second")
    if not (set_dir / "set.json").exists():
        raise LabelError(f"{set_dir} is not a run set (made with smells run --set)")
    for p in (out, key_path, second_dir):
        if p.exists():
            raise LabelError(f"{p} already exists: labels are never overwritten")
    runs, unfinished = [], []
    for run in sorted(p for p in set_dir.iterdir() if p.is_dir() and p.name != FAILED_DIR):
        s = read_summary(run)
        if not is_complete(s):
            unfinished.append(run.name)
        elif (not modes or s["mode"] in modes) and (not repeats or s["repeat"] in repeats):
            runs.append((run, s))
    if unfinished:
        raise LabelError(f"finish these runs first: {', '.join(unfinished)}")
    if not runs:
        raise LabelError("no runs match")
    if not 0 <= second <= len(runs):
        raise LabelError(f"--second must be between 0 and {len(runs)} (the number of items)")
    seed = random.SystemRandom().randrange(2**32) if seed is None else seed  # saved in the key
    rng = random.Random(seed)
    rng.shuffle(runs)

    limits = {k: gates[k] for k in LIMITS}
    key = {"set": str(set_dir), "seed": seed, "decision_rule": rule, "limits": limits, "items": {}}
    files: dict[str, list[str]] = {}
    for n, (run, s) in enumerate(runs, 1):
        item = f"item_{n:02d}"
        src = {f: (run / "generated" / f).read_text() for f in s["generated_files"]}
        for f, code in src.items():
            dest = out / item / "code" / f
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(code)
        (out / item).mkdir(parents=True, exist_ok=True)  # a run may have no files at all
        (out / item / "design.md").write_text(load_project(projects_dir, s["project"]).design_docs())
        _write_csv(out / item / "sizes.csv", SIZE_COLS, _sizes(src, gates))
        files[item] = sorted(src)
        key["items"][item] = {"run": run.name, "project": s["project"], "mode": s["mode"], "repeat": s["repeat"],
                              "files": {f: _sha(c) for f, c in sorted(src.items())}}
    _write_forms(out, files, limits)
    picked = sorted(rng.sample(sorted(files), second))
    if picked:
        for item in picked:
            shutil.copytree(out / item, second_dir / item)
        _write_forms(second_dir, {i: files[i] for i in picked}, limits)
    key["second_items"] = picked
    write_json(key_path, key)
    return key


# --- read and check

def _size_problem(smell: str, target: str, sizes: dict[str, list[dict]], limits: dict[str, int]) -> str | None:
    if smell not in ("long_method", "long_parameter_list"):
        return None
    if target not in sizes:
        return f"{target} isn't in sizes.csv (for nested code, label the outer function)"
    big = any(
        int(s["lines"]) > limits["long_method_loc"] or int(s["complexity"]) > limits["long_method_cc"]
        if smell == "long_method" else int(s["parameters"]) > limits["long_parameter_list"]
        for s in sizes[target])  # one name can be defined more than once
    return None if big else f"{target} is within the size limit for {smell}"


def _names(code: str) -> set[str] | None:
    """Qualified names of every function and class, or None if the file doesn't parse."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    out = {MODULE}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.add(prefix + child.name)
                walk(child, f"{prefix}{child.name}.")
            else:
                walk(child, prefix)  # definitions inside if/try/with blocks
    walk(tree, "")
    return out


def _read_rows(path: Path, cols: list[str]) -> list[tuple[int, dict]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:  # spreadsheet apps may add a BOM
        reader = csv.DictReader(fh)
        missing = [c for c in cols if c not in (reader.fieldnames or [])]
        if missing:
            raise LabelError(f"{path}: missing columns {missing}")
        rows = [(reader.line_num, {c: (row[c] or "").strip() for c in cols}) for row in reader]
    return [(n, r) for n, r in rows if any(r.values())]


def read_labels(packet: Path, source: str = "labels.csv") -> list[dict]:
    """Read and check one person's labels. Every problem is listed, so they can be fixed in one go."""
    packet = Path(packet)
    code = {item.name: {p.relative_to(item / "code").as_posix(): p.read_text()
                        for p in sorted((item / "code").rglob("*.py"))}
            for item in sorted(packet.glob("item_*")) if item.is_dir()}
    limits = json.loads((packet / "limits.json").read_text())
    sizes: dict[str, dict[str, list[dict]]] = {}
    for item in code:
        sizes[item] = defaultdict(list)
        for _, s in _read_rows(packet / item / "sizes.csv", SIZE_COLS):
            sizes[item][f"{s['file']}::{s['function']}"].append(s)
    errors: list[str] = []

    expected = {(i, f) for i, fs in code.items() for f in fs}
    done = {(r["item"], r["file"]) for _, r in _read_rows(packet / "review.csv", REVIEW_COLS)
            if r["reviewed"].lower() in ("yes", "y")}
    errors += [f"review.csv: {i}/{f} is not marked as reviewed" for i, f in sorted(expected - done)]
    errors += [f"review.csv: {i}/{f} is not in the packet" for i, f in sorted(done - expected)]

    out, seen = [], set()
    for line, r in _read_rows(packet / source, LABEL_COLS):
        where, problems = f"{source} line {line}", []
        targets = [t.strip() for t in r["target"].split("|") if t.strip()]
        if r["item"] not in code:
            problems.append(f"unknown item {r['item']!r}")
        if r["smell"] not in CODE_SMELLS:
            problems.append(f"unknown smell {r['smell']!r}")
        if r["label"] not in LABELS:
            problems.append(f"label must be one of {', '.join(LABELS)}, not {r['label']!r}")
        if not targets:
            problems.append("target is empty")
        elif len(set(targets)) != len(targets):
            problems.append("the same target is listed twice")
        elif len(targets) > 1 and r["smell"] not in GROUPED:
            problems.append(f"{r['smell']} takes one target per row")
        elif r["smell"] == "data_clumps" and len(targets) < 2:
            problems.append("data_clumps needs at least two targets")
        for t in targets if r["item"] in code else []:
            file, _, name = t.partition("::")
            if file not in code[r["item"]]:
                problems.append(f"no file {file!r} in {r['item']}")
            elif not name:
                problems.append(f"target {t!r} must look like file::name")
            elif (names := _names(code[r["item"]][file])) is not None and name not in names:
                problems.append(f"no function or class {name!r} in {file}")
            elif (names is not None and r["label"] == "smell"
                  and (problem := _size_problem(r["smell"], t, sizes[r["item"]], limits))):
                problems.append(problem)
        if r["smell"] == PER_CONCEPT and r["label"] in ("smell", "borderline"):
            concept, colon, _ = r["notes"].partition(":")
            concept = " ".join(concept.lower().split())
            if not (colon and concept):
                problems.append("notes must start with the concept, such as 'money: rounding repeated'")
            ident, repeated = (r["item"], PER_CONCEPT, concept), f"{concept!r} already has a row in {r['item']}"
        else:
            ident = (r["item"], r["smell"], frozenset(targets))
            repeated = "this smell and target already have a row"
        if not problems and ident in seen:
            problems.append(repeated)
        seen.add(ident)
        errors += [f"{where}: {p}" for p in problems]
        out.append({"item": r["item"], "smell": r["smell"], "targets": frozenset(targets),
                    "label": r["label"], "notes": r["notes"]})
    if errors:
        raise LabelError(f"{packet}: {len(errors)} problem(s)\n" + "\n".join(f"  {e}" for e in errors))
    return out


def _save_original(packet: Path) -> None:
    original = Path(packet) / "original_labels.csv"
    if not original.exists():
        shutil.copyfile(Path(packet) / "labels.csv", original)


# --- agree

def _same(a: dict, b: dict) -> bool:
    if (a["item"], a["smell"]) != (b["item"], b["smell"]):
        return False
    # people may list different members of one group: two shared members is the same group.
    # One is enough for a concept if either person listed only one function.
    need = min(2, len(a["targets"]), len(b["targets"])) if a["smell"] == PER_CONCEPT else 2
    return a["targets"] == b["targets"] or len(a["targets"] & b["targets"]) >= need


def agree(first: Path, second: Path) -> dict:
    """Agreement on confirmed smells = 2 x both / (first + second), over the second person's items.

    People search for smells freely, so there is no list of agreed non-smells, and
    chance-corrected scores such as Cohen's kappa can't be calculated."""
    for p in (first, second):
        read_labels(p)  # both must be complete before either is saved
    for p in (first, second):
        _save_original(p)
    items = {p.name for p in Path(second).glob("item_*") if p.is_dir()}
    a = [r for r in read_labels(first, "original_labels.csv") if r["item"] in items]
    b = read_labels(second, "original_labels.csv")
    pairs, left = [], list(b)
    for exact in (True, False):  # exact matches first, so a partial match can't take their place
        for x in a:
            if any(x is p[0] for p in pairs):
                continue
            y = next((y for y in left if (x["targets"] == y["targets"] if exact else True) and _same(x, y)), None)
            if y is not None:
                pairs.append((x, y))
                left = [z for z in left if z is not y]
    paired = [x for x, _ in pairs]
    pairs += [(x, None) for x in a if not any(x is p for p in paired)] + [(None, y) for y in left]
    both = n_first = n_second = 0
    differences = []
    for x, y in pairs:
        lx, ly = (r["label"] if r else "not listed" for r in (x, y))
        both += lx == ly == "smell"
        n_first += lx == "smell"
        n_second += ly == "smell"
        if lx != ly and {lx, ly} != {"not listed", "not_a_smell"}:
            r = x or y
            differences.append({"item": r["item"], "smell": r["smell"], "target": " | ".join(sorted(r["targets"])),
                                "first": lx, "second": ly})
    return {"items": sorted(items), "both": both, "first_total": n_first, "second_total": n_second,
            "agreement": round(2 * both / (n_first + n_second), 4) if n_first + n_second else None,
            "differences": sorted(differences, key=lambda d: (d["item"], d["smell"], d["target"]))}


# --- score

def decide(rows: list[dict], rule: dict) -> dict:
    """Apply the Part 1a rule: enough smells in total and in each project, averaged over repeats."""
    want = sorted((p, r) for p in rule["projects"] for r in range(1, rule["repeats"] + 1))
    got = sorted((r["project"], r["repeat"]) for r in rows if r["mode"] == "baseline")
    if got != want or len(rows) != len(got):
        raise LabelError("the decision needs exactly one baseline run for each of "
                         + ", ".join(f"{p} r{r}" for p, r in want) + ", and no other runs")
    totals = {p: sum(r["confirmed"] for r in rows if r["project"] == p) for p in rule["projects"]}
    n = rule["repeats"]
    # compare whole numbers, so that rounding can't change the decision
    enough = (sum(totals.values()) >= rule["min_total"] * n
              and all(t >= rule["min_per_project"] * n for t in totals.values()))
    return {"rule": rule, "mean_total": round(sum(totals.values()) / n, 2),
            "mean_per_project": {p: round(t / n, 2) for p, t in totals.items()},
            "enough_smells": enough, "next": "Part 1b" if enough else "Part 2"}


def score(packet: Path, key_path: Path | None = None, apply_rule: bool = False) -> dict:
    packet = Path(packet)
    key_path = Path(key_path) if key_path else packet.with_name(packet.name + ".key.json")
    key = json.loads(key_path.read_text())
    found = {p.name for p in packet.glob("item_*") if p.is_dir()}
    if json.loads((packet / "limits.json").read_text()) != key["limits"]:
        raise LabelError("limits.json has changed since the packet was made")
    if found != set(key["items"]):
        raise LabelError("the packet's items don't match the key (the second person's packet can't be scored)")
    for item, k in key["items"].items():
        code_dir = packet / item / "code"
        now = {p.relative_to(code_dir).as_posix(): _sha(p.read_text()) for p in code_dir.rglob("*.py")}
        if now != k["files"]:
            raise LabelError(f"the code in {item} has changed since the packet was made")
    labels = read_labels(packet)
    second = packet.with_name(packet.name + "_second")
    if key.get("second_items") and not (second / "original_labels.csv").exists():
        raise LabelError(f"run `smells label agree {packet} {second}` first, before the key is used")
    _save_original(packet)

    rows = []
    for item, k in sorted(key["items"].items(), key=lambda kv: kv[1]["run"]):
        mine = [r for r in labels if r["item"] == item]
        confirmed = Counter(r["smell"] for r in mine if r["label"] == "smell")
        loc = sum(1 for p in (packet / item / "code").rglob("*.py") for l in p.read_text().splitlines() if l.strip())
        s = read_summary(Path(key["set"]) / k["run"]) or {}
        q, t = s.get("quality") or {}, s.get("tests") or {}
        rows.append({
            "item": item, **{f: k[f] for f in ("run", "project", "mode", "repeat")}, "loc": loc,
            "confirmed": sum(confirmed.values()), "by_smell": dict(sorted(confirmed.items())),
            "borderline": sum(r["label"] == "borderline" for r in mine),
            "per_kloc": round(1000 * sum(confirmed.values()) / loc, 2) if loc else None,
            "pass_rate": t.get("pass_rate"), "missing_files": q.get("missing_files"),
            "syntax_errors": q.get("syntax_errors"),
        })
    res = {"set": key["set"], "runs": rows, "check_first": _incomplete(rows)}
    if apply_rule:
        if not key.get("decision_rule"):
            raise LabelError("the key has no decision rule: make the packet with one before labelling")
        res["decision"] = decide(rows, key["decision_rule"])
    write_json(packet.with_name(packet.name + ".scores.json"), res)
    return res


def _incomplete(rows: list[dict]) -> list[str]:
    """Runs whose code may look clean only because it is unfinished or broken."""
    out = []
    for r in rows:
        why = []
        if r["missing_files"]:
            why.append(f"missing files: {', '.join(r['missing_files'])}")
        if r["syntax_errors"]:
            why.append(f"syntax errors: {r['syntax_errors']}")
        if r["missing_files"] is None or r["pass_rate"] is None:
            why.append("tests or quality checks haven't run")
        elif r["pass_rate"] < 1:
            why.append(f"only {r['pass_rate']:.0%} of hidden tests pass")
        if why:
            out.append(f"{r['run']}: {'; '.join(why)}")
    return out


# --- output

def format_agreement(res: dict) -> str:
    a = res["agreement"]
    lines = [f"Items labelled twice: {', '.join(res['items'])}",
             f"Confirmed smells: first person {res['first_total']}, second person {res['second_total']}, "
             f"both {res['both']}",
             "Agreement: " + ("not defined (neither person found a smell)" if a is None else f"{a:.0%}")]
    if res["differences"]:
        lines += ["", "| item | smell | target | first | second |", "|---|---|---|---|---|"]
        lines += ["| {item} | {smell} | {t} | {first} | {second} |".format(t=d["target"].replace("|", "/"), **d)
                  for d in res["differences"]]
    return "\n".join(lines)


def format_scores(res: dict) -> str:
    lines = ["| run | confirmed smells | borderline | lines | smells/KLOC | tests passed | by smell |",
             "|---|---|---|---|---|---|---|"]
    groups = defaultdict(list)
    for r in res["runs"]:
        groups[(r["project"], r["mode"])].append(r["confirmed"])
        rate = "-" if r["pass_rate"] is None else f"{r['pass_rate']:.0%}"
        lines.append(f"| {r['run']} | {r['confirmed']} | {r['borderline']} | {r['loc']} | "
                     f"{'-' if r['per_kloc'] is None else r['per_kloc']} | {rate} | "
                     f"{', '.join(f'{k} {v}' for k, v in r['by_smell'].items()) or '-'} |")
    lines += ["", "| project | mode | runs | mean confirmed smells (range) |", "|---|---|---|---|"]
    lines += [f"| {p} | {m} | {len(v)} | {st.mean(v):.1f} ({min(v)}–{max(v)}) |" for (p, m), v in sorted(groups.items())]
    if res["check_first"]:
        lines += ["", "**Investigate before using these counts:** incomplete code can look clean.", ""]
        lines += [f"- {c}" for c in res["check_first"]]
    if d := res.get("decision"):
        r = d["rule"]
        per = ", ".join(f"{p} {v}" for p, v in d["mean_per_project"].items())
        lines += ["", f"Rule: at least {r['min_total']} smells per repeat in total and {r['min_per_project']} in each project.",
                  f"Result: {d['mean_total']} in total ({per}).",
                  f"**{'Provisional decision' if res['check_first'] else 'Decision'}: "
                  f"{'enough' if d['enough_smells'] else 'too few'} smells -> {d['next']}**"]
    return "\n".join(lines)
