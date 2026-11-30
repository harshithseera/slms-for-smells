"""Fix one cross-file duplicate by editing both files together, or change nothing.

The shared helper goes in the file that comes first in dependency order, and the later file
imports it. The edits are kept only if both files parse, the earlier file doesn't import the
later one, no public name is lost and every project module imports. Tests are never used.
"""
from __future__ import annotations

import ast
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from smells.core.models import ChatModel
from smells.eval.repair import SYSTEM, _module_name, _public_names

PROMPT = """Remove one duplicate that spans two files, editing both files together.

Duplicate: {targets}
Evidence: {evidence}
Suggested fix: {fix}

Rules:
- Keep the behaviour exactly the same.
- Put the shared helper in `{first}` and import it in `{second}`. `{first}` must not import
  `{second}`, directly or inside a function.
- Keep every public name, class, method, parameter and default in both files.
- Change only what is needed to remove this duplicate. Don't add third-party dependencies.

`{first}`:
```python
{first_code}
```

`{second}`:
```python
{second_code}
```

Reply with the complete new content of both files, in exactly this format and nothing else:
### FILE: {first}
```python
<code>
```
### FILE: {second}
```python
<code>
```"""

BLOCK = re.compile(r"^### FILE:[ \t]*`?([^`\n]+?)`?[ \t]*\n+```(?:python|py)?[ \t]*\n(.*?)^```", re.S | re.M)


def parse_pair(text: str, first: str, second: str) -> dict[str, str]:
    """{path: code} for both files. Raises ValueError if the reply is unusable."""
    blocks = BLOCK.findall(text or "")
    if sorted(p.strip() for p, _ in blocks) != sorted([first, second]):
        raise ValueError(f"expected one code block each for {first} and {second}")
    out = {p.strip(): code.rstrip() + "\n" for p, code in blocks}
    for p, code in out.items():
        try:
            ast.parse(code)
        except SyntaxError as e:
            raise ValueError(f"{p} has a syntax error: {e.msg} (line {e.lineno})") from e
    return out


def imports_module(code: str, path: str, target: str) -> bool:
    """Does this code (the file at `path`) import the project file `target`, even in a function?"""
    wanted = _module_name(target)
    package = _module_name(path).split(".")
    if not path.endswith("/__init__.py"):
        package = package[:-1]
    for n in ast.walk(ast.parse(code)):
        if isinstance(n, ast.Import):
            found = {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            base = package[: len(package) - (n.level - 1)] if n.level else []
            mod = ".".join([*base, *([n.module] if n.module else [])])
            found = {mod, *(f"{mod}.{a.name}" for a in n.names)}
        else:
            continue
        if any(f == wanted or f.startswith(wanted + ".") for f in found):
            return True
    return False


def import_errors(files: dict[str, str], python: str, timeout: int = 60) -> str | None:
    """Import every module, each in a new process and a temporary copy. None if they all import.
    The process gets no API keys. Generated code runs here, as it does in the hidden tests."""
    with tempfile.TemporaryDirectory(prefix="smells_pair_") as tmp:
        root = Path(tmp) / "code"
        for path, code in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(code)
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(root), "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        for path in sorted(files):
            cmd = [python, "-c", f"import importlib; importlib.import_module({_module_name(path)!r})"]
            try:
                proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
            except subprocess.TimeoutExpired:
                return f"{path}: import timed out"
            if proc.returncode:
                lines = [x for x in proc.stderr.splitlines() if x.strip()]
                return f"{path}: {lines[-1][:300] if lines else f'exit code {proc.returncode}'}"
    return None


def fix_pair(llm: ChatModel, files: dict[str, str], finding: dict, order: list[str],
             check: Callable[[dict[str, str]], str | None]) -> tuple[dict[str, str], dict]:
    """Returns (files, log). `files` is a new dict, with both edits or neither.

    `finding` has targets ("file::name") in exactly two files, evidence and fix. `order` lists
    files with dependencies first. `check` returns an import error, or None. An unusable reply
    is retried once. A fix that fails the safety checks is rolled back without a retry."""
    paths = sorted({t.split("::", 1)[0] for t in finding["targets"]}, key=order.index)
    log = {"targets": list(finding["targets"]), "files": paths, "status": "", "reason": "", "calls": 0,
           "format_retries": 0, "tokens_in": 0, "tokens_out": 0, "latency_s": 0.0}
    if len(paths) != 2:
        return dict(files), {**log, "status": "skipped", "reason": f"needs two files, not {len(paths)}"}
    first, second = paths
    if imports_module(files[first], first, second):
        return dict(files), {**log, "status": "skipped", "reason": f"{first} already imports {second}"}
    if problem := check(files):  # otherwise an old import error would be blamed on the fix
        return dict(files), {**log, "status": "skipped", "reason": f"import check failed before the fix: {problem}"}

    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": PROMPT.format(
                    targets=" and ".join(finding["targets"]), evidence=finding["evidence"], fix=finding["fix"],
                    first=first, second=second, first_code=files[first], second_code=files[second])}]
    new = None
    for attempt in range(2):
        t0 = time.perf_counter()
        out = llm.chat(messages)
        log["latency_s"] += time.perf_counter() - t0
        log["calls"] += 1
        log["tokens_in"] += out.tokens_in
        log["tokens_out"] += out.tokens_out
        try:
            new = parse_pair(out.text, first, second)
            break
        except ValueError as e:
            log["reason"] = str(e)
            if attempt == 0:
                log["format_retries"] = 1
                messages += [{"role": "assistant", "content": out.text},
                             {"role": "user", "content": f"That reply could not be used ({e}). Reply with both "
                                                         "complete files in the format above."}]
    if new is None:
        return dict(files), {**log, "status": "failed"}

    log["reason"] = ""
    candidate = {**files, **new}
    if candidate == files:
        return dict(files), {**log, "status": "unchanged"}
    lost = sorted(f"{p}::{n}" for p in paths for n in _public_names(files[p]) - _public_names(new[p]))
    if lost:
        problem = f"public names removed: {', '.join(lost)}"
    elif imports_module(new[first], first, second):
        problem = f"{first} imports {second}"
    else:
        problem = check(candidate)
    if problem:
        return dict(files), {**log, "status": "rolled_back", "reason": problem}
    return candidate, {**log, "status": "fixed"}
