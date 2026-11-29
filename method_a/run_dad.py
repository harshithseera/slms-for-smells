"""Run dad_pipeline.ipynb headless (no Colab), in stages, with checkpoints.

The notebook stays the single source of truth: its cells are executed as-is, with only the
Colab-specific bits patched (secret, top-level await, %%writefile). Run from method_a/.

  DAD_STAGE=detect  SLM detectors only (GPU, no Gemini key needed) -> $DAD_ART/DET_slm.json
  DAD_STAGE=all     everything; reuses DET_slm.json, DET_all.json and finished generations

Gemini backend switch (one variable, read natively by google-genai):
  GOOGLE_GENAI_USE_VERTEXAI=true   Vertex AI: GOOGLE_CLOUD_PROJECT + GOOGLE_CLOUD_LOCATION with
                                   GOOGLE_APPLICATION_CREDENTIALS (service-account JSON) or gcloud ADC;
                                   or GOOGLE_API_KEY alone for Vertex express mode
  unset/false                      Gemini API key in GEMINI_API_KEY
Other env: DAD_ART (output dir, default artifacts), DAD_STUB=1 (fake models), DAD_N_RUNS (override N_RUNS).
Progress lines start with "@@".
"""
import json, os, re, sys, time

STAGE = os.environ.get("DAD_STAGE", "all")
RESUME_FROM = os.environ.get("DAD_RESUME_FROM")  # e.g. /kaggle/input: earlier run's output to resume from
cells =["".join(c["source"]) for c in json.load(open("dad_pipeline.ipynb", encoding="utf-8"))["cells"]]
g = {"__name__": "__dad__"}


def log(msg):
    print(f"@@ {time.strftime('%H:%M:%S')} {msg}", flush=True)


def sub(text, old, new, regex=False):
    """Replace exactly one occurrence, so a changed notebook fails loudly instead of silently."""
    n = len(re.findall(old, text, flags=re.M)) if regex else text.count(old)
    assert n == 1, f"patch target found {n} times: {old!r}"
    return re.sub(old, new, text, flags=re.M) if regex else text.replace(old, new)


def run(code, label):
    log(f"start {label}")
    t0 = time.time()
    exec(compile(code, f"<{label}>", "exec"), g)
    log(f"done {label} ({time.time() - t0:.0f}s)")


VERTEX = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("1", "true")


def gemini_client():
    """Gemini client for the backend chosen by GOOGLE_GENAI_USE_VERTEXAI; None if no credentials are set."""
    from google import genai
    if VERTEX:  # project/location/credentials come from the environment
        assert os.environ.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_CLOUD_PROJECT"), \
            "Vertex on: set GOOGLE_CLOUD_PROJECT (+ GOOGLE_CLOUD_LOCATION, credentials) or GOOGLE_API_KEY (express mode)"
        return genai.Client(vertexai=True)
    key = os.environ.get("GEMINI_API_KEY")
    return genai.Client(api_key=key) if key else None


def save_json(obj, path):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(path + ".tmp", path)


# cell 2: config
c = cells[2]
c = sub(c, r"^STUB\s*=.*$", 'STUB = os.environ.get("DAD_STUB") == "1"', regex=True)
c = sub(c, r"^N_RUNS\s*=.*$", 'N_RUNS = int(os.environ.get("DAD_N_RUNS", "5"))', regex=True)
c = sub(c, r"^ART\s*=.*$", 'ART = os.environ.get("DAD_ART", "artifacts")', regex=True)
run(c, "config")
ART, STUB = g["ART"], g["STUB"]
if RESUME_FROM:  # copy checkpoints of an earlier (possibly killed) run into ART, never overwriting
    import shutil
    for root, _, files in os.walk(RESUME_FROM):
        for fn in files:
            rel = "gen/" + fn if os.path.basename(root) == "gen" else fn
            if (fn.startswith("DET_") and fn.endswith(".json")) or rel.startswith("gen/") or re.fullmatch(r".+_r\d+\.py", fn):
                dst = os.path.join(ART, rel)
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(os.path.join(root, fn), dst)
    log(f"resume: copied checkpoints from {RESUME_FROM}")
