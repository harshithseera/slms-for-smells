"""Helpers shared by `smells features` and `smells iterate`."""
from __future__ import annotations

import ast
import hashlib
import shutil
import tempfile
import time
from pathlib import Path

from smells.core.models import ChatModel, ChatResult
from smells.eval.repair import run_tests
from smells.fixing.pair_fix import imports_module


class Meter:
    """Counts every model call, including calls made before a later failure."""

    def __init__(self, model: ChatModel):
        self.model = model
        self.name = model.name
        self.calls = self.tokens_in = self.tokens_out = 0
        self.model_s = self.wait_s = 0.0  # wait_s: time spent waiting to retry, e.g. after a rate limit

    def chat(self, messages, tools=None, json_mode=False) -> ChatResult:
        t0 = time.perf_counter()
        self.calls += 1
        try:
            out = self.model.chat(messages, tools=tools, json_mode=json_mode)
        except Exception:
            wait = min(getattr(self.model, "_waited", 0.0), time.perf_counter() - t0)
            self.wait_s += wait
            self.model_s += time.perf_counter() - t0 - wait
            raise
        wait = min(getattr(self.model, "_waited", 0.0), time.perf_counter() - t0)
        self.wait_s += wait
        self.model_s += time.perf_counter() - t0 - wait
        self.tokens_in += out.tokens_in
        self.tokens_out += out.tokens_out
        return out

    def totals(self) -> dict:
        return {"model": self.name, "calls": self.calls, "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out, "model_s": round(self.model_s, 2), "wait_s": round(self.wait_s, 2)}


def code_hash(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for path in sorted(files):
        h.update(path.encode() + b"\0" + hashlib.sha256(files[path].encode()).digest())
    return h.hexdigest()[:16]


def write_files(root: Path, files: dict[str, str]) -> None:
    for path, code in files.items():
        (Path(root) / path).parent.mkdir(parents=True, exist_ok=True)
        (Path(root) / path).write_text(code)


def dependency_order(files: dict[str, str]) -> list[str]:
    """Files with their project dependencies first (by name within a level, or in an import cycle)."""
    deps = {}
    for f, code in files.items():
        try:
            ast.parse(code)
        except SyntaxError:
            deps[f] = set()
            continue
        # every import loads the package's __init__.py, so only count real modules
        deps[f] = {g for g in files if g != f and not g.endswith("__init__.py") and imports_module(code, f, g)}
    out: list[str] = []
    left = sorted(files)
    while left:
        ready = [f for f in left if deps[f] <= set(out)] or left[:1]
        out += ready
        left = [f for f in left if f not in ready]
    return out


def run_hidden_tests(files: dict[str, str], tests: list[Path], python: str) -> dict:
    """Run test folders against the code in a temporary copy. Results never go to a model."""
    with tempfile.TemporaryDirectory(prefix="smells_tests_") as tmp:
        root = Path(tmp).resolve() / "project"
        write_files(root, files)
        for folder in tests:
            for src in sorted(Path(folder).glob("*.py")):
                dest = root / "unit_tests" / src.name
                if dest.exists():
                    raise ValueError(f"two test folders both have {src.name}")
                dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(src, dest)
        res = run_tests(root, str(Path(python).absolute()), ["unit_tests"], timeout=300)
    return {k: res[k] for k in ("tests", "passed", "failures", "errors", "skipped", "passed_cases", "output_tail")}


def all_pass(t: dict) -> bool:
    return t["tests"] > 0 and t["passed"] == t["tests"]
