"""Method-specific (mechanism) metrics, measured on the shared benchmark runs. Run from bench/: python mechanism.py

Method A
  detection  each DAD detector (fine-tuned SLM, writer LLM, rules) against the smells planted in the 5 spec_smells
             diagrams (bench_meta.json). Rules are the labeller, so they are the ceiling, not a competitor.
  uptake     share of a condition's DAD items that still hold in its generated code (dad.unresolved), next to the
             same DAD checked against baseline code from the same writer/project/repeat (what persists without it).
Method B
  filter     per smell: gate candidates in baseline code -> confirmed by the 7B judge (scan_slm.json).
  resolution share of sent findings that were static candidates in baseline code and are no longer flagged at the
             same file+target after repair (static rescan, no SLM). A renamed target counts as resolved.
  reverted   files reverted by the parse/import guard.
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import yaml

BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCH.parent / "method_b" / "src"))
import dad  # noqa: E402
from smells.config import load_config  # noqa: E402
from smells.core.design_parser import load_project  # noqa: E402
from smells.eval.scan import collect_files, scan  # noqa: E402

RUNS = BENCH / "runs"
cfg = yaml.safe_load((BENCH / "config.yaml").read_text())
projects = {p["name"]: (load_project(BENCH / p["dir"], p["name"]), p["group"]) for p in cfg["projects"]}
WRITERS, REPEATS = list(cfg["writers"]), range(1, cfg["repeats"] + 1)
mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
key = lambda f: (f["smell"].replace(" ", "_"), f["file"], f["target"])


def detectors(name, writer):
    diagram = dad.diagram_of(projects[name][0].uml_class)
    return diagram, {"A": json.loads((RUNS / "dad" / f"{name}.json").read_text()),
                     "llm_dad": json.loads((RUNS / writer / name / "llm_dad.json").read_text()),
                     "rules_dad": dad.detect_rules(diagram)}


def method_a():
    print("== Method A: detection of planted smells (5 spec_smells diagrams)")
    det = collections.defaultdict(lambda: [0, 0, 0])  # tp, fp, fn
    clean_flags = collections.defaultdict(list)
    for name, (_, group) in projects.items():
        for w in WRITERS:
            _, ds = detectors(name, w)
            for c, d in ds.items():
                if c != "llm_dad" and w != WRITERS[0]:
                    continue  # SLM and rules detections do not depend on the writer
                found = {(i["smell"], i["class"]) for k in dad.KINDS for i in d[k]["items"]}
                if group == "clean_spec":
                    clean_flags[c].append(len(found))
                    continue
                gold = {(p["smell"], p["class"]) for p in json.loads((projects[name][0].root / "bench_meta.json").read_text())["planted"]}
                t = det[c]
                t[0] += len(found & gold); t[1] += len(found - gold); t[2] += len(gold - found)
    for c, (tp, fp, fn) in det.items():
        print(f"  {c:10s} TP {tp:3d} FP {fp:3d} FN {fn:3d}  P {tp / max(tp + fp, 1):.2f}  R {tp / max(tp + fn, 1):.2f}"
              f"  | flags per clean_spec diagram {mean(clean_flags[c]):.1f}")

    print("== Method A: advisory uptake (share of DAD items still present in the code)")
    for c in ("A", "llm_dad", "rules_dad"):
        own, base, n = [], [], 0
        for name in projects:
            for w in WRITERS:
                diagram, ds = detectors(name, w)
                total = sum(len(ds[c][k]["items"]) for k in dad.KINDS)
                if not total:
                    continue
                for r in REPEATS:
                    d = RUNS / w / name / f"r{r}"
                    own.append(len(dad.unresolved(ds[c], collect_files(d / c / "code"), diagram)) / total)
                    base.append(len(dad.unresolved(ds[c], collect_files(d / "baseline" / "code"), diagram)) / total)
                    n += 1
        print(f"  {c:10s} still present: with DAD {mean(own):.2f}  in baseline code {mean(base):.2f}  (n={n} runs)")


def method_b():
    bcfg = load_config(None)
    print("== Method B: judge filter on baseline code (gate candidates -> confirmed)")
    by = collections.defaultdict(lambda: [0, 0])
    for name in projects:
        for w in WRITERS:
            for r in REPEATS:
                s = json.loads((RUNS / w / name / f"r{r}" / "baseline" / "scan_slm.json").read_text())
                for smell, v in s["by_smell"].items():
                    by[smell][0] += v["candidates"]; by[smell][1] += v["candidates"] if v.get("confirmed") is None else v["confirmed"]  # rule-decided: no judge
    for smell, (cand, conf) in sorted(by.items()):
        print(f"  {smell:22s} {cand:4d} -> {conf:4d}  ({conf / cand:.0%} kept)")
    tc, tk = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
    print(f"  {'all':22s} {tc:4d} -> {tk:4d}  ({tk / tc:.0%} kept)")

    print("== Method B: finding resolution after one repair round (static rescan)")
    for c in ("B", "llm_review", "rules_repair"):
        sent = resolved = static_sent = reverted = edited = 0
        for name in projects:
            for w in WRITERS:
                for r in REPEATS:
                    d = RUNS / w / name / f"r{r}"
                    run = json.loads((d / c / "run.json").read_text())
                    before = {key(p) for p in json.loads((d / "baseline" / "scan_rules.json").read_text())["predictions"]}
                    after = {key(p) for p in scan(bcfg, d / c / "code", use_slm=False)["predictions"]}
                    fs = {key(f) for f in run["findings"]}
                    sent += len(fs)
                    static_sent += len(fs & before)
                    resolved += len((fs & before) - after)
                    reverted += run["files_reverted"]; edited += len(run["edits"])
        print(f"  {c:12s} findings sent {sent:4d}, of which static candidates {static_sent:4d}, resolved "
              f"{resolved / max(static_sent, 1):.0%}; files reverted {reverted}/{edited}")


if __name__ == "__main__":
    method_a()
    method_b()
