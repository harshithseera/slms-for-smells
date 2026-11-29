"""Run sets: stable run ids, resume, and a check that every run in a set used the same setup.

results/runs/<set>/
  set.json                              fingerprints of the config, pipeline code and projects
  <project>__<mode>__r<repeat>/         one run (summary.json is written last)
  _failed/<run_id>.<n>/                 attempts that did not complete (kept, never scored)

A run is complete once the generator has finished, even if the model's code is missing,
invalid or wrong: model failures are results. Only attempts stopped by an infrastructure
or pipeline error, or interrupted, are repeated.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Iterator

from smells.config import REPO_ROOT
from smells.core.design_parser import Project

FAILED_DIR = "_failed"
PIPELINE_DIRS = ("core", "generation")  # everything that can change what a model sees or what is kept
CONFIG_KEYS = ("models", "in_loop", "judge", "gates")
IGNORED = {"__pycache__", ".pytest_cache", ".DS_Store"}
SET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class RunSetMismatch(RuntimeError):
    pass


def run_id(project: str, mode: str, repeat: int) -> str:
    return f"{project}__{mode}__r{repeat}"


def schedule(projects: list[str], modes: list[str], repeats: int) -> Iterator[tuple[int, str, str]]:
    """(repeat, project, mode): finish one repeat before the next; rotate the mode order per repeat."""
    for r in range(1, repeats + 1):
        k = (r - 1) % len(modes)
        for project in projects:
            for mode in modes[k:] + modes[:k]:
                yield r, project, mode


def _hash_files(root: Path, suffixes: tuple[str, ...] | None = None) -> str:
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or IGNORED & set(rel.parts) or p.suffix == ".pyc":
            continue
        if suffixes and p.suffix not in suffixes:
            continue
        h.update(rel.as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:16]


def fingerprint(cfg: dict) -> dict[str, str]:
    config = json.dumps({k: cfg.get(k) for k in CONFIG_KEYS}, sort_keys=True, default=str)
    out = {"config": hashlib.sha256(config.encode()).hexdigest()[:16]}
    for d in PIPELINE_DIRS:
        out[f"code:{d}"] = _hash_files(REPO_ROOT / "src" / "smells" / d, (".py", ".md"))
    return out


def open_run_set(runs_dir: Path, name: str, cfg: dict, projects: list[Project]) -> Path:
    """Create <runs_dir>/<name>/set.json, or check that the current setup matches it.
    Projects can be added later. Returns the set's folder."""
    if not SET_NAME.fullmatch(name):  # the full name, so it cannot point outside runs_dir
        raise ValueError(f"invalid run set name {name!r}: start with a letter or digit, then use "
                         "letters, digits, '_', '-' and '.'")
    set_dir = Path(runs_dir) / name
    now = {**fingerprint(cfg), **{f"project:{p.name}": _hash_files(p.root) for p in projects}}
    path = set_dir / "set.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    changed = sorted(k for k in now if k in saved and saved[k] != now[k])
    if changed:
        raise RunSetMismatch(f"run set {name!r} was started with a different setup "
                             f"(changed: {', '.join(changed)}). Use a new set name.")
    if now.keys() - saved.keys():
        set_dir.mkdir(parents=True, exist_ok=True)
        write_json(path, {**saved, **now})
    return set_dir


def write_json(path: Path, data: dict) -> None:
    """Write through a temporary file, so an interrupted write never looks like a finished one."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, default=str))
    tmp.replace(path)


def read_summary(run_dir: Path) -> dict | None:
    path = Path(run_dir) / "summary.json"
    return json.loads(path.read_text()) if path.exists() else None


def is_complete(summary: dict | None) -> bool:
    return bool(summary) and summary.get("outcome") == "complete"


def needs_scoring(summary: dict) -> bool:
    """Generation finished, but the tests or quality checks did not run (or crashed)."""
    return any(not summary.get(k) or "error" in summary[k] for k in ("quality", "tests"))


def archive_attempt(run_dir: Path) -> Path:
    """Move an unfinished attempt out of the way. Its logs are kept."""
    run_dir = Path(run_dir)
    failed = run_dir.parent / FAILED_DIR
    failed.mkdir(exist_ok=True)
    n = 1
    while (dest := failed / f"{run_dir.name}.{n}").exists():
        n += 1
    run_dir.rename(dest)
    return dest
