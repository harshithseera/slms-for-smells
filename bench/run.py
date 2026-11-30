"""Benchmark runner: repeats x projects (fixed order) x writers (side by side) x conditions. Resumable.

  python bench/run.py dad [--fake]                 Method A's SLM on every diagram (GPU, once per project)
  python bench/run.py run [--pilot] [--writers vertex,nim] [--projects a,b] [--repeats 1] [--fake]

Order: for each repeat, for each project, every writer runs; the next project starts only when all
writers have finished this one, so a partial run still compares the writers on the same projects.

Conditions. The generation prompt is Method B's per-file prompt in every condition; only the extra
guidance differs. Repair conditions start from another condition's code (paired comparison).
  baseline      no guidance
  nudge         Method A's generic "avoid these smells" text, no detection
  A             DAD from Method A's fine-tuned SLM
  llm_dad       DAD from the writer itself, same detector prompts (LLM-only version of A)
  rules_dad     DAD from smell_rules (no SLM)
  B             baseline code -> Method B's scan (rules + gates + 7b judge) -> one repair round
  llm_review    baseline code -> the writer reviews each file, same 8 smell definitions -> one repair round
  rules_repair  baseline code -> every rule/gate candidate, no SLM -> one repair round
  AB            A's code -> Method B's scan -> one repair round (the two methods stacked)
  ABi           A's code -> Method B's scan + the DAD rows still unresolved in the code -> one repair round

Output: runs/<writer>/<project>/r<k>/<condition>/{code/, run.json, events.jsonl}. run.json marks a
condition done; a failure writes error.json and the condition is retried on the next invocation.
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import re
import shutil
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue

BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCH.parent / "method_b" / "src"))

import yaml  # noqa: E402

import dad  # noqa: E402
from smells.config import load_config  # noqa: E402
from smells.core.codegen import UnitGenerator, WriteOutcome  # noqa: E402
from smells.core.design_parser import load_project  # noqa: E402
from smells.core.models import ChatResult, FakeChatModel, OpenAICompatClient  # noqa: E402
from smells.core.runlog import RunLog  # noqa: E402
from smells.core.skills import skill_for  # noqa: E402
from smells.core.workspace import prepare_workspace, summarize_code  # noqa: E402
from smells.eval import repair as brep  # noqa: E402
from smells.eval import tests_runner  # noqa: E402
from smells.eval.scan import collect_files, scan  # noqa: E402

tests_runner.VENVS = BENCH / ".venvs"  # keep Method B's folder untouched
tests_runner.REF_CACHE = BENCH / "runs" / "reference_tests.json"
_venv_lock, _make_venv = threading.Lock(), tests_runner.project_python


def _project_python_locked(project, cfg):  # threads must not build the same per-project venv at once
    with _venv_lock:
        return _make_venv(project, cfg)


tests_runner.project_python = _project_python_locked

GEN = {"baseline": None, "nudge": "nudge", "A": "slm", "llm_dad": "llm", "rules_dad": "rules"}
REPAIR = {"B": ("baseline", "slm"), "llm_review": ("baseline", "llm"), "rules_repair": ("baseline", "rules"),
          "AB": ("A", "slm"), "ABi": ("A", "slm+dad")}
DAD_TEXT = ("Here is the Design Advisory Document (DAD) containing identified smells:\n{dad}\n\n"
            "Use the DAD to improve the code and avoid the listed flaws.")  # Method A's wording


def log(msg: str) -> None:
    print(f"@@ {time.strftime('%H:%M:%S')} {msg}", flush=True)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str))
    tmp.replace(path)


# ------------------------------------------------------------------ models


class Limiter:
    """Minimum spacing between one writer's requests, shared by all its threads."""

    def __init__(self, seconds: float):
        self.s, self.lock, self.last = seconds, threading.Lock(), 0.0

    def wait(self) -> None:
        with self.lock:
            d = self.s - (time.monotonic() - self.last)
            if d > 0:
                time.sleep(d)
            self.last = time.monotonic()


