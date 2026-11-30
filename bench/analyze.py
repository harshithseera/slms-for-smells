"""Analysis of a scored benchmark run -> runs/analysis.md (+ CSVs). Read-only on the run outputs.

  python bench/analyze.py [--runs-dir runs]

1. Per condition: smells (judge, PyExamine, both methods' rules), tests, cost; per writer and per project group.
2. Paired comparisons with bootstrap 95% CIs over projects (repeats averaged within a project first;
   a pair counts only when both conditions finished for that project/repeat/writer).
3. Detection quality against the Sonnet judge: Method A's detectors on the diagrams, Method B's (and the
   LLM reviewer's, and the rules') findings on the code they were run on.
4. Judge self-consistency (re-judged sample) and rule-vs-judge agreement.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics as st
from collections import defaultdict
from pathlib import Path

import yaml

BENCH = Path(__file__).resolve().parent
OUTCOMES = {  # column in scores.csv -> label; lower is better except tests
    "judge_medium_high": "judge smells (medium+high)",
    "judge_total": "judge smells (all)",
    "judge_per_kloc": "judge smells (medium+high) per KLOC",
    "pyx_Code": "PyExamine code smells",
    "pyx_total": "PyExamine all smells",
    "a_ast_smells_total": "Method A AST smells",
    "b_total": "Method B rule/gate candidates",
    "test_pass_rate": "hidden-test pass rate",
}
PAIRS = [  # (treatment, control, question)
    ("nudge", "baseline", "Does a generic quality reminder help?"),
    ("A", "baseline", "Does Method A help?"),
    ("A", "nudge", "Does A's detection add to a generic reminder?"),
    ("A", "llm_dad", "SLM advisory vs the writer's own advisory"),
    ("A", "rules_dad", "SLM advisory vs a rule-based advisory"),
    ("B", "baseline", "Does Method B help?"),
    ("B", "llm_review", "SLM review vs the writer's own review"),
    ("B", "rules_repair", "SLM-filtered vs unfiltered rule findings"),
    ("B", "A", "Which intervention point works better?"),
    ("AB", "A", "Does B add to A?"),
    ("AB", "B", "Does A add to B?"),
    ("ABi", "AB", "Does carrying the DAD into repair help?"),
]
A_TO_ID = {"God Class": "god_class", "Cyclic Dependency": "cyclic_dependency", "Hub-like Modularization":
           "hub_like_modularization", "Deep Hierarchy": "deep_hierarchy", "Wide Hierarchy": "wide_hierarchy",
           "Data Class": "data_class", "Long Parameter List": "long_parameter_list", "Primitive Obsession":
           "primitive_obsession", "Long Method": "long_method", "Magic Number Risk": "magic_numbers"}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_rows(runs: Path, groups: dict) -> list[dict]:
    rows = list(csv.DictReader((runs / "scores.csv").open()))
    for r in rows:
        r["group"] = groups.get(r["project"], "?")
        r["b_total"] = sum(num(v) or 0 for k, v in r.items() if k.startswith("b_") and k != "b_total")
        mh, loc = num(r.get("judge_medium_high")), num(r.get("loc"))
        r["judge_per_kloc"] = 1000 * mh / loc if mh is not None and loc else None
        r["llm_tokens"] = sum(num(r.get(k)) or 0 for k in ("llm_tokens_in", "llm_tokens_out", "review_tokens_in",
                                                         "review_tokens_out", "detect_llm_detect_tokens_in",
                                                         "detect_llm_detect_tokens_out"))
        r["slm_s"] = (num(r.get("slm_latency_s")) or 0) + (num(r.get("detect_slm_s")) or 0)
        r["slm_energy_j"] = (num(r.get("slm_energy_net_j")) or 0) + (num(r.get("detect_slm_energy_net_j")) or 0)
    return rows


def mean(xs):
    xs = [x for x in xs if x is not None]
    return st.mean(xs) if xs else None


def fmt(x, d=2):
    return "–" if x is None else f"{x:.{d}f}"


def boot_ci(diffs: list[float], n=5000, seed=0) -> tuple:
    if len(diffs) < 2:
        return (mean(diffs), None, None)
    rng = random.Random(seed)
    ms = sorted(st.mean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return st.mean(diffs), ms[int(0.025 * n)], ms[int(0.975 * n) - 1]


def paired(rows, a, b, col, writer=None, group=None) -> tuple:
    """Per project: mean over repeats (and writers, if pooled) of treatment - control, paired by run."""
    cell = {(r["writer"], r["project"], r["repeat"], r["condition"]): num(r.get(col)) for r in rows
            if (writer is None or r["writer"] == writer) and (group is None or r["group"] == group)}
    per_proj = defaultdict(list)
    for (w, p, rep, c), v in cell.items():
        if c == a and v is not None and cell.get((w, p, rep, b)) is not None:
            per_proj[p].append(v - cell[(w, p, rep, b)])
    return boot_ci([st.mean(v) for v in per_proj.values()]) + (len(per_proj),)


def names_of(loc: str) -> set:
    """file::Class.method | ... -> {(file, last name)}; tolerant of missing file parts."""
    out = set()
    for part in str(loc).split("|"):
        f, _, n = part.strip().rpartition("::")
        n = re.sub(r"@\d+$", "", n.strip())
        out.add((f.strip(), n.split(".")[-1]))
    return out


def same_place(a: set, b: set) -> bool:
    return any(n1 == n2 and (not f1 or not f2 or f1 == f2) for f1, n1 in a for f2, n2 in b)


def prf(preds: list, gold: list) -> dict:
    """preds/gold: lists of (smell, names). A gold item is found if any pred matches it; a pred is correct if
    it matches any gold item."""
    tp_g = sum(any(p[0] == g[0] and same_place(p[1], g[1]) for p in preds) for g in gold)
    tp_p = sum(any(p[0] == g[0] and same_place(p[1], g[1]) for g in gold) for p in preds)
    return {"preds": len(preds), "gold": len(gold), "precision": tp_p / len(preds) if preds else None,
            "recall": tp_g / len(gold) if gold else None}


def pool(results: list[dict]) -> dict:
    p = sum(r["preds"] for r in results)
    g = sum(r["gold"] for r in results)
    tp_p = sum((r["precision"] or 0) * r["preds"] for r in results)
    tp_g = sum((r["recall"] or 0) * r["gold"] for r in results)
    return {"preds": p, "gold": g, "precision": tp_p / p if p else None, "recall": tp_g / g if g else None}


def detection(runs: Path) -> list[tuple]:
    out = []
    # Method A family on the diagrams vs the judge on the diagrams (class-level matching)
    by_det = defaultdict(list)
    for jd in sorted((runs / "judge_diagrams").glob("*.json")):
        proj = jd.stem
        gold = [(i["smell"], {("", i["location"].split("|")[0].strip().split(".")[0])})
                for i in json.loads(jd.read_text())["instances"]]
        dets = {}
        if (runs / "dad" / f"{proj}.json").exists():
            dets["A: fine-tuned SLM"] = json.loads((runs / "dad" / f"{proj}.json").read_text())
        for w in sorted(p.parent.parent.name for p in runs.glob(f"*/{proj}/llm_dad.json")):
            dets[f"writer as detector ({w})"] = json.loads((runs / w / proj / "llm_dad.json").read_text())
        for name, det in dets.items():
            preds = [(A_TO_ID.get(x["smell"]), {("", x["class"])}) for k in ("design", "code") for x in det[k]["items"]]
            by_det[name].append(prf(preds, gold))
    for name, res in by_det.items():
        out.append(("diagram", name, pool(res)))
    # code-level detectors vs the judge on the same code (function-level matching)
    by_det = defaultdict(list)
    for rj in sorted(runs.glob("*/*/r*/*/run.json")):
        r = json.loads(rj.read_text())
        if "findings" not in r:
            continue
        src = rj.parent.parent / r["source"] / "score.json"
        if not src.exists() or "judge" not in json.loads(src.read_text()):
            continue
        gold = [(i["smell"], names_of(i["location"])) for i in json.loads(src.read_text())["judge"]["instances"]
                if i["smell"] not in A_TO_ID.values() or i["smell"] in ("long_method", "long_parameter_list",
                                                                        "primitive_obsession", "magic_numbers")]
        preds = [(f["smell"].replace(" ", "_"), names_of(f"{f['file']}::{f['target']}")) for f in r["findings"]
                 if not str(f["smell"]).startswith("design advisory")]
        label = {"B": "B: rules + gates + 7b judge", "AB": "B: rules + gates + 7b judge",
                 "llm_review": f"writer as reviewer ({r['writer']})", "rules_repair": "rules + gates, no SLM"}.get(r["condition"])
        if label:
            by_det[label].append(prf(preds, gold))
    for name, res in by_det.items():
        out.append(("code", name, pool(res)))
    return out


def judge_consistency(runs: Path) -> str:
    pairs = []
    for sj in runs.glob("*/*/r*/*/score.json"):
        s = json.loads(sj.read_text())
        if "judge" in s and "judge_repeat" in s:
            a = {(i["smell"], frozenset(names_of(i["location"]))) for i in s["judge"]["instances"]}
            b = {(i["smell"], frozenset(names_of(i["location"]))) for i in s["judge_repeat"]["instances"]}
            pairs.append((len(a), len(b), len(a & b) / len(a | b) if a | b else 1.0))
    if not pairs:
        return "No re-judged codebases yet."
    return (f"{len(pairs)} codebases judged twice: mean instance count {mean([p[0] for p in pairs]):.1f} vs "
            f"{mean([p[1] for p in pairs]):.1f}; mean exact-instance overlap (Jaccard) {mean([p[2] for p in pairs]):.2f}.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", default="runs")
    runs = BENCH / ap.parse_args().runs_dir
    cfg = yaml.safe_load((BENCH / "config.yaml").read_text())
    groups = {p["name"]: p["group"] for p in cfg["projects"] + cfg["pilot_projects"]}
    rows = load_rows(runs, groups)
    writers = sorted({r["writer"] for r in rows})
    conds = [c for c in ["baseline", "nudge", "A", "llm_dad", "rules_dad", "B", "llm_review", "rules_repair",
                         "AB", "ABi"] if any(r["condition"] == c for r in rows)]
    md = [f"# Benchmark analysis ({runs.name})", "",
          f"{len(rows)} scored conditions; writers: {', '.join(writers)}; "
          f"projects: {len({r['project'] for r in rows})}; repeats: {sorted({r['repeat'] for r in rows})}.", ""]

    md += ["## 1. Means per condition (all writers and projects)", "",
           "| condition | n | " + " | ".join(OUTCOMES.values()) + " | LLM tokens | SLM s | SLM energy J |",
           "|" + "---|" * (len(OUTCOMES) + 5)]
    for c in conds:
        rs = [r for r in rows if r["condition"] == c]
        md.append(f"| {c} | {len(rs)} | " + " | ".join(fmt(mean([num(r.get(k)) for r in rs])) for k in OUTCOMES)
                  + f" | {fmt(mean([r['llm_tokens'] for r in rs]), 0)} | {fmt(mean([r['slm_s'] for r in rs]), 1)}"
                  + f" | {fmt(mean([r['slm_energy_j'] for r in rs]), 0)} |")

    for title, key, values in (("writer", "writer", writers), ("project group", "group", ["spec_smells", "clean_spec"])):
        md += ["", f"### Judge smells (medium+high) by {title}", "", "| condition | " + " | ".join(values) + " |",
               "|" + "---|" * (len(values) + 1)]
        for c in conds:
            md.append(f"| {c} | " + " | ".join(fmt(mean([num(r.get("judge_medium_high")) for r in rows
                                                            if r["condition"] == c and r[key] == v])) for v in values) + " |")

    md += ["", "## 2. Paired comparisons (treatment − control; negative = fewer smells)", "",
           "Bootstrap 95% CI over projects; repeats and writers averaged within a project first.", "",
           "| question | pair | judge smells (med+high) | PyExamine code | tests | projects |", "|---|---|---|---|---|---|"]
    for a, b, q in PAIRS:
        cells = []
        for col in ("judge_medium_high", "pyx_Code", "test_pass_rate"):
            m, lo, hi, _ = paired(rows, a, b, col)
            cells.append(f"{fmt(m)} [{fmt(lo)}, {fmt(hi)}]")
        md.append(f"| {q} | {a} − {b} | " + " | ".join(cells) + f" | {paired(rows, a, b, 'judge_medium_high')[3]} |")
    for w in writers:
        md += ["", f"### Paired, writer = {w} (judge smells medium+high)", "", "| pair | diff [95% CI] | projects |", "|---|---|---|"]
        for a, b, _ in PAIRS:
            m, lo, hi, n = paired(rows, a, b, "judge_medium_high", writer=w)
            md.append(f"| {a} − {b} | {fmt(m)} [{fmt(lo)}, {fmt(hi)}] | {n} |")

    md += ["", "## 3. Detection quality against the Sonnet judge", "",
           "Matching: same smell id and same class (diagrams) or same function/method (code). The judge is a "
           "reference, not ground truth.", "", "| level | detector | findings | judge instances | precision | recall |",
           "|---|---|---|---|---|---|"]
    for level, name, r in detection(runs):
        md.append(f"| {level} | {name} | {r['preds']} | {r['gold']} | {fmt(r['precision'])} | {fmt(r['recall'])} |")

    md += ["", "## 4. Judge consistency", "", judge_consistency(runs), "", "## 5. Rules vs judge (Pearson r over conditions)", ""]
    for b_col, j_col in (("b_long_parameter_list", "judge_long_parameter_list"), ("b_long_method", "judge_long_method"),
                         ("b_magic_numbers", "judge_magic_numbers"), ("b_duplicated_logic", "judge_duplicated_logic"),
                         ("a_god_classes", "judge_god_class"), ("a_classes_in_cycles", "judge_cyclic_dependency")):
        xy = [(num(r.get(b_col)), num(r.get(j_col))) for r in rows]
        xy = [(x, y) for x, y in xy if x is not None and y is not None]
        try:
            md.append(f"- {b_col} vs {j_col}: r = {st.correlation([x for x, _ in xy], [y for _, y in xy]):.2f} (n={len(xy)})")
        except (st.StatisticsError, ValueError):
            md.append(f"- {b_col} vs {j_col}: not enough variation")
    (runs / "analysis.md").write_text("\n".join(md) + "\n")
    print(f"wrote {runs / 'analysis.md'}")


if __name__ == "__main__":
    main()
