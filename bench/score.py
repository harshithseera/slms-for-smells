"""Score every finished condition of a benchmark run. Resumable: writes score.json next to run.json.

  python bench/score.py [--runs-dir runs] [--jobs 4] [--no-judge] [--rejudge-frac 0.1] [--force]

Per condition (only the generated files are scored, never the scaffold):
  tests     hidden unit tests (Method B's runner); pass rate over the reference test count
  pyexamine independent smell detector (code-quality-analyzer), counts by type and name
  rules_a   Method A's AST metrics + diagram coverage (dad_pipeline.ipynb cell 18), all files joined
  rules_b   Method B's rules + gates (no SLM), candidates by smell
  judge     Claude Sonnet, blind to the condition: smell instances from one rubric covering both methods
A deterministic sample (--rejudge-frac) is judged twice to measure the judge's own consistency.
Also judges each project's class diagram once (reference for detection quality of the DAD detectors).
Then writes runs/scores.csv (one row per condition).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run as R
import dad

JUDGE_MODEL = "gemini-4-hydrogen"
_NIM_LOCK = threading.Lock()
_NIM_LIMITER = R.Limiter(5.0)  # ~12 RPM to stay safely under MiniMax upstream 429s
_VERTEX_LIMITER = R.Limiter(0.2)
_NIM_CLIENT = None
_VERTEX_CLIENT = None


def _nim_client():
    global _NIM_CLIENT
    if _NIM_CLIENT is None:
        from openai import OpenAI
        key = os.environ.get("NVIDIA_API_KEY") or os.environ.get("NVIDIA_NIM_KEY")
        if not key:
            raise RuntimeError("Missing NVIDIA_API_KEY / NVIDIA_NIM_KEY in environment")
        _NIM_CLIENT = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=key, timeout=180, max_retries=0)
    return _NIM_CLIENT


def _vertex_client():
    global _VERTEX_CLIENT
    if _VERTEX_CLIENT is None:
        from google import genai
        _VERTEX_CLIENT = genai.Client()
    return _VERTEX_CLIENT

SMELLS = {  # one rubric for both methods: Method A's 6 design + the union of both methods' code smells
    "god_class": "A class that centralises too much: many responsibilities, many methods, and depends on many other classes.",
    "cyclic_dependency": "Classes or modules that depend on each other directly or through a chain, forming a cycle.",
    "hub_like_modularization": "A class with many incoming and many outgoing dependencies at once.",
    "deep_hierarchy": "An inheritance chain so deep (4+ levels) that behaviour is hard to follow.",
    "wide_hierarchy": "A base class with an excessive number (8+) of direct subclasses.",
    "data_class": "A class with many fields and no behaviour of its own; other classes do its work.",
    "long_method": "A function or method that does too much and is too long to understand at a glance.",
    "long_parameter_list": "A function or method with too many parameters (typically 6 or more, excluding self).",
    "primitive_obsession": "Domain concepts (money, email, phone, currency, ranges, ids) kept as raw primitives, with their validation or formatting repeated around the code.",
    "magic_numbers": "Unnamed numeric literals that encode business rules or thresholds inside logic.",
    "duplicated_logic": "The same computation or logic written more than once, in one file or across files.",
    "data_clumps": "The same group of 3+ parameters or fields that keeps travelling together through several functions.",
    "message_chains": "Code that navigates a chain of objects (a.b.c.d) to reach data, depending on the structure in between.",
    "flag_argument": "A boolean parameter that switches a function between two different behaviours.",
}

JUDGE_PROMPT = """You are an expert reviewer of Python code quality. Identify the code smells in the project below.

Smells to look for (use exactly these ids):
{defs}

Rules:
- Report every real instance you find; do not report anything that is merely acceptable style.
- One instance per smell per location. For duplicated_logic, data_clumps and cyclic_dependency, report the group
  once and list every member in "location", separated by " | ".
