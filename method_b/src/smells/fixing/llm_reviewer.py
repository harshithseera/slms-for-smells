"""LLM-only smell review: one call per file, with no gate, rule or SLM findings.

It uses the same skill definitions, severities and finding fields as the SLM judges. The shared
judge rules assume a flagged candidate and static facts, so RULES is an adapted copy of them.
"""
from __future__ import annotations

import ast
import time
from dataclasses import dataclass, field

from smells.core.judges.judges import MULTI_TARGET, InvalidJudgeOutput, _load_json
from smells.core.models import ChatModel
from smells.core.schema import CODE_SMELLS, SEVERITIES
from smells.core.skills import skill_for

RULES = """## Rules

You are a strict code reviewer. Find every real instance of the smells defined below in
`{path}`. The file may have none.

- Report a smell only with concrete evidence from the code shown. If unsure, report nothing.
- Judge only the smells below. Ignore style, naming, bugs and every other smell.
- Cite identifiers you can see in the code. Never invent fields, methods or values.
- A fix must keep every public class, method and signature the design defines; move logic
  behind them (extract a helper or class and delegate).
- Decision: every "must" holds, at least one "any of" holds (if listed), and no "Reject
  when" item applies. Otherwise report nothing.
- Size limits: long_method also needs more than {loc} lines or complexity above {cc}.
  long_parameter_list also needs more than {params} parameters, not counting self or cls.
- Severity: high = it spreads or blocks change; medium = a clear local instance;
  low = borderline (not reported). When torn, choose the lower one."""

TASK = """---

## Your task

Review `{path}`. Every finding must include at least one function, method or class in `{path}`.
{related_note}
{design}`{path}`:
```python
{code}
```
{related}
Reply with JSON only. Write each target as `file::name` (`Class.method` for a method).
{multi} need every member of the group, with at least two targets. Other smells take exactly one.
{{"findings": [{{"smell": "<smell id>", "targets": ["<file::name>"], "severity": "low|medium|high",
"evidence": "<at most 40 words, citing identifiers>", "fix": "<at most 40 words>"}}]}}
Use {{"findings": []}} if there are none."""


@dataclass
class ReviewResult:
    findings: list[dict] = field(default_factory=list)  # smell, targets, severity, evidence, fix
    dropped: list[str] = field(default_factory=list)  # why each unusable finding was dropped
    invalid_replies: int = 0
    failed: bool = False  # both replies were unusable: not the same as finding nothing
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    latency_s: float = 0.0


def build_prompt(path: str, files: dict[str, str], related: list[str], gates: dict, design: str = "",
                 smells=CODE_SMELLS) -> str:
    rules = RULES.format(path=path, loc=gates["long_method_loc"], cc=gates["long_method_cc"],
                         params=gates["long_parameter_list"])
    sections = [skill_for(s).section for s in smells]
    shown = [f for f in dict.fromkeys(related) if f != path and f in files]
    task = TASK.format(
        path=path, code=files[path], multi=" and ".join(s for s in MULTI_TARGET if s in smells) or "Group smells",
        related_note="Use the related files only to check for cross-file smells.\n" if shown else "",
        design=f"Design:\n{design}\n\n" if design else "",
        related="".join(f"\nRelated file `{f}`:\n```python\n{files[f]}\n```\n" for f in shown))
    return "\n\n".join([rules, *sections, task])


def names_in(code: str) -> set[str]:
    """Qualified names of the functions, methods and classes in a file."""
    out: set[str] = set()

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out.add(prefix + child.name)
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    try:
        visit(ast.parse(code), "")
    except SyntaxError:
        pass
    return out


def parse_review(text: str, path: str, files: dict[str, str], smells=CODE_SMELLS) -> tuple[list[dict], list[str]]:
    """(findings, reasons for dropped ones). Raises InvalidJudgeOutput if the reply is unusable.
    One bad finding doesn't discard the others."""
    data = _load_json(text)
    items = data.get("findings") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise InvalidJudgeOutput('expected {"findings": [...]}')
    names = {f: names_in(code) for f, code in files.items()}
    out, dropped, seen = [], [], set()
    for it in items:
        if not isinstance(it, dict):
            dropped.append("not an object")
            continue
        smell = str(it.get("smell", "")).strip().lower().replace(" ", "_")
        severity = str(it.get("severity", "")).strip().lower()
        raw = it.get("targets")
        raw = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
        targets = list(dict.fromkeys(str(t).strip().strip("`") for t in raw))
        unknown = [t for t in targets if t.partition("::")[2] not in names.get(t.partition("::")[0], ())]
        key = (smell, frozenset(targets))
        if smell not in smells:
            problem = f"unknown smell {smell!r}"
        elif severity not in SEVERITIES:
            problem = f"{smell}: unknown severity {severity!r}"
        elif not (it.get("evidence") and it.get("fix")):
            problem = f"{smell}: no evidence or fix"
        elif unknown or not targets:
            problem = f"{smell}: unknown target {unknown or 'none given'}"
        elif not any(t.startswith(path + "::") for t in targets):
            problem = f"{smell}: no target in {path}"
        elif (len(targets) < 2) if smell in MULTI_TARGET else (len(targets) != 1):
            problem = f"{smell}: wrong number of targets ({len(targets)})"
        elif key in seen:
            problem = f"{smell}: repeated finding"
        else:
            seen.add(key)
            out.append({"smell": smell, "targets": targets, "severity": severity,
                        "evidence": str(it["evidence"]).strip(), "fix": str(it["fix"]).strip()})
            continue
        dropped.append(problem)
    return out, dropped


def review_file(llm: ChatModel, path: str, files: dict[str, str], gates: dict, related: list[str] = (),
                design: str = "", severities=("medium", "high"), smells=CODE_SMELLS) -> ReviewResult:
    """Review one file, with one retry if the reply isn't usable JSON."""
    res = ReviewResult()
    messages = [{"role": "user", "content": build_prompt(path, files, list(related), gates, design, smells)}]
    for attempt in range(2):
        t0 = time.perf_counter()
        out = llm.chat(messages)
        res.latency_s += time.perf_counter() - t0
        res.calls += 1
        res.tokens_in += out.tokens_in
        res.tokens_out += out.tokens_out
        try:
            found, res.dropped = parse_review(out.text, path, files, smells)
        except InvalidJudgeOutput as e:
            res.invalid_replies += 1
            messages += [{"role": "assistant", "content": out.text},
                         {"role": "user", "content": f"Your output was rejected ({e}). Reply with the JSON object only."}]
            continue
        res.findings = [f for f in found if f["severity"] in severities]
        return res
    res.failed = True
    return res


def merge(results: list[ReviewResult]) -> list[dict]:
    """All findings. A cross-file smell can be found while reviewing each file, so keep it once."""
    out: dict[tuple, dict] = {}
    for r in results:
        for f in r.findings:
            out.setdefault((f["smell"], frozenset(f["targets"])), f)
    return list(out.values())