def close_fence(r: ChatResult) -> ChatResult:
    """Close a code block the writer left open (Nemotron did in ~1 of 4 replies); same for every writer."""
    if (r.text or "").count("```") % 2 == 1:
        r.text = r.text.rstrip() + "\n```"
    return r


def transient(e: Exception) -> bool:
    """Network errors (no HTTP status, e.g. a failed OAuth token refresh) and 429/5xx are retried."""
    code = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
    return code is None or code in (429, 500, 502, 503, 504)


class OpenAIWriter(OpenAICompatClient):
    def __init__(self, cfg: dict, limiter: Limiter):
        super().__init__(cfg)
        self.limiter = limiter

    def chat(self, messages, tools=None, json_mode=False):
        for attempt in range(4):  # Method B's client already retries 429/5xx; this adds connection errors
            self.limiter.wait()
            try:
                return close_fence(super().chat(messages, tools, json_mode))
            except Exception as e:
                if attempt == 3 or not transient(e):
                    raise
                time.sleep(10 * (attempt + 1))


class GenAIWriter:
    """google-genai behind Method B's ChatModel interface. Vertex or API key comes from the environment."""

    def __init__(self, cfg: dict, limiter: Limiter):
        from google import genai
        self.cfg, self.name, self.limiter = cfg, cfg["model"], limiter
        self.client = genai.Client()

    def chat(self, messages, tools=None, json_mode=False):
        from google.genai import types
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system") or None
        contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                                  parts=[types.Part(text=m.get("content") or " ")])
                    for m in messages if m["role"] != "system"]
        conf = types.GenerateContentConfig(
            system_instruction=system, temperature=self.cfg["temperature"],
            max_output_tokens=self.cfg["max_tokens"], thinking_config=types.ThinkingConfig(thinking_budget=0))
        retries = self.cfg.get("max_retries", 6)
        for attempt in range(retries + 1):
            self.limiter.wait()
            t0 = time.perf_counter()
            try:
                r = self.client.models.generate_content(model=self.name, contents=contents, config=conf)
                break
            except Exception as e:
                if attempt == retries or not transient(e):
                    raise
                time.sleep(min(2 ** attempt * 2, 120))
        u = r.usage_metadata
        return close_fence(ChatResult(text=r.text or "", tokens_in=u.prompt_token_count or 0,
                          tokens_out=u.candidates_token_count or 0, latency_s=time.perf_counter() - t0,
                          model=getattr(r, "model_version", None) or self.name))


def is_quota(e: Exception) -> bool:
    code = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
    return code == 429


class Writers:
    """One client per thread (Method B's client keeps per-call state); one limiter per writer."""

    def __init__(self, cfg: dict, names: list[str], fake: bool):
        self.cfg, self.fake = cfg, fake
        self.wcfg = {n: {**cfg["writer_defaults"], **cfg["writers"][n]} for n in names}
        self.limiters = {n: Limiter(0 if fake else c.get("min_interval_s", 0)) for n, c in self.wcfg.items()}
        for n, c in self.wcfg.items():
            assert fake or c["model"] != "TODO", f"set writers.{n}.model in config.yaml"

    def get(self, name: str, project=None):
        if self.fake:
            return FakeChatModel(fake_writer(project), name=f"fake-{name}")
        c = self.wcfg[name]
        return (GenAIWriter if c["provider"] == "genai" else OpenAIWriter)(c, self.limiters[name])


def simple_chat(llm):
    """(system, user, max_tokens) -> (text, tokens_in, tokens_out, latency_s), for the DAD detector."""
    def chat(system, user, max_tokens):
        r = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": user}])
        return r.text, r.tokens_in, r.tokens_out, r.latency_s
    return chat