- "location" uses file::Class, file::Class.method or file::function.
- severity: low (minor), medium (worth fixing), high (clearly harms maintainability).

Reply with ONLY this JSON, no prose and no code fences:
{{"instances": [{{"smell": "<id>", "location": "<file::name>", "severity": "low|medium|high", "evidence": "<one sentence>"}}]}}

=== PROJECT FILES ===
{files}
"""

DIAGRAM_PROMPT = """You are an expert software designer. Identify the design smells and the design-level code smell
risks in this UML class diagram (Mermaid), which is the design a program will be written from.

Smells to look for (use exactly these ids):
{defs}

Report only what the diagram itself shows (classes, members, signatures and relationships).
"location" is the class (Class) or member (Class.member); for a cycle list every class, separated by " | ".
Reply with ONLY this JSON, no prose and no code fences:
{{"instances": [{{"smell": "<id>", "location": "<Class or Class.member>", "severity": "low|medium|high", "evidence": "<one sentence>"}}]}}

=== DIAGRAM ===
{diagram}
"""

DIAGRAM_SMELLS = ["god_class", "cyclic_dependency", "hub_like_modularization", "deep_hierarchy", "wide_hierarchy",
                  "data_class", "long_method", "long_parameter_list", "primitive_obsession", "magic_numbers"]


def parse_instances(text: str):
    """The reply's last {"instances": ...} object (the judge occasionally restates its answer)."""
    for start in reversed([m.start() for m in re.finditer(r'\{\s*"instances"', text)]):
        obj = dad.smell_rules.extract_obj(text[start:])
        if isinstance(obj, dict) and isinstance(obj.get("instances"), list):
            return obj
    return dad.smell_rules.extract_obj(text)


def judge_call(prompt: str, provider: str = "vertex", model: str = JUDGE_MODEL, tries: int = 5) -> dict:
    """One judgement through Vertex AI (Gemini) or NVIDIA NIM."""
    for attempt in range(tries):
        try:
            if provider == "vertex":
                return _vertex_judge_once(prompt, model)
            return _nim_judge_once(prompt, model)
        except Exception as e:
            if attempt == tries - 1:
                raise
            import time
            is_429 = "429" in str(e) or "RateLimit" in type(e).__name__ or "RESOURCE_EXHAUSTED" in str(e)
            time.sleep((20 * (attempt + 1)) if is_429 else (5 * (attempt + 1)))


def _vertex_judge_once(prompt: str, model: str) -> dict:
    from google.genai import types
    with _NIM_LOCK:
        _VERTEX_LIMITER.wait()
    r = _vertex_client().models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.0,
            max_output_tokens=16384,
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        ),
    )
    txt = r.text or ""
    obj = parse_instances(txt)
    if not isinstance(obj, dict) or not isinstance(obj.get("instances"), list):
        raise ValueError(f"judge reply is not the expected JSON: {txt[:300]}")
    obj["instances"] = [i for i in obj["instances"] if isinstance(i, dict) and i.get("smell") in SMELLS]
    u = getattr(r, "usage_metadata", None)
    obj["tokens_in"] = getattr(u, "prompt_token_count", None) if u else None
    obj["tokens_out"] = getattr(u, "candidates_token_count", None) if u else None
    obj["model"] = model
    return obj


def _nim_judge_once(prompt: str, model: str = JUDGE_MODEL) -> dict:
    with _NIM_LOCK:
        _NIM_LIMITER.wait()
    r = _nim_client().chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=4096,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    txt = r.choices[0].message.content or ""
    obj = parse_instances(txt)
    if not isinstance(obj, dict) or not isinstance(obj.get("instances"), list):
        raise ValueError(f"judge reply is not the expected JSON: {txt[:300]}")
    obj["instances"] = [i for i in obj["instances"] if isinstance(i, dict) and i.get("smell") in SMELLS]
    obj["cost_usd"] = 0.0
    obj["model"] = model
    return obj


