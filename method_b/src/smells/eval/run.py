"""CLI: `smells run|compare|detect|reference`."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from smells.core.design_parser import list_projects, load_project
from smells.config import load_config, resolve_path

MODES = ("baseline", "in_loop", "in_loop_static")  # baseline = single pass, the reference for in-loop


def _run_mode(mode: str, project, cfg: dict, out: Path, run_tests: bool, **ids) -> Path:
    if mode == "baseline":
        from smells.generation.baseline import run

        return run(project, cfg, out, run_tests=run_tests, **ids)
    from smells.generation.in_loop import run

    return run(project, cfg, out, run_tests=run_tests, use_slm=mode == "in_loop", **ids)


def _run_line(s: dict) -> str:
    t, q = s.get("tests") or {}, s.get("quality") or {}
    errors = "".join(f" {k}_error={v['error']!r}" for k, v in (("tests", t), ("quality", q)) if "error" in v)
    return (f"  -> {s['run_id']}: status={s['status']} pass_rate={t.get('pass_rate')} "
            f"pylint_smells={q.get('pylint_smells')} density/kloc={q.get('smell_density_per_kloc')} "
            f"gen_s={s['generation_s']}{errors}")


def cmd_run(a) -> None:
    from smells.generation import runset
    from smells.generation.driver import rescore

    cfg = load_config(a.config)
    projects_dir = resolve_path(cfg, "projects")
    names = list_projects(projects_dir) if a.project == ["all"] else a.project
    projects = {n: load_project(projects_dir, n) for n in dict.fromkeys(names)}
    modes = list(dict.fromkeys(a.mode))
    out = Path(a.out) if a.out else resolve_path(cfg, "runs")
    if a.set is not None:
        try:
            out = runset.open_run_set(out, a.set, cfg, list(projects.values()))
        except (runset.RunSetMismatch, ValueError) as e:
            raise SystemExit(str(e))
    for rep, name, mode in runset.schedule(list(projects), modes, a.repeats):
        ids = {}
        if a.set:
            rid = runset.run_id(name, mode, rep)
            ids = {"run_id": rid, "tags": {"set": a.set, "repeat": rep}}
            old = runset.read_summary(out / rid)
            if runset.is_complete(old):
                if not a.no_tests and runset.needs_scoring(old):
                    print(f"[score again] {rid}", flush=True)
                    print(_run_line(rescore(out / rid, projects[name], cfg)), flush=True)
                else:
                    print(f"[done already] {rid}", flush=True)
                continue
            if (out / rid).exists():
                print(f"[retry] {rid}: unfinished attempt kept in {runset.archive_attempt(out / rid)}", flush=True)
        print(f"[{mode}] {name} (repeat {rep}) ...", flush=True)
        code_dir = _run_mode(mode, projects[name], cfg, out, not a.no_tests, **ids)
        s = runset.read_summary(code_dir.parent)
        print(_run_line(s), flush=True)
        if not runset.is_complete(s):
            hint = {"quota": "API rate limit or quota reached. Run the same command again later",
                    "infrastructure": "Network or server problem. Run the same command again once it is fixed",
                    }.get(s["outcome"], "This is a pipeline or config problem, not a model result. Fix it first")
            resume = " (finished runs will be skipped)" if a.set else " (use --set to make runs resumable)"
            raise SystemExit(f"Stopped: {s['status']}\n{hint}{resume}.")


def load_summaries(runs_dir: Path) -> list[dict]:
    """Summaries of single runs and of runs in sets. Archived attempts are left out."""
    from smells.generation.runset import FAILED_DIR

    runs_dir = Path(runs_dir)
    paths = [*runs_dir.glob("*/summary.json"), *runs_dir.glob("*/*/summary.json")]
    return [json.loads(p.read_text()) for p in sorted(paths)
            if not {FAILED_DIR, "generated"} & set(p.relative_to(runs_dir).parts)]


def cmd_compare(a) -> None:
    found = load_summaries(Path(a.runs_dir))
    # summaries written before outcomes were recorded have only a status
    rows = [s for s in found if s.get("outcome", "complete" if s["status"] == "ok" else None) == "complete"
            and "error" not in s.get("quality", {"error": 1})]
    if len(rows) < len(found):
        print(f"left out {len(found) - len(rows)} unfinished or unscored runs", file=sys.stderr)
    cols = ["project", "mode", "status", "pass", "tests", "loc", "code/kloc", "MI", "cycles", "dups",
            "fix_rnds", "oscill", "llm_tok", "slm_calls", "gen_s"]
    table = []
    for s in rows:
        t, q, il = s.get("tests", {}), s["quality"], s.get("in_loop", {})
        table.append([
            s["project"], s.get("mode", s.get("mode")), s["status"][:10], t.get("pass_rate"), f"{t.get('passed')}/{t.get('reference_tests')}",
            q["loc"], q.get("code_smell_density_per_kloc"),
            q["maintainability_index_mean"],
            q["import_cycles"], q["duplicate_pairs"], il.get("fix_rounds", "-"), il.get("oscillations", "-"),
            s["llm_tokens_in"] + s["llm_tokens_out"], s["slm_calls"], s["generation_s"],
        ])
    if a.markdown:
        print("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols))
        for r in table:
            print("| " + " | ".join(str(x) for x in r) + " |")
    else:
        w = [max(len(str(x)) for x in [c, *(r[i] for r in table)]) for i, c in enumerate(cols)]
        print("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
        for r in table:
            print("  ".join(str(x).ljust(w[i]) for i, x in enumerate(r)))


def cmd_detect(a) -> None:
    from smells.eval.detection import run_detection

    cfg = load_config(a.config)
    res = run_detection(cfg, use_slm=not a.static_only, out=Path(a.out) if a.out else None)
    print(json.dumps(res["metrics"], indent=2))


def cmd_reference(a) -> None:
    """Run hidden tests on the reference implementations (sanity check of the test env)."""
    from smells.eval.tests_runner import run_tests

    cfg = load_config(a.config)
    projects_dir = resolve_path(cfg, "projects")
    for name in a.project:
        p = load_project(projects_dir, name)
        r = run_tests(p, p.root, cfg)
        print(f"{name}: {r['passed']}/{r['tests']} passed (rc={r['returncode']})")


def check_models(cfg: dict, get=None) -> bool:
    """One tiny request per model: endpoint, key, model name, tool calling, JSON mode."""
    from smells.core.codegen import WRITE_FILE_TOOL
    from smells.core.models import get_model

    get = get or get_model
    ok = True
    probes = {
        "codegen": dict(messages=[{"role": "user", "content": "Call write_file with path 'a.py' and content 'x = 1'."}],
                        tools=[WRITE_FILE_TOOL] if cfg["models"]["codegen"].get("use_tools", True) else None),
        "judge_code": dict(messages=[{"role": "user", "content": 'Reply with the JSON {"findings": []} and nothing else.'}],
                           json_mode=cfg["models"]["judge_code"].get("json_mode", True)),
    }
    for role, kw in probes.items():
        name = cfg["models"][role].get("model")
        try:
            r = get(cfg, role).chat(**kw)
        except Exception as e:  # noqa: BLE001 - report any failure
            print(f"FAIL {role} ({name}): {type(e).__name__}: {str(e)[:300]}")
            ok = False
            continue
        if role == "codegen" and kw["tools"]:
            good = any(c.name == "write_file" for c in r.tool_calls)
            note = "tool call ok" if good else "no write_file tool call (set use_tools: false to use fenced code)"
        elif role == "judge_code":
            from smells.core.judges.judges import _load_json  # same extraction as the real parser
            try:
                good = isinstance(_load_json(r.text).get("findings"), list)
            except (ValueError, AttributeError):
                good = False
            note = "valid JSON" if good else f"invalid JSON: {r.text[:120]!r}"
        else:
            good, note = bool(r.text), "text ok"
        ok &= good
        print(f"{'ok  ' if good else 'WARN'} {role} ({r.model or name}): {note}, {r.latency_s:.1f}s, "
              f"{r.tokens_in}+{r.tokens_out} tokens")
    ok &= _check_judge_context(cfg, get)
    return ok


def _check_judge_context(cfg: dict, get) -> bool:
    """Judge prompts are ~2-4k tokens. Ollama silently drops the START of a prompt that
    exceeds its context window, i.e. the skill rules. Detect that from the token count."""
    from smells.core.skills import skill_for

    filler = "\n".join(f"    def m{i}(self, x):\n        return self.v{i} + x" for i in range(400))  # ~8.4k Qwen tokens in all: over an 8192 window, under 16384
    prompt = (skill_for("duplicated_logic").prompt_text() + "\n\n## Your task\nCode:\n```python\nclass Big:\n"
              + filler + '\n```\nReply {"findings": []}.')
    expected = len(prompt) // 4  # rough chars-per-token estimate
    try:
        r = get(cfg, "judge_code").chat([{"role": "user", "content": prompt}],
                                        json_mode=cfg["models"]["judge_code"].get("json_mode", True))
    except Exception as e:  # noqa: BLE001
        print(f"FAIL judge context probe: {type(e).__name__}: {str(e)[:200]}")
        return False
    if not r.tokens_in:
        print("WARN judge context: server reported no token usage; cannot detect truncation")
        return True
    if r.tokens_in < 0.75 * expected:
        print(f"FAIL judge context: ~{expected} prompt tokens sent, {r.tokens_in} processed -> prompts are "
              "truncated. Raise the context window (Ollama: OLLAMA_CONTEXT_LENGTH=16384 when starting the server).")
        return False
    print(f"ok   judge context: {r.tokens_in} prompt tokens processed (~{expected} sent), no truncation")
    return True


def _with_temperature(cfg: dict, role: str, t: float | None) -> dict:
    if t is not None:
        cfg["models"][role]["temperature"] = t
    return cfg


def cmd_scan(a) -> None:
    from smells.eval.scan import format_report, scan

    res = scan(_with_temperature(load_config(a.config), "judge_code", a.temperature), Path(a.path), Path(a.labels) if a.labels else None,
               use_slm=not a.static_only, out=Path(a.out) if a.out else None, include=a.include,
               max_per_smell=a.max_per_smell, seed=a.seed, review_csv=Path(a.review_csv) if a.review_csv else None)
    print(format_report(res))
    if a.out:
        print(f"\nfull results: {a.out}")
    if a.review_csv:
        print(f"review sheet: {a.review_csv}")


def cmd_repair(a) -> None:
    import shlex

    from smells.eval.repair import format_repair, repair

    res = repair(_with_temperature(load_config(a.config), "codegen", a.temperature), Path(a.path), Path(a.scan), a.condition, Path(a.out), a.python,
                 shlex.split(a.test_args), include=a.include, labels=Path(a.labels) if a.labels else None,
                 recheck=a.recheck)
    print(format_repair(res))
    print(f"\nfull results: {Path(a.out) / 'repair.json'}")


def cmd_attribute(a) -> None:
    import shlex

    from smells.eval.repair import attribute

    r = attribute(Path(a.run_dir), Path(a.path), a.python, shlex.split(a.test_args))
    print(f"{r['files_safe']}/{len(r['files'])} repaired files break no tests on their own")
    for x in r["files"]:
        if x["broken"]:
            print(f"  {x['file']}: breaks {x['broken']} tests{'' if x['loads'] else ' (suite fails to load)'}")


def cmd_stats(a) -> None:
    from smells.eval.report_stats import write

    d = write(Path(a.out) if a.out else None)
    print(f"{len(d['scans'])} scans, {len(d['repairs'])} repair runs, "
          f"{len(d['generation']['runs'])} generation runs -> {a.out or 'results/report_stats.md'}")


def cmd_label(a) -> None:
    from smells.eval import labels

    try:
        if a.action == "make":
            cfg = load_config(a.config)
            key = labels.make(Path(a.set_dir), Path(a.out), resolve_path(cfg, "projects"), cfg["gates"],
                              cfg.get("decision_rule"), a.modes, a.repeats, a.second, a.seed)
            print(f"{len(key['items'])} items -> {a.out} (start with INSTRUCTIONS.md)")
            if key["second_items"]:
                print(f"second person: {len(key['second_items'])} items -> {a.out}_second")
            print(f"key: {a.out}.key.json (don't open it until labelling and agreement are done)")
        elif a.action == "agree":
            print(labels.format_agreement(labels.agree(Path(a.first), Path(a.second))))
        else:
            print(labels.format_scores(labels.score(Path(a.packet), Path(a.key) if a.key else None, a.decide)))
    except (labels.LabelError, FileNotFoundError) as e:
        raise SystemExit(str(e))


def cmd_features(a) -> None:
    from smells.core.models import failure_kind, get_model
    from smells.eval.scan import collect_files
    from smells.fixing.features import add_features

    cfg = load_config(a.config)
    try:
        res = add_features(get_model(cfg, "codegen"), collect_files(Path(a.start)), a.package,
                           [Path(p) for p in a.specs], Path(a.tests), [Path(p) for p in a.feature_tests],
                           Path(a.out), a.python, docs=[Path(p) for p in a.docs])
    except ValueError as e:
        raise SystemExit(str(e))
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"stopped ({failure_kind(e)}): {type(e).__name__}: {str(e)[:500]}")
    for f in res["features"]:
        tries = ", ".join(x.get("problem") or f"{x['passed']}/{x['tests']} tests" for x in f["attempts"])
        print(f"feature {f['feature']}: {'accepted attempt ' + str(f['accepted']) if f['accepted'] else 'none passed'} ({tries})")
    print(f"{res['completed']} of {len(a.specs)} features added -> {Path(a.out) / 'final'}")


def cmd_iterate(a) -> None:
    from smells.core.models import get_model
    from smells.eval.scan import collect_files
    from smells.fixing.iterate import format_run, iterate

    cfg = load_config(a.config)
    try:
        res = iterate(cfg, collect_files(Path(a.start)), a.method, Path(a.out), [Path(p) for p in a.tests], a.python,
                      get_model(cfg, "codegen"), get_model(cfg, "judge_code") if a.method == "slm" else None,
                      Path(a.design).read_text() if a.design else "", a.rounds)
    except ValueError as e:
        raise SystemExit(str(e))
    print(format_run(res))
    if res["outcome"] != "complete":
        raise SystemExit(1)


def cmd_check(a) -> None:
    raise SystemExit(0 if check_models(load_config(a.config)) else 1)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="smells")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="generate code from design project(s): baseline and/or in-loop")
    r.add_argument("--mode", nargs="+", choices=MODES, required=True)
    r.add_argument("--project", nargs="+", required=True, help="project names or 'all'")
    r.add_argument("--config", default=None)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--set", default=None, metavar="NAME",
                   help="named run set: stable run ids, resume by running the same command again")
    r.add_argument("--out", default=None)
    r.add_argument("--no-tests", action="store_true")
    r.set_defaults(fn=cmd_run)
    c = sub.add_parser("compare", help="summary table of runs")
    c.add_argument("runs_dir", nargs="?", default="results/runs")
    c.add_argument("--markdown", action="store_true")
    c.set_defaults(fn=cmd_compare)
    d = sub.add_parser("detect", help="detection precision/recall on seeded snippets")
    d.add_argument("--config", default=None)
    d.add_argument("--static-only", action="store_true")
    d.add_argument("--out", default=None)
    d.set_defaults(fn=cmd_detect)
    f = sub.add_parser("reference", help="run hidden tests on reference code")
    f.add_argument("--project", nargs="+", required=True)
    f.add_argument("--config", default=None)
    f.set_defaults(fn=cmd_reference)
    sc = sub.add_parser("scan", help="detect smells in an existing codebase (optionally score vs labels)")
    sc.add_argument("path", help="codebase root (tests and unit_tests/ are skipped)")
    sc.add_argument("--labels", default=None, help="ground-truth labels.yaml to score against")
    sc.add_argument("--config", default=None)
    sc.add_argument("--static-only", action="store_true", help="rules only, no SLM calls")
    sc.add_argument("--out", default=None, help="write full JSON results here")
    sc.add_argument("--include", nargs="+", default=None, help="only scan these subfolders (relative to path)")
    sc.add_argument("--max-per-smell", type=int, default=None, help="randomly sample at most N candidates per smell")
    sc.add_argument("--seed", type=int, default=0, help="sampling seed")
    sc.add_argument("--review-csv", default=None, help="write a spot-check sheet (code + SLM verdict) here")
    sc.add_argument("--temperature", type=float, default=None, help="override the SLM judge's temperature")
    sc.set_defaults(fn=cmd_scan)
    rp = sub.add_parser("repair", help="one LLM repair pass from scan findings, then re-scan + tests")
    rp.add_argument("path", help="codebase root (as scanned)")
    rp.add_argument("--scan", required=True, help="scan JSON with the findings (from smells scan --out)")
    rp.add_argument("--condition", choices=["slm", "rules"], default="slm",
                    help="slm = SLM-confirmed findings; rules = every gate candidate, unfiltered")
    rp.add_argument("--out", required=True, help="output dir (repaired copy, scan_after.json, repair.json)")
    rp.add_argument("--python", required=True, help="interpreter with the project's test dependencies")
    rp.add_argument("--test-args", required=True, help='pytest arguments, e.g. "unit_tests"')
    rp.add_argument("--include", nargs="+", default=None)
    rp.add_argument("--labels", default=None)
    rp.add_argument("--config", default=None)
    rp.add_argument("--temperature", type=float, default=None, help="override the repair LLM's temperature")
    rp.add_argument("--recheck", choices=["static", "slm", "none"], default="static",
                    help="after repair: static = gates/rules only (default), slm = full SLM scan, none = tests only")
    rp.set_defaults(fn=cmd_repair)
    at = sub.add_parser("attribute", help="apply each repaired file alone to the original code and run the tests")
    at.add_argument("run_dir", help="a repair output dir (results/repair/<name>)")
    at.add_argument("path", help="the original codebase root")
    at.add_argument("--python", required=True)
    at.add_argument("--test-args", required=True)
    at.set_defaults(fn=cmd_attribute)
    stp = sub.add_parser("stats", help="collect report-ready statistics from all results into one Markdown file")
    stp.add_argument("--out", default=None)
    stp.set_defaults(fn=cmd_stats)
    lb = sub.add_parser("label", help="blind labelling of all the code in a run set")
    lsub = lb.add_subparsers(dest="action", required=True)
    lm = lsub.add_parser("make", help="create a blind label packet from a run set")
    lm.add_argument("set_dir", help="e.g. results/runs/part1a")
    lm.add_argument("--out", required=True, help="new packet folder; the key is saved next to it")
    lm.add_argument("--modes", nargs="+", choices=MODES, default=None, help="only these modes (default: all)")
    lm.add_argument("--repeats", nargs="+", type=int, default=None, help="only these repeats (default: all)")
    lm.add_argument("--second", type=int, default=0, metavar="N", help="also give N random items to a second person")
    lm.add_argument("--seed", type=int, default=None, help="shuffle seed (default: random, saved in the key)")
    lm.add_argument("--config", default=None)
    la = lsub.add_parser("agree", help="compare two people's labels (doesn't use the key)")
    la.add_argument("first")
    la.add_argument("second")
    ls = lsub.add_parser("score", help="check the labels, then count smells per run")
    ls.add_argument("packet")
    ls.add_argument("--key", default=None, help="default: <packet>.key.json")
    ls.add_argument("--decide", action="store_true", help="apply the decision rule saved in the key (Part 1a)")
    lb.set_defaults(fn=cmd_label)
    ft = sub.add_parser("features", help="add features to existing code, keeping versions that pass every test")
    ft.add_argument("start", help="folder with the starting code (tests in it are skipped)")
    ft.add_argument("--package", required=True, help="e.g. shop")
    ft.add_argument("--specs", nargs="+", required=True, help="one spec per feature, in order")
    ft.add_argument("--docs", nargs="*", default=[], help="original requirements to include in every prompt")
    ft.add_argument("--tests", required=True, help="folder with the existing tests")
    ft.add_argument("--feature-tests", nargs="+", required=True, help="one test folder per feature, in the same order")
    ft.add_argument("--out", required=True)
    ft.add_argument("--python", required=True)
    ft.add_argument("--config", default=None)
    ft.set_defaults(fn=cmd_features)
    it = sub.add_parser("iterate", help="find and fix smells for up to N rounds with one method")
    it.add_argument("start", help="folder with the starting code (tests in it are skipped)")
    it.add_argument("--method", choices=["slm", "llm_only", "all_candidates"], required=True)
    it.add_argument("--tests", nargs="+", required=True, help="test folders (never shown to a model)")
    it.add_argument("--design", default=None, help="UML class diagram (Markdown), used by every method")
    it.add_argument("--rounds", type=int, default=2)
    it.add_argument("--out", required=True)
    it.add_argument("--python", required=True)
    it.add_argument("--config", default=None)
    it.set_defaults(fn=cmd_iterate)
    k = sub.add_parser("check", help="ping the configured models before a real run")
    k.add_argument("--config", default=None)
    k.set_defaults(fn=cmd_check)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main(sys.argv[1:])