class SLMPool:
    """Method B's 7b judge: one Ollama server per GPU; a scan holds one server exclusively, so its GPU
    energy can be measured. ponytail: one scan per GPU at a time; batch requests if this is the bottleneck."""

    def __init__(self, cfg: dict, fake: bool):
        jc = cfg["judge_code"]
        urls = os.environ.get("BENCH_JUDGE_URLS", "").split(",") if os.environ.get("BENCH_JUDGE_URLS") else jc["base_urls"]
        self.q: Queue = Queue()
        for gpu, url in enumerate(urls):  # server i runs on GPU i (see jobs/ada_bench.sh)
            self.q.put((gpu, url))
        self.cfg, self.fake = jc, fake

    def scan(self, bcfg: dict, code_dir: Path, out: Path) -> dict:
        gpu, url = self.q.get()
        try:
            slm = (FakeChatModel(lambda *a: '{"findings": []}', name="fake-judge") if self.fake
                   else OpenAICompatClient({**self.cfg, "base_url": url}))
            with GpuMeter(None if self.fake else gpu) as em:
                res = scan(bcfg, code_dir, use_slm=True, slm=slm, out=out)
            res["slm"]["energy_net_j"], res["slm"]["gpu"] = em.net_j, gpu
            write_json(out, res)
            return res
        finally:
            self.q.put((gpu, url))


class GpuMeter:
    """NVML energy for one GPU minus idle draw (Method A's EnergyMeter, per device)."""

    idle_w: dict = {}

    def __init__(self, gpu):
        self.gpu, self.net_j = gpu, None

    def _read(self):
        import pynvml
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(self.gpu)
        return pynvml.nvmlDeviceGetTotalEnergyConsumption(h) / 1000.0

    def __enter__(self):
        self.t0, self.e0 = time.perf_counter(), None
        if self.gpu is None:
            return self
        try:
            if self.gpu not in self.idle_w:
                e0 = self._read()
                time.sleep(2)
                self.idle_w[self.gpu] = (self._read() - e0) / 2
            self.e0 = self._read()
        except Exception:
            self.e0 = None
        return self

    def __exit__(self, *exc):
        if self.e0 is not None:
            dt = time.perf_counter() - self.t0
            self.net_j = round(max(0.0, self._read() - self.e0 - self.idle_w[self.gpu] * dt), 2)


# ------------------------------------------------------------------ conditions


def cost(**kw) -> dict:
    return {"calls": 0, "tokens_in": 0, "tokens_out": 0, "seconds": 0.0, **kw}


def syntax_check(retries: list):
    """on_write hook, same for every condition and writer: a file that does not parse gets one rewrite with
    the error message; a second failure is kept as the model's own failure."""
    def on_write(code: str, attempt: int) -> WriteOutcome:
        try:
            ast.parse(code)
        except SyntaxError as e:
            if attempt == 0:
                retries.append(e.msg)
                return WriteOutcome(f"The file does not parse: SyntaxError: {e.msg} (line {e.lineno}). "
                                    "Reply with the complete corrected file.", False)
        return WriteOutcome("Saved.", True)
    return on_write