def counts(instances: list[dict]) -> dict:
    out = {f"judge_{s}": 0 for s in SMELLS}
    for i in instances:
        out[f"judge_{i['smell']}"] += 1
    out["judge_total"] = len(instances)
    out["judge_medium_high"] = sum(i.get("severity") in ("medium", "high") for i in instances)
    return out


def pyexamine(code_dir: Path, files: list[str]) -> dict | None:
    """PyExamine (code-quality-analyzer 0.2.3, CSV report) on the generated files only."""
    exe = shutil.which("analyze_code_quality") or str(Path(sys.executable).with_name("analyze_code_quality"))
    if not Path(exe).exists():
        return None
    work = code_dir.parent / "pyexamine_src"
    if work.exists():
        shutil.rmtree(work)
    for f in files:
        (work / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(code_dir / f, work / f)
    report = work / "report.csv"
    subprocess.run([exe, str(work), "--output", str(report)], capture_output=True, text=True, timeout=600, cwd=work)
    rows = list(csv.DictReader(report.open())) if report.exists() else None
    shutil.rmtree(work)
    if rows is None:
        return {"error": "no report"}
    by: dict = {}
    for r in rows:
        k = f"pyx_{r['Type']}_{r['Name']}".replace(" ", "_")
        by[k] = by.get(k, 0) + 1
    return {"pyx_total": len(rows), **{f"pyx_{t}": sum(r["Type"] == t for r in rows)
            for t in ("Code", "Architectural", "Structural")}, "by_name": by}


def sampled(key: str, frac: float) -> bool:
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < frac


def score_condition(cond_dir: Path, project, bcfg: dict, args) -> None:
    out = cond_dir / "score.json"
    sc = json.loads(out.read_text()) if out.exists() and not args.force else {}
    code_dir = cond_dir / "code"
    files = {f: (code_dir / f).read_text() for f in project.source_files() if (code_dir / f).exists()}
    joined = "\n\n".join(files.values())
    if not args.judge_only:
        if "tests" not in sc:
            t = R.tests_runner.evaluate_tests(project, code_dir, bcfg)
            sc["tests"] = {k: t.get(k) for k in ("tests", "passed", "failures", "errors", "reference_tests", "pass_rate")}
        if "rules_a" not in sc:
            m, _ = dad._load_notebook()["ast_and_coverage_metrics"](joined, dad.smell_rules.parse(dad.diagram_of(project.uml_class)))
            sc["rules_a"] = m
            sc["loc"] = sum(len([l for l in c.splitlines() if l.strip()]) for c in files.values())
        if "rules_b" not in sc:
            res = R.scan(bcfg, code_dir, use_slm=False, include=list(files))
            ids = bcfg["in_loop"]["judges"] + bcfg["in_loop"]["static_only_smells"]
            sc["rules_b"] = {s: res["by_smell"].get(s, {}).get("candidates", 0) for s in ids}
        if sc.get("pyexamine") is None:
            sc["pyexamine"] = pyexamine(code_dir, list(files))
    if not args.no_judge:
        prompt = JUDGE_PROMPT.format(defs="\n".join(f"- {k}: {v}" for k, v in SMELLS.items()),
                                     files="\n\n".join(f"### {f}\n```python\n{c}\n```" for f, c in files.items()))
        jkey = args.judge_key
        rkey = f"{jkey}_repeat"
        if jkey not in sc:
            sc[jkey] = judge_call(prompt, provider=args.judge_provider, model=args.judge_model)
        if rkey not in sc and sampled(str(cond_dir), args.rejudge_frac):
            sc[rkey] = judge_call(prompt, provider=args.judge_provider, model=args.judge_model)
    R.write_json(out, sc)


def judge_diagram(project, runs: Path, provider: str = "vertex", model: str = JUDGE_MODEL, suffix: str = "") -> None:
    out = runs / "judge_diagrams" / f"{project.name}{suffix}.json"
    if not out.exists():
        defs = "\n".join(f"- {k}: {SMELLS[k]}" for k in DIAGRAM_SMELLS)
        R.write_json(out, judge_call(DIAGRAM_PROMPT.format(defs=defs, diagram=dad.diagram_of(project.uml_class)),
                                     provider=provider, model=model))


def flatten(runs: Path) -> int:
    rows = []
    for rj in sorted(runs.glob("*/*/r*/*/run.json")):
        sj = rj.with_name("score.json")
        if not sj.exists():
            continue
        r, s = json.loads(rj.read_text()), json.loads(sj.read_text())
        row = {k: r[k] for k in ("writer", "model", "project", "repeat", "condition")}
        row.update({f"llm_{k}": v for k, v in (r.get("llm") or {}).items()})
        for k in ("review", "slm", "detect"):
            row.update({f"{k}_{kk}": vv for kk, vv in (r.get(k) or {}).items() if not isinstance(vv, (dict, list))})
        row.update(findings_sent=r.get("findings_sent"), files_reverted=r.get("files_reverted"), loc=s.get("loc"))
        row.update({f"test_{k}": v for k, v in s["tests"].items()})
        row.update({f"a_{k}": v for k, v in s["rules_a"].items() if not isinstance(v, (dict, list))})
        row.update({f"b_{k}": v for k, v in s["rules_b"].items()})
        if s.get("pyexamine"):
            row.update({k: v for k, v in s["pyexamine"].items() if k.startswith("pyx_")})
        if s.get("judge"):
            row.update(counts(s["judge"]["instances"]))
        rows.append(row)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (runs / "scores.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--judge-only", action="store_true")
    ap.add_argument("--judge-provider", choices=["vertex", "nim"], default="vertex")
    ap.add_argument("--judge-model", default=JUDGE_MODEL)
    ap.add_argument("--judge-key", default="judge_hydrogen")
    ap.add_argument("--claude-first", action="store_true")
    ap.add_argument("--rejudge-frac", type=float, default=0.1)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    runs = R.BENCH / args.runs_dir
    cfg = R.yaml.safe_load((R.BENCH / "config.yaml").read_text())
    dirs = {p["name"]: p["dir"] for p in cfg["projects"] + cfg["pilot_projects"]}
    found = sorted(runs.glob("*/*/r*/*/run.json"))
    projects = {n: R.load_project(R.BENCH / dirs[n], n) for n in {rj.parent.parent.parent.name for rj in found}}
    bcfg = R.load_config(None)
    todo = [(rj.parent, projects[rj.parent.parent.parent.name]) for rj in found]
    if args.claude_first:
        def _is_claude(d: Path) -> int:
            sj = d / "score.json"
            if not sj.exists():
                return 1
            m = (json.loads(sj.read_text()).get("judge") or {}).get("model", "")
            return 0 if "claude" in m.lower() else 1
        todo.sort(key=lambda item: _is_claude(item[0]))
    if not args.no_judge:
        names = {p.name for _, p in todo}
        suffix = f".{args.judge_key}" if args.judge_key != "judge" else ""
        with ThreadPoolExecutor(args.jobs) as ex:
            list(ex.map(lambda n: judge_diagram(projects[n], runs, args.judge_provider, args.judge_model, suffix), sorted(names)))

    def one(item):
        d, p = item
        try:
            score_condition(d, p, bcfg, args)
        except Exception as e:
            R.log(f"SCORE FAIL {d.relative_to(runs)}: {type(e).__name__}: {str(e)[:300]}")

    with ThreadPoolExecutor(args.jobs) as ex:
        list(ex.map(one, todo))
    if not args.judge_only:
        R.log(f"scored; {flatten(runs)} rows in {runs / 'scores.csv'}")


if __name__ == "__main__":
    sys.exit(main())
