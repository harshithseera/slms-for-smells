"""Iterative repair: find smells -> fix them -> check the edits -> test, for a few rounds.

Methods differ only in how they find smells:
  all_candidates  rules + every gate candidate
  slm             rules + the gate candidates confirmed by the SLM judges
  llm_only        the fixing LLM reviews the code, with no rule, gate or SLM findings
They share the same fixer, prompts, limits and safety checks. Tests run after each round for
evaluation only: no model sees the results, and they never accept, undo or stop a repair.
"""
from __future__ import annotations

import ast
import hashlib
import json
import platform
import time
from pathlib import Path

from smells.config import REPO_ROOT
from smells.core.design_parser import parse_class_diagram
from smells.core.judges.judges import MULTI_TARGET, SmellJudges
from smells.core.models import ChatModel, failure_kind
from smells.core.skills import skill_for
from smells.eval.repair import CODE_BLOCK, PROMPT, SYSTEM, _public_names
from smells.eval.scan import predict
from smells.fixing.common import Meter, code_hash, dependency_order, run_hidden_tests, write_files
from smells.fixing.guard import TruncationGuard
from smells.fixing.llm_reviewer import ReviewResult, merge, names_in, review_file
from smells.fixing.pair_fix import fix_pair, import_errors
from smells.generation.runset import CONFIG_KEYS, _hash_files, write_json

METHODS = ("slm", "llm_only", "all_candidates")


def _file(target: str) -> str:
    return target.split("::", 1)[0]


def _files_of(finding: dict) -> set[str]:
    return {_file(t) for t in finding["targets"]}


def _qualname_at(code: str, name: str, line: int) -> str:
    """Qualified name of the function `name` defined at `line`."""
    def visit(node: ast.AST, prefix: str) -> str | None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if child.name == name and child.lineno == line:
                    return prefix + child.name
                found = visit(child, f"{prefix}{child.name}.")
            else:
                found = visit(child, prefix)
            if found:
                return found
        return None

    return visit(ast.parse(code), "") or name


def targets_of(smell: str, file: str, target: str, files: dict[str, str]) -> list[str]:
    if smell not in MULTI_TARGET:
        return [f"{file}::{target}"]
    out = []
    for part in target.split("|"):
        f, ref = part.split("::", 1)
        name, line = ref.rsplit("@", 1)
        out.append(f"{f}::{_qualname_at(files[f], name, int(line))}")
    return out


def _standard_fix(smell: str) -> str:
    section = skill_for(smell).section
    return " ".join(section.split("**Fix.**", 1)[1].strip().split("\n\n")[0].split()) if "**Fix.**" in section else ""


# --- finding smells

class StaticFinder:
    """Rules + gates, with or without SLM filtering. Only new or changed SLM prompts are sent:
    a verdict is reused within the run if the whole prompt is the same."""

    def __init__(self, cfg: dict, diagram, slm: ChatModel | None):
        self.cfg, self.diagram = cfg, diagram
        self.severities = cfg["in_loop"]["report_severities"]
        self.judges = SmellJudges(slm, diagram, enabled=cfg["in_loop"]["judges"],
                                  json_mode=cfg["models"]["judge_code"].get("json_mode", False),
                                  options=cfg.get("judge")) if slm else None
        self.cache: dict[str, object] = {}

    def find(self, files: dict[str, str], edited: set[str] | None) -> tuple[list[dict], dict]:
        preds, _ = predict(self.cfg, files, self.diagram)
        log = {"candidates": len(preds), "judged": 0, "reused": 0, "invalid": 0}
        out = []
        for p in preds:
            base = {"smell": p.smell, "targets": targets_of(p.smell, p.file, p.target, files), "source": p.source}
            hit = p.slm.get("hit")
            if p.source == "rule" or self.judges is None:
                out.append({**base, "severity": None, "evidence": p.reason, "fix": _standard_fix(p.smell)})
                continue
            key = hashlib.sha256(self.judges.build_prompt(hit, files).encode()).hexdigest()
            if key in self.cache:
                log["reused"] += 1
            else:
                self.cache[key] = self.judges.judge(hit, files)
                log["judged"] += 1
            jr = self.cache[key]
            log["invalid"] += jr.invalid_dropped
            found = next((f for f in jr.findings if f.severity in self.severities), None)
            if found:
                out.append({**base, "severity": found.severity, "evidence": found.evidence, "fix": found.fix})
        return out, log


