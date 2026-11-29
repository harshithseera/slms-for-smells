"""Method A for the benchmark: design smell detection on the class diagram -> Design Advisory Document.

Method A's own code is reused unchanged: prompts, parsing and rules from method_a/files/smell_rules.py,
and the SLM call, filtering, DAD table and code checks from method_a/dad_pipeline.ipynb. The notebook's
function definitions are loaded without running its cells (see `_load_notebook`).

Detectors (all read only the Mermaid class diagram):
  slm    Method A: fine-tuned Qwen2.5-1.5B + LoRA adapters (GPU), median latency/energy of 3 calls
  rules  smell_rules.analyze_design / analyze_code: the rule baseline ("oracle" in Method A)
  llm    the writer LLM itself, with the same system prompts (Method A's Gemini-detector control)
"""
from __future__ import annotations

import ast
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / "method_a"
sys.path.insert(0, str(A / "files"))
import smell_rules  # noqa: E402

KINDS = ("design", "code")
NB: dict = {}


def _keep(node, names: set[str]) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return node.name in names
    if isinstance(node, ast.Assign):
        tg = [t for t in node.targets if isinstance(t, (ast.Name, ast.Tuple))]
        ids = {n.id for t in tg for n in ast.walk(t) if isinstance(n, ast.Name)}
        return bool(ids & names)
    return False


def _load_notebook() -> dict:
    """Function/constant definitions from the notebook cells, executed without their top-level code."""
    if NB:
        return NB
    cells = ["".join(c["source"]) for c in json.loads((A / "dad_pipeline.ipynb").read_text())["cells"]]
    wanted = {
        4: {"section", "parse_tables", "DESIGN_REF", "CODE_REF", "CODE_SEV", "REF", "TRAINED"},
        6: {"ADAPTER_VERSION", "BASE", "ADAPTER_CTX", "BASE_CTX", "MAX_NEW", "V1_PROMPTS", "PROBE",
            "_model", "_tok", "prompt_for", "_load", "_run", "_stub_response"},
        10: {"EnergyMeter", "parse_and_filter"},
        14: {"SEV_ORDER", "esc", "design_evidence", "build_dad"},
        16: {"GENERIC_NUDGE_TEXT"},
        18: {"_nparams", "_class_graph_and_info", "ast_and_coverage_metrics", "PY_PRIMS", "PY_NUMS",
             "check_smell_persisted"},
    }
    import collections, os, subprocess  # noqa: F401  (names the notebook code expects)
    import networkx as nx  # noqa: F401
    from radon.complexity import cc_visit
    from radon.metrics import mi_visit
    NB.update(json=json, re=re, os=os, time=time, statistics=statistics, smell_rules=smell_rules, nx=nx,
              ast=ast, cc_visit=cc_visit, mi_visit=mi_visit, STUB=False,
              defaultdict=collections.defaultdict, subprocess=subprocess, sys=sys,
              DESIGN_SKILL=(A / "detect-design-smells/skills/design_skill.md").read_text(encoding="utf-8"),
              CODE_SKILL=(A / "detect-code-smells/skills/code_skill.md").read_text(encoding="utf-8"))
    for i, names in wanted.items():
        src = cells[i].replace("%%writefile mcp_server.py\n", "")
        body = [n for n in ast.parse(src).body if _keep(n, names)]
        missing = names - {getattr(n, "name", None) for n in body} - {
            t.id for n in body if isinstance(n, ast.Assign) for tt in n.targets for t in ast.walk(tt) if isinstance(t, ast.Name)}
        assert not missing, f"notebook cell {i} no longer defines {missing}"
        exec(compile(ast.Module(body, []), f"<dad_pipeline cell {i}>", "exec"), NB)
    return NB


def diagram_of(uml_class_md: str) -> str:
    m = re.search(r"```mermaid\s*(.*?)```", uml_class_md, re.S)
    return (m.group(1) if m else uml_class_md).strip()


def _filter(raw: str, kind: str, diagram: str) -> dict:
    items, obj, status, dropped = NB["parse_and_filter"](raw, kind, set(smell_rules.diagram_classes(diagram)))
    return dict(raw=raw, items=items, parsed_obj=obj, status=status, dropped=dropped)


