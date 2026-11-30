"""Add features to existing code, one at a time, and keep only versions that pass every test.

The LLM sees the original requirements, earlier feature specs, the new spec and the current
code. It never sees the tests or their results, so each attempt starts again with the same prompt. Nothing in the prompt mentions smells.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path, PurePosixPath

from smells.core.models import ChatModel
from smells.fixing.common import Meter, all_pass, code_hash, dependency_order, run_hidden_tests, write_files
from smells.generation.runset import write_json

SYSTEM = "You are a senior Python engineer adding a feature to an existing codebase."

PROMPT = """Add the feature below to this Python project.

- Follow the feature spec exactly. Keep all existing behaviour and public names working.
- Use only the Python standard library.
- You may change existing files and add new files inside `{package}/`.

# Original requirements and earlier features (already built)

{background}

# New feature spec

{spec}

# Current code

{code}

Reply with the complete content of every file you change or add, in exactly this format and
nothing else. Leave out files that don't change.
### FILE: {package}/<name>.py
```python
<code>
```"""

BLOCK = re.compile(r"^### FILE:[ \t]*`?([^`\n]+?)`?[ \t]*\n+```(?:python|py)?[ \t]*\n(.*?)^```", re.S | re.M)


def build_prompt(files: dict[str, str], spec: str, package: str, background: list[str] = ()) -> str:
    code = "\n\n".join(f"`{f}`:\n```python\n{files[f]}```" for f in dependency_order(files))
    return PROMPT.format(package=package, spec=spec.strip(), code=code,
                         background="\n\n".join(b.strip() for b in background) or "(none)")


def parse_files(text: str, package: str) -> dict[str, str]:
    """{path: code} for the changed files. Raises ValueError if the reply is unusable."""
    out: dict[str, str] = {}
    for raw, code in BLOCK.findall(text or ""):
        path = raw.strip()
        parts = PurePosixPath(path).parts
        if len(parts) < 2 or parts[0] != package or ".." in parts or not path.endswith(".py"):
            raise ValueError(f"file outside {package}/: {path}")
        if path in out:
            raise ValueError(f"{path} appears twice")
        try:
            ast.parse(code)
        except SyntaxError as e:
            raise ValueError(f"{path} has a syntax error: {e.msg} (line {e.lineno})") from e
        out[path] = code.rstrip() + "\n"
    if not out:
        raise ValueError("no files in the reply")
    return out


def add_features(llm: ChatModel, files: dict[str, str], package: str, specs: list[Path], base_tests: Path,
                 feature_tests: list[Path], out: Path, python: str, attempts: int = 3,
                 docs: list[Path] = ()) -> dict:
    """`feature_tests` has one folder per spec. Stops at the first feature that never passes."""
    out = Path(out)
    if out.exists():
        raise ValueError(f"{out} already exists")
    if len(specs) != len(feature_tests):
        raise ValueError("each spec needs its own test folder")
    start = run_hidden_tests(files, [base_tests], python)
    if not all_pass(start):
        raise ValueError(f"the starting code passes only {start['passed']} of {start['tests']} tests")
    out.mkdir(parents=True)
    meter = Meter(llm)
    res = {"start": code_hash(files), "start_tests": start["tests"], "features": [], "completed": 0}
    for n, spec in enumerate(specs, 1):
        background = [Path(p).read_text() for p in (*docs, *specs[:n - 1])]
        prompt = build_prompt(files, Path(spec).read_text(), package, background)
        tests = [base_tests, *feature_tests[:n]]
        log = {"feature": n, "spec": str(spec), "accepted": None, "attempts": []}
        res["features"].append(log)
        for k in range(1, attempts + 1):
            folder = out / f"feature_{n}" / f"attempt_{k}"
            folder.mkdir(parents=True)
            reply = meter.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}])
            (folder / "reply.txt").write_text(reply.text)
            entry = {"attempt": k, "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}
            log["attempts"].append(entry)
            try:
                candidate = {**files, **parse_files(reply.text, package)}
            except ValueError as e:
                entry["problem"] = str(e)
            else:
                write_files(folder / "code", candidate)
                t = run_hidden_tests(candidate, tests, python)
                write_json(folder / "tests.json", t)
                entry.update(passed=t["passed"], tests=t["tests"], code=code_hash(candidate),
                             lines=sum(len(c.splitlines()) for c in candidate.values()))
                if all_pass(t):
                    files, log["accepted"], res["completed"] = candidate, k, n
            res["llm"] = meter.totals()
            write_json(out / "features.json", res)
            if log["accepted"]:
                break
        if not log["accepted"]:
            break
    write_files(out / "final", files)
    res["final"] = code_hash(files)
    write_json(out / "features.json", res)
    return res