class LLMFinder:
    """Reviews every file first, then only edited files. Findings in unchanged files are kept,
    and a failed review is tried again in the next round."""

    def __init__(self, cfg: dict, llm: ChatModel, design: str):
        self.cfg, self.llm, self.design = cfg, llm, design
        self.kept: list[dict] = []
        self.failed: set[str] = set()

    def find(self, files: dict[str, str], edited: set[str] | None) -> tuple[list[dict], dict]:
        order = [f for f in dependency_order(files) if files[f].strip()]
        todo = [f for f in order if edited is None or f in edited or f in self.failed]
        results: list[ReviewResult] = []
        failed = set()
        for f in todo:
            r = review_file(self.llm, f, files, self.cfg["gates"], order, self.design,
                            self.cfg["in_loop"]["report_severities"])
            results.append(r)
            if r.failed:
                failed.add(f)
        kept = [x for x in self.kept if not _files_of(x) & set(todo)]
        self.failed = failed
        self.kept = merge([ReviewResult(findings=kept), *results])
        return [{**f, "source": "llm"} for f in self.kept], {
            "reviewed": todo, "failed_reviews": sorted(failed), "kept": len(kept),
            "dropped": [d for r in results for d in r.dropped]}


# --- fixing smells

def _changed_lines(old: str, new: str) -> int:
    import difflib
    return sum(1 for x in difflib.ndiff(old.splitlines(), new.splitlines()) if x[:2] in ("+ ", "- "))


def fix_file(llm: ChatModel, path: str, files: dict[str, str], findings: list[dict], check) -> tuple[dict, dict]:
    """Fix one file's findings in one edit. An unusable reply is retried once; an unsafe edit is undone."""
    listed = "\n".join(f"{i}. {f['smell']} at {' | '.join(f['targets'])}: {f['evidence']}\n"
                       f"   Suggested fix: {f['fix']}" for i, f in enumerate(findings, 1))
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": PROMPT.format(path=path, findings=listed, code=files[path], context="")}]
    log = {"kind": "file", "files": [path], "findings": len(findings), "status": "failed", "reason": "",
           "format_retries": 0}
    new = None
    for attempt in range(2):
        out = llm.chat(messages)
        blocks = CODE_BLOCK.findall(out.text or "")
        try:
            if not blocks:
                raise ValueError("no code block")
            cand = max(blocks, key=len).rstrip() + "\n"
            ast.parse(cand)
            new = cand
            break
        except (ValueError, SyntaxError) as e:
            log["reason"] = str(e)
            if attempt == 0:
                log["format_retries"] = 1
                messages += [{"role": "assistant", "content": out.text},
                             {"role": "user", "content": f"That reply could not be used ({e}). Reply with the "
                                                         "complete, valid Python file in one ```python block only."}]
    if new is None:
        return files, log
    log["reason"] = ""
    if new == files[path]:
        return files, {**log, "status": "unchanged"}
    candidate = {**files, path: new}
    lost = sorted(_public_names(files[path]) - _public_names(new))
    problem = f"public names removed: {', '.join(lost)}" if lost else check(candidate)
    if problem:
        return files, {**log, "status": "rolled_back", "reason": problem}
    return candidate, {**log, "status": "fixed", "lines_changed": _changed_lines(files[path], new)}


def fix_round(llm: ChatModel, files: dict[str, str], findings: list[dict], check) -> tuple[dict, list[dict]]:
    """Cross-file duplicates first, each as one change to both files. Then one edit per file."""
    edits: list[dict] = []
    single: dict[str, list[dict]] = {}
    for f in findings:
        where = _files_of(f)
        if len(where) == 1:
            single.setdefault(next(iter(where)), []).append(f)
        elif f["smell"] == "duplicated_logic" and len(where) == 2:
            if not _still_there(f, files):
                edits.append({"kind": "pair", "files": sorted(where), "status": "skipped",
                              "reason": "target changed earlier in this round"})
                continue
            before = files
            files, log = fix_pair(llm, files, f, dependency_order(files), check)
            if log["status"] == "fixed":
                log["lines_changed"] = sum(_changed_lines(before[p], files[p]) for p in log["files"])
            edits.append({"kind": "pair", **log})
        else:
            edits.append({"kind": "unsupported", "files": sorted(where), "status": "skipped",
                          "reason": f"cross-file {f['smell']} in {len(where)} files is not supported"})
    for path in [p for p in dependency_order(files) if p in single]:
        live = [f for f in single[path] if _still_there(f, files)]
        if live:
            files, log = fix_file(llm, path, files, live, check)
            edits.append(log)
    return files, edits


def _still_there(finding: dict, files: dict[str, str]) -> bool:
    def exists(t: str) -> bool:
        f, _, name = t.partition("::")
        return f in files and (name.startswith("<") or name in names_in(files[f]))
    return all(exists(t) for t in finding["targets"])


# --- one run