def detect_slm(diagram: str, adapters: dict[str, str], repeats: int = 3, stub: bool = False) -> dict:
    """Method A's fine-tuned detectors, exactly as the notebook's MCP server runs them."""
    nb = _load_notebook()
    nb["STUB"] = stub
    nb["ADAPTERS"] = adapters
    if not stub and not nb["EnergyMeter"]._nvml_ready:
        nb["EnergyMeter"].init(calibrate_s=2.0)
    out = {}
    for kind in KINDS:
        lats, net, best = [], [], None
        for _ in range(1 if stub else repeats):
            t0 = time.perf_counter()
            with nb["EnergyMeter"]() as em:
                rec = _filter(nb["_run"](kind, diagram, "finetuned", False, False), kind, diagram)
                if rec["status"] != "ok":  # one sampled retry, as in the notebook
                    rec = _filter(nb["_run"](kind, diagram, "finetuned", False, True), kind, diagram)
            lats.append(time.perf_counter() - t0)
            if em.net_j is not None:
                net.append(em.net_j)
            best = best if best and best["status"] == "ok" else rec
        out[kind] = dict(best, latency_s=round(statistics.median(lats), 3),
                         energy_net_j=round(statistics.median(net), 3) if net else None)
    return out


def detect_rules(diagram: str) -> dict:
    a = smell_rules.analyze_design(diagram)
    items = [dict(x, severity=smell_rules.design_severity(x["smell"], x["class"], a)) for x in a["smells"]]
    return {"design": dict(raw=json.dumps(a), items=items, parsed_obj=a, status="ok", latency_s=0.0),
            "code": dict(raw="", items=smell_rules.analyze_code(diagram), parsed_obj=None, status="ok", latency_s=0.0)}


def detect_llm(chat, diagram: str) -> dict:
    """The writer as detector. `chat(system, user, max_tokens) -> (text, tokens_in, tokens_out, latency_s)`."""
    _load_notebook()
    out = {}
    for kind in KINDS:
        system = smell_rules.DESIGN_SYSTEM_REASONED if kind == "design" else smell_rules.CODE_SYSTEM
        text, tin, tout, lat = chat(system, diagram, 768 if kind == "design" else 384)
        out[kind] = dict(_filter(text, kind, diagram), latency_s=round(lat, 3), tokens_in=tin, tokens_out=tout)
    return out


def build_dad(det: dict, source: str) -> str:
    nb = _load_notebook()
    return nb["build_dad"](det["design"]["items"], det["code"]["items"], source,
                           design_obj=det["design"].get("parsed_obj"))


def unresolved(det: dict, files: dict[str, str], diagram: str) -> list[dict]:
    """DAD findings that still hold in the generated code (Method A's persistence check, all files joined)."""
    nb = _load_notebook()
    src = "\n\n".join(files.values())
    _, ctx = nb["ast_and_coverage_metrics"](src, smell_rules.parse(diagram))
    if ctx is None:
        return []
    return [dict(f, kind=k) for k in KINDS for f in det[k]["items"] if nb["check_smell_persisted"](k, f, ctx)]


def dad_findings(items: list[dict], files: dict[str, str], design_ref=None) -> list[dict]:
    """Unresolved DAD rows as repair findings in Method B's format (file + target), located by AST."""
    nb = _load_notebook()
    where: dict[str, str] = {}
    for path, code in files.items():
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef):
                where.setdefault(n.name, path)
    out = []
    for f in items:
        cl = f["class"]
        if cl not in where:
            continue
        member = f.get("method") or f.get("attribute")
        ref = (nb["DESIGN_REF"] if f["kind"] == "design" else nb["CODE_REF"]).get(f["smell"], ("", ""))
        out.append({"smell": f"design advisory: {f['smell']}", "file": where[cl],
                    "target": f"{cl}.{member}" if f.get("method") else cl,
                    "evidence": " ".join(x.rstrip(".") + "." for x in ("Still present after generation", ref[0], f.get("reason")) if x),
                    "fix": ref[1]})
    return out
