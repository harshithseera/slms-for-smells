"""Automatic acceptance checks for a benchmark project (there is no human review).

  python bench/projects/check_project.py <projects_dir> <name>

1. DevBench layout loads; every file in code_file_DAG exists in the reference implementation.
2. The reference implementation passes 100% of the hidden unit tests (Method B's test runner).
3. The class diagram fits Method A's adapter context (<= ~3,000 tokens).
4. If bench_meta.json lists planted smells, Method A's rules (smell_rules) find every one in the diagram.
5. Tests import only names listed under "## Public API" in the PRD (so restructuring is not penalised).
Exit code 0 only if every check passes.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))
import run as R  # noqa: E402
import dad  # noqa: E402


def public_api(prd: str) -> set[str] | None:
    m = re.search(r"^## Public API\s*\n(.*?)(?=^## |\Z)", prd, re.S | re.M)
    return set(re.findall(r"`([A-Za-z_][\w.]*)", m.group(1))) if m else None


def test_imports(tests_dir: Path) -> set[str]:
    names = set()
    for f in tests_dir.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                names |= {f"{n.module}.{a.name}" for a in n.names} | {a.name for a in n.names}
    return names


def check(projects_dir: Path, name: str) -> list[str]:
    errors = []
    p = R.load_project(projects_dir, name)
    for f in p.source_files():
        if not (p.root / f).is_file():
            errors.append(f"missing reference file {f}")
    t = R.tests_runner.run_tests(p, p.root, R.load_config(None))
    if not t["tests"] or t["passed"] != t["tests"]:
        errors.append(f"reference passes {t['passed']}/{t['tests']} tests: {t.get('failed_cases', [])[:5]} {t['output_tail'][-400:]}")
    diagram = dad.diagram_of(p.uml_class)
    if len(diagram) / 3.2 > 3000:
        errors.append(f"diagram too long for Method A's adapter (~{len(diagram) / 3.2:.0f} tokens)")
    meta_p = p.root / "bench_meta.json"
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
    found = {(x["smell"], x["class"]) for x in dad.detect_rules(diagram)["design"]["items"]}
    found |= {(x["smell"], x["class"]) for x in dad.detect_rules(diagram)["code"]["items"]}
    for s in meta.get("planted", []):
        if (s["smell"], s["class"]) not in found:
            errors.append(f"planted smell not found by smell_rules: {s}")
    api = public_api(p.prd)
    if meta.get("planted") and api is None:
        errors.append('PRD has no "## Public API" section')
    if api is not None:
        pkg_mods = {Path(f).with_suffix("").as_posix().replace("/", ".") for f in p.source_files()}
        bad = sorted(n for n in test_imports(p.root / p.unit_tests_dir)
                     if "." not in n and n not in api and n not in {m.split(".")[-1] for m in pkg_mods}
                     and not any(n == m or n.startswith(m + ".") for m in pkg_mods) and n[0].isupper())
        if bad:
            errors.append(f"tests import names outside the Public API: {bad}")
    print(f"{name}: tests {t['passed']}/{t['tests']}, diagram ~{len(diagram) / 3.2:.0f} tok, "
          f"rules found {sorted(found)}")
    return errors


if __name__ == "__main__":
    errs = check(Path(sys.argv[1]).resolve(), sys.argv[2])
    for e in errs:
        print("FAIL:", e)
    print("OK" if not errs else f"{len(errs)} problem(s)")
    sys.exit(1 if errs else 0)