def setup_fingerprint(cfg: dict, files: dict[str, str], design: str, tests: list[Path], rounds: int) -> dict:
    """Everything that must be the same for runs to be compared."""
    src = REPO_ROOT / "src" / "smells"
    config = json.dumps({k: cfg.get(k) for k in CONFIG_KEYS}, sort_keys=True, default=str)
    out = {"code": code_hash(files), "config": hashlib.sha256(config.encode()).hexdigest()[:16],
           "design": hashlib.sha256(design.encode()).hexdigest()[:16], "rounds": rounds,
           "tests": code_hash({f"{i}/{p.name}": p.read_text() for i, d in enumerate(tests)
                               for p in sorted(Path(d).glob("*.py"))})}
    for d in ("core", "fixing", "eval"):
        out[f"src:{d}"] = _hash_files(src / d, (".py", ".md"))
    return out


def iterate(cfg: dict, files: dict[str, str], method: str, out: Path, tests: list[Path], python: str,
            llm: ChatModel, slm: ChatModel | None = None, design: str = "", rounds: int = 2, check=None) -> dict:
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    out = Path(out)
    if out.exists():
        raise ValueError(f"{out} already exists")
    python = str(Path(python).absolute())  # import checks run in a temporary folder; keep venv symlinks
    out.mkdir(parents=True)
    check = check or (lambda fs: import_errors(fs, python))
    fixer = Meter(llm)
    judge = Meter(slm) if method == "slm" else None
    guard = TruncationGuard(judge) if judge else None
    diagram = parse_class_diagram(design) if design else None
    finder = LLMFinder(cfg, fixer, design) if method == "llm_only" else StaticFinder(cfg, diagram, guard)

    start = run_hidden_tests(files, tests, python)
    fixed_set = set(start["passed_cases"])
    write_files(out / "round_0", files)
    res = {"method": method, "outcome": "", "stop": "", "setup": setup_fingerprint(cfg, files, design, tests, rounds),
           "host": platform.node(), "date": time.strftime("%Y-%m-%d %H:%M:%S"),
           "start_tests": {"passed": len(fixed_set), "tests": start["tests"]}, "rounds": [], "repair_s": 0.0}

    def save() -> None:
        res["llm"] = fixer.totals()
        res["slm"] = {**judge.totals(), "unchecked_prompts": guard.unchecked} if judge else None
        write_json(out / "summary.json", res)

    save()
    edited: set[str] | None = None
    t0, waited = time.perf_counter(), 0.0
    try:
        for n in range(1, rounds + 1):
            t0, waited = time.perf_counter(), fixer.wait_s + (judge.wait_s if judge else 0.0)
            findings, find_log = finder.find(files, edited)
            find_s = time.perf_counter() - t0
            before, edits = files, []
            if findings:
                files, edits = fix_round(fixer, files, findings, check)
            wait = fixer.wait_s + (judge.wait_s if judge else 0.0) - waited
            repair_s = time.perf_counter() - t0 - wait  # retry waits and tests are not repair time
            edited = {f for f in files if files[f] != before.get(f)}
            res["repair_s"] = round(res["repair_s"] + repair_s, 2)
            rnd = {"round": n, "findings": findings, "find": find_log, "find_s": round(find_s, 2), "edits": edits,
                   "edited": sorted(edited), "repair_s": round(repair_s, 2), "wait_s": round(wait, 2)}
            res["rounds"].append(rnd)
            write_files(out / f"round_{n}", files)
            t = run_hidden_tests(files, tests, python)
            still = fixed_set & set(t["passed_cases"])
            rnd["tests"] = {"still_passing": len(still), "of": len(fixed_set), "newly_failing": sorted(fixed_set - still)}
            if not findings:
                # a failed review can't show that the code is clean
                res["stop"] = "review failed" if find_log.get("failed_reviews") else "no findings"
            elif n == rounds:
                res["stop"] = "round limit"
            save()
            if res["stop"] == "no findings":
                break
        res["outcome"] = "complete"
    except Exception as e:  # saved, so that a failed run keeps its costs and is never counted as a result
        wait = fixer.wait_s + (judge.wait_s if judge else 0.0) - waited
        res.update(outcome=failure_kind(e), stop=f"{type(e).__name__}: {str(e)[:500]}",
                   failed_round_s=round(time.perf_counter() - t0 - wait, 2))
    res["final"] = code_hash(files)
    save()
    return res


def format_run(res: dict) -> str:
    lines = [f"{res['method']}: {res['outcome']} ({res['stop']})"]
    for r in res["rounds"]:
        status = {}
        for e in r["edits"]:
            status[e["status"]] = status.get(e["status"], 0) + 1
        lines.append(f"  round {r['round']}: {len(r['findings'])} findings, edits {status or 'none'}, tests "
                     f"{r['tests']['still_passing']}/{r['tests']['of']}, {r['repair_s']:.0f}s")
    for who in ("llm", "slm"):
        if m := res[who]:
            lines.append(f"  {who.upper()} {m['model']}: {m['calls']} calls, {m['tokens_in']}+{m['tokens_out']} "
                         f"tokens, {m['model_s']:.0f}s")
    return "\n".join([*lines, f"  repair time: {res['repair_s']:.0f}s"])