g["gemini_client"] = gemini_client
if STAGE == "all" and not STUB:
    assert gemini_client() is not None, "stage 'all' needs Gemini credentials (see GOOGLE_GENAI_USE_VERTEXAI above)"

run(cells[4], "skills")
with open("mcp_server.py", "w", encoding="utf-8") as f:  # cell 6 is a %%writefile cell
    f.write(sub(cells[6], "%%writefile mcp_server.py\n", ""))
run(cells[8], "projects")

# cell 10: detectors. Split around the top-level await so the SLM part can be checkpointed.
c = sub(cells[10],
        '    from google.colab import userdata\n    client = genai.Client(api_key=userdata.get("MidSub"))',
        '    client = gemini_client()')
c = sub(c, 'if "gemini_detector_dad" in ACTIVE_CONDITIONS:',
        'if "gemini_detector_dad" in ACTIVE_CONDITIONS and (STUB or client is not None):')
# per-project checkpoint inside the SLM loop: skip finished projects, save after each one
c = sub(c, '                for pid in PROJECTS:\n                    diagram = txt(',
        '                for pid in PROJECTS:\n                    if pid in _SLM_DONE: continue\n                    diagram = txt(')
c = sub(c, 'print(f"SLM done: {pid}")', 'print(f"@@ SLM done: {pid}", flush=True); _ckpt(pid)')
pre, post = c.split("await run_mcp_detectors()\n")
run(pre, "detector setup")

slm_p, all_p, part_p = f"{ART}/DET_slm.json", f"{ART}/DET_all.json", f"{ART}/DET_slm_partial.json"
g["_SLM_DONE"] = json.load(open(part_p, encoding="utf-8")) if os.path.exists(part_p) else {}
for pid, rec in g["_SLM_DONE"].items():
    g["DET"][pid].update(rec)


def _ckpt(pid):
    g["_SLM_DONE"][pid] = {m: v for m, v in g["DET"][pid].items() if m != "diagram"}
    save_json(g["_SLM_DONE"], part_p)


g["_ckpt"] = _ckpt
if os.path.exists(all_p):
    g["DET"].update(json.load(open(all_p, encoding="utf-8")))
    log(f"reused {all_p}")
else:
    if os.path.exists(slm_p):
        g["DET"].update(json.load(open(slm_p, encoding="utf-8")))
        log(f"reused {slm_p}")
    else:
        run("asyncio.run(run_mcp_detectors())", "SLM detectors")
        save_json(g["DET"], slm_p)
        log(f"saved {slm_p}")
    run(post, "oracle / gemini detector / misleading")
    gem = [g["DET"][p].get("gemini", {}).get(k, {}).get("raw") for p in g["PROJECTS"] for k in ("design", "code")]
    if all(gem) and STAGE == "all":  # only cache once every Gemini detector call returned text
        save_json(g["DET"], all_p)

run(cells[12], "detection quality")
if STAGE == "detect":
    log("ALL DONE (detect stage)")
    sys.exit(0)

run(cells[14], "build DADs")

# cell 16: generation, resumable per (project, condition, run)
pre, post = cells[16].split("tasks = [", 1)
run(pre, "generation setup")
run('''
os.makedirs(f"{ART}/gen", exist_ok=True)
_run_one_nb = run_one
def run_one(pid, cond, run):
    rp = f"{ART}/gen/{pid}_{cond}_r{run}.json"
    if os.path.exists(rp) and os.path.exists(f"{ART}/{pid}_{cond}_r{run}.py"):
        return json.load(open(rp, encoding="utf-8"))
    rec = _run_one_nb(pid, cond, run)
    if rec["llm_out_tok"] or STUB:  # failed calls are not cached, so a rerun retries them
        with open(rp + ".tmp", "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.replace(rp + ".tmp", rp)
    return rec
''', "resume wrapper")
run("tasks = [" + post, "generation")
fails = [r for r in g["GEN"] if not r["llm_out_tok"]] if not STUB else []
if fails:
    log(f"{len(fails)}/{len(g['GEN'])} generations failed (quota/network?); rerun to retry only those")
    sys.exit(3)

run(cells[18], "quality metrics")
run(cells[20], "statistics + export")
log("ALL DONE")