def generate(project, llm, extra: str, out: Path) -> dict:
    code_dir = prepare_workspace(project, out / "code")
    rl = RunLog(out / "events.jsonl", out.name, project.name, out.name)
    gen = UnitGenerator(llm, project, {"use_tools": False}, rl, max_turns=4)
    written, c, gave_up, retries = {}, cost(), [], []
    for path in project.source_files():
        ur = gen.generate(path, written, syntax_check(retries), extra)
        written[path] = ur.code
        (code_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (code_dir / path).write_text(ur.code)
        c["calls"] += ur.llm_calls
        c["tokens_in"] += ur.tokens_in
        c["tokens_out"] += ur.tokens_out
        c["seconds"] += ur.llm_s
        if ur.gave_up or not ur.code.strip():
            gave_up.append(path)
    rl.close()
    return {"llm": c, "files_without_code": gave_up, "syntax_retries": len(retries)}


REVIEW = """Review `{path}` for the code smells defined below. Report only real instances in this file.

{definitions}

Other files of the project (signatures only, for cross-file smells):
{context}

Content of `{path}`:
```python
{code}
```

Reply with only a JSON array, no prose. Each item:
{{"smell": "<one of: {ids}>", "target": "<function or Class.method in this file>", "severity": "low|medium|high",
  "evidence": "<one sentence>", "fix": "<one sentence>"}}
Reply [] if there are none."""


def llm_review(llm, files: dict[str, str], bcfg: dict) -> tuple[list[dict], dict]:
    """The writer as code reviewer: Method B's 8 smell definitions, one call per file, same severity filter."""
    from smell_rules import extract_obj
    ids = bcfg["in_loop"]["judges"] + bcfg["in_loop"]["static_only_smells"]
    defs = "\n\n".join(skill_for(s).section for s in ids)
    keep = set(bcfg["in_loop"]["report_severities"])
    findings, c = [], cost()
    for path, code in sorted(files.items()):
        if not code.strip():
            continue
        ctx = "\n".join(summarize_code(p, s) for p, s in files.items() if p != path) or "(none)"
        r = llm.chat([{"role": "user", "content": REVIEW.format(path=path, definitions=defs, context=ctx, code=code,
                                                                  ids=", ".join(ids))}])
        c["calls"] += 1
        c["tokens_in"] += r.tokens_in
        c["tokens_out"] += r.tokens_out
        c["seconds"] += r.latency_s
        items = extract_obj(r.text or "")
        for f in items if isinstance(items, list) else []:
            if isinstance(f, dict) and f.get("smell") in ids and f.get("severity") in keep and f.get("target"):
                findings.append({"smell": f["smell"].replace("_", " "), "file": path, "target": str(f["target"]),
                                 "evidence": str(f.get("evidence", "")), "fix": str(f.get("fix", ""))})
    return findings, c


def repair(project, llm, src: Path, findings: list[dict], out: Path, bcfg: dict) -> dict:
    """Method B's one repair round (per-file fix + import check with one retry, else revert); no tests."""
    code_dir = out / "code"
    if code_dir.exists():
        shutil.rmtree(code_dir)
    shutil.copytree(src, code_dir)
    files = collect_files(code_dir)
    edits = []
    for path, fs in sorted(brep._findings_by_file(findings).items()):
        if path in files and files[path].strip():
            r = brep.repair_file(llm, path, files[path], fs, files)
            (code_dir / path).write_text(r.pop("code"))
            edits.append(r)
    brep._import_check(llm, code_dir, code_dir, edits, files, tests_runner.project_python(project, bcfg))
    c = cost(calls=sum(1 + e.get("format_retries", 0) + e.get("import_retries", 0) for e in edits),
             tokens_in=sum(e["tokens_in"] for e in edits), tokens_out=sum(e["tokens_out"] for e in edits),
             seconds=round(sum(e["latency_s"] for e in edits), 2))
    return {"llm": c, "findings_sent": len(findings), "edits": edits,
            "files_reverted": sum(str(e.get("status", "")).startswith("reverted") for e in edits)}


# ------------------------------------------------------------------ one project for one writer


class Runner:
    def __init__(self, cfg: dict, writers: Writers, pool: SLMPool, fake: bool):
        self.cfg, self.writers, self.pool, self.fake = cfg, writers, pool, fake
        self.bcfg = load_config(None)  # Method B's defaults: gates, judges, severities
        self.runs = BENCH / cfg["runs_dir"]
        self.exhausted: set[str] = set()

    def dad_for(self, project, writer: str, mode: str) -> tuple[str, dict, dict]:
        """(DAD text, detection record, detection cost) for mode slm | llm | rules."""
        diagram = dad.diagram_of(project.uml_class)
        if mode == "slm":
            det = json.loads((self.runs / "dad" / f"{project.name}.json").read_text())
            c = {"slm_s": sum(det[k]["latency_s"] for k in dad.KINDS),
                 "slm_energy_net_j": sum(det[k].get("energy_net_j") or 0 for k in dad.KINDS)}
        elif mode == "rules":
            det, c = dad.detect_rules(diagram), {}
        else:  # the writer as detector, once per project (temperature 0 in Method A; here the writer's own)
            p = self.runs / writer / project.name / "llm_dad.json"
            if not p.exists():
                write_json(p, dad.detect_llm(simple_chat(self.writers.get(writer, project)), diagram))
            det = json.loads(p.read_text())
            c = {"llm_detect_tokens_in": sum(det[k].get("tokens_in", 0) for k in dad.KINDS),
                 "llm_detect_tokens_out": sum(det[k].get("tokens_out", 0) for k in dad.KINDS)}
        return dad.build_dad(det, f"docs/UML_class.md of {project.name}"), det, c

    def gen_condition(self, project, writer, rep, cond) -> None:
        out = self.runs / writer / project.name / f"r{rep}" / cond
        mode, extra, info = GEN[cond], "", {}
        if mode == "nudge":
            extra = "Quality guidance:\n" + dad._load_notebook()["GENERIC_NUDGE_TEXT"]
        elif mode:
            text, _, info = self.dad_for(project, writer, mode)
            (out / "dad.md").parent.mkdir(parents=True, exist_ok=True)
            (out / "dad.md").write_text(text)
            extra = DAD_TEXT.format(dad=text)
        res = generate(project, self.writers.get(writer, project), extra, out)
        res["detect"] = info
        return res

    def repair_condition(self, project, writer, rep, cond) -> dict:
        base = self.runs / writer / project.name / f"r{rep}"
        src_cond, how = REPAIR[cond]
        src, out = base / src_cond / "code", base / cond
        llm = self.writers.get(writer, project)
        info: dict = {"source": src_cond}
        if how == "llm":
            findings, info["review"] = llm_review(llm, collect_files(src), self.bcfg)
        elif how == "rules":
            sres = scan(self.bcfg, src, use_slm=False, out=base / src_cond / "scan_rules.json")
            findings = brep.select_findings(sres, "rules")
        else:
            sres = json.loads((base / src_cond / "scan_slm.json").read_text())
            findings = brep.select_findings(sres, "slm")
            info["slm"] = {k: sres["slm"].get(k) for k in ("calls", "latency_s", "tokens_in", "tokens_out", "energy_net_j")}
            if how == "slm+dad":
                _, det, _ = self.dad_for(project, writer, "slm")
                left = dad.unresolved(det, collect_files(src), dad.diagram_of(project.uml_class))
                info["dad_unresolved"] = len(left)
                findings = findings + dad.dad_findings(left, collect_files(src))
        res = repair(project, llm, src, findings, out, self.bcfg)
        res.update(info)
        res["findings"] = [{k: f.get(k) for k in ("smell", "file", "target", "source")} for f in findings]
        return res

    def _do(self, project, writer, rep, cond, fn) -> bool:
        out = self.runs / writer / project.name / f"r{rep}" / cond
        if (out / "run.json").exists():
            return True
        if writer in self.exhausted:
            return False
        t0 = time.perf_counter()
        try:
            res = fn(project, writer, rep, cond)
        except Exception as e:
            if is_quota(e):
                self.exhausted.add(writer)
            write_json(out / "error.json", {"error": f"{type(e).__name__}: {e}", "quota": is_quota(e),
                                            "trace": traceback.format_exc()[-3000:]})
            log(f"FAIL {writer}/{project.name}/r{rep}/{cond}: {type(e).__name__}: {str(e)[:200]}")
            return False
        meta = {"writer": writer, "model": self.writers.wcfg[writer]["model"], "project": project.name,
                "repeat": rep, "condition": cond, "wall_s": round(time.perf_counter() - t0, 1),
                "date": time.strftime("%Y-%m-%d %H:%M")}
        write_json(out / "run.json", {**meta, **res})
        (out / "error.json").unlink(missing_ok=True)
        return True

    def project(self, project, writer: str, rep: int) -> None:
        """All conditions of one project for one writer: generations, then scans, then repairs."""
        base = self.runs / writer / project.name / f"r{rep}"
        with ThreadPoolExecutor(len(GEN)) as ex:
            ok = dict(zip(GEN, ex.map(lambda c: self._do(project, writer, rep, c, self.gen_condition), GEN)))
        for src in ("baseline", "A"):  # Method B's SLM scan, shared by the repair conditions that need it
            if ok[src] and not (base / src / "scan_slm.json").exists():
                self.pool.scan(self.bcfg, base / src / "code", base / src / "scan_slm.json")
        todo = [c for c, (src, _) in REPAIR.items() if ok[src]]
        with ThreadPoolExecutor(len(todo) or 1) as ex:
            list(ex.map(lambda c: self._do(project, writer, rep, c, self.repair_condition), todo))
        done = sum((base / c / "run.json").exists() for c in [*GEN, *REPAIR])
        log(f"{writer}/{project.name}/r{rep}: {done}/{len(GEN) + len(REPAIR)} conditions done")


# ------------------------------------------------------------------ fakes (pipeline tests, no models)


def fake_writer(project):
    """Writes the reference implementation; returns findings-free reviews and unchanged repairs."""
    def respond(messages, tools, json_mode):
        last = messages[-1]["content"]
        m = re.search(r"Implement `([^`]+)` now", last)
        if m:
            return "```python\n" + (project.root / m.group(1)).read_text() + "```"
        blocks = re.findall(r"```python\n(.*?)```", last, re.S)
        if "Refactor `" in last and blocks:  # the file itself is the last block (related code comes first)
            return "```python\n" + blocks[-1] + "```"
        return "[]"
    return respond


# ------------------------------------------------------------------ CLI


def load(args) -> tuple[dict, list]:
    cfg = yaml.safe_load((BENCH / "config.yaml").read_text())
    plist = cfg["pilot_projects"] if args.pilot else cfg["projects"]
    if args.projects:
        names = args.projects.split(",")
        plist = [p for p in cfg["projects"] + cfg["pilot_projects"] if p["name"] in names]
    projects = [load_project(BENCH / p["dir"], p["name"]) for p in plist]
    if args.runs_dir:
        cfg["runs_dir"] = args.runs_dir
    return cfg, projects


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["dad", "run"])
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--projects")
    ap.add_argument("--writers")
    ap.add_argument("--repeats", type=int)
    ap.add_argument("--runs-dir")
    ap.add_argument("--fake", action="store_true", help="fake models: tests the pipeline without GPUs or APIs")
    args = ap.parse_args()
    cfg, projects = load(args)
    runs = BENCH / cfg["runs_dir"]
    if args.cmd == "dad":
        if not args.projects:  # always include the pilot project
            projects += [load_project(BENCH / p["dir"], p["name"]) for p in cfg["pilot_projects"]]
        adapters = {k: str(BENCH.parent / "method_a" / v) for k, v in cfg["adapters"].items()}
        for p in projects:
            out = runs / "dad" / f"{p.name}.json"
            if not out.exists():
                write_json(out, dad.detect_slm(dad.diagram_of(p.uml_class), adapters, stub=args.fake))
                log(f"DAD SLM done: {p.name}")
        return
    names = args.writers.split(",") if args.writers else list(cfg["writers"])
    runner = Runner(cfg, Writers(cfg, names, args.fake), SLMPool(cfg, args.fake), args.fake)
    for rep in range(1, (args.repeats or cfg["repeats"]) + 1):
        for p in projects:
            with ThreadPoolExecutor(len(names)) as ex:
                list(ex.map(lambda w: runner.project(p, w, rep), names))
    log(f"ALL DONE (exhausted writers: {sorted(runner.exhausted) or 'none'})")


if __name__ == "__main__":
    main()
