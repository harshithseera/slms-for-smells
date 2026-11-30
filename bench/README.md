# Shared Benchmark (`bench/`)

A lightweight, unified evaluation harness comparing **Method A** (pre-generation design advisory via a fine-tuned Qwen2.5-1.5B-Instruct LoRA) and **Method B** (post-generation static + `qwen2.5-coder:7b` judge + single-round repair) on the same multi-file Python projects, large-model writers, prompts, and scoring rubric.

Neither `method_a/` nor `method_b/` is modified; `bench/` imports both directly.

---

## 1. Directory Structure

| File / Folder | Purpose |
|---|---|
| `config.yaml` | Defines the 2 writers (`vertex`: `gemini-3.5-flash-lite`, `nim`: `nvidia/nemotron-3.5-lightning-30b-a3b`), shared generation defaults (`temperature: 0.2`, `max_tokens: 16384`, thinking off), `qwen2.5-coder:7b` judge settings, 10 projects, 1 pilot project, and `repeats: 3`. |
| `dad.py` | Wraps Method A's `method_a/files/smell_rules.py` and `method_a/dad_pipeline.ipynb` (AST/diagram metrics, LoRA inference, DAD table formatting, persistence check) without running notebook cells or MCP servers. |
| `run.py` | Resumable benchmark runner (`dad` stage + `run` stage). Executes `repeats × projects × writers × conditions`, reusing Method B's `UnitGenerator`, `scan`, and `repair`. Includes fence-closing, transient network retries, and a single syntax-feedback rewrite on `SyntaxError`. |
| `score.py` | Resumable scorer writing `score.json` per condition and `runs/scores.csv`. Runs hidden unit tests, Method A AST/coverage rules (`rules_a`), Method B static rules (`rules_b`), PyExamine (`code-quality-analyzer==0.2.3`), and an LLM judge (with `--rejudge-frac 0.1` consistency sampling). |
| `analyze.py` | Reads `runs/` and produces `runs/analysis.md` + CSVs: per-condition means, paired bootstrap 95% CIs over projects, and detector precision/recall against diagram/code judge findings. |
| `jobs/ada_bench.sh` | SLURM job script for Ada (2 GPUs), launching one `ollama serve` instance per GPU in node-local `/scratch` for Method B's 7B judge. |
| `projects/` | `check_project.py` (automated acceptance gate), `fetch_devbench.sh` (fetches DevBench projects), `AUTHORING.md`, `devbench/` (git-ignored), and the 5 newly authored `spec_smells` projects. |
| `interim_results.md` | Tabulated summary of the first 388 scored conditions. |
| `keys.env.example` | Template for API keys (`keys.env` itself is git-ignored, `chmod 600`). |

---

## 2. Experimental Design

### Writers (2)
- **`vertex`**: `gemini-3.5-flash-lite` (Vertex AI)
- **`nim`**: `nvidia/nemotron-3.5-lightning-30b-a3b` (NVIDIA NIM, thinking disabled)

### Projects (10 reported, alternating groups + 1 pilot)
- **`clean_spec` (5):** `shop_orders` (Method B), `hone` (DevBench), `event_scheduler` (Method B), `readtime` (DevBench), `particle-swarm-optimization` (DevBench)
- **`spec_smells` (5, planted design smells):** `clinic_scheduling`, `warehouse_ops`, `course_portal`, `expense_ledger`, `fleet_dispatch`
- **Pilot (not reported):** `library_system`

### Conditions (10 per writer × project × repeat = 600 runs)
1. `baseline` — writer alone
2. `nudge` — generic "avoid smells" prompt instruction
3. `A` — Method A's 1.5B SLM design advisory (DAD) in generation prompt
4. `llm_dad` — large writer generates the DAD (LLM-only ablation of A)
5. `rules_dad` — Method A's static rules generate the DAD (no-SLM ablation of A)
6. `B` — Method B's rules + `qwen2.5-coder:7b` judge + 1 repair round on `baseline`
7. `llm_review` — large writer reviews its own `baseline` code + 1 repair round
8. `rules_repair` — Method B's static rules + 1 repair round on `baseline` (no-SLM ablation of B)
9. `AB` — `A` followed by `B` (stacked)
10. `ABi` — `AB` integrated (unresolved DAD findings from `A` passed into `B`'s repair round)

---

## 3. What Has Been Done So Far

- **Benchmark harness & project validation:** `run.py`, `dad.py`, `score.py`, `analyze.py`, and `check_project.py` built and verified end-to-end (including fixing a parallel venv creation race, unclosed markdown fences, transient Vertex auth retries, and `SyntaxError` single-retry feedback).
- **All 10 projects validated:** Reference implementations pass 100% of hidden unit tests; planted smells confirmed by `smell_rules.py`; public-API-only test isolation audited.
- **Method A detection (`dad` stage):** Completed on Ada for all 11 projects (10 benchmark + pilot).
- **Main generation & repair (`run` stage):** **600 / 600** conditions completed on Ada (SLURM job `107744`, 3h 46m, 0 failures). All `run.json` and generated codebases are synced locally under `bench/runs/`.
- **Scoring (`score.py`):** **411 / 600** conditions scored so far:
  - `nim`: **300 / 300** complete (scored with Claude Sonnet judge)
  - `vertex`: **111 / 300** scored (`88` with Claude Sonnet before hitting the 5-hour CLI usage limit; `23` with MiniMax M3.1 Flash before hitting NIM 429 upstream rate limits)
- **Interim analysis:** Tabulated in `bench/interim_results.md` (covering the 388 Claude-scored conditions).

---

## 4. What Is Left

1. **Finish LLM judge scoring:**
   - Score the remaining **189 `vertex`** conditions (and optionally re-judge existing runs with a single consistent judge model so all 600 runs share the same evaluator).
   - Ensure `bench/runs/scores.csv` is regenerated across all 600 conditions (`flatten()` in `score.py`).
2. **Run final statistical analysis:**
   - Run `python bench/analyze.py --runs-dir runs` to generate the complete `bench/runs/analysis.md` (paired bootstrap 95% CIs, judge self-consistency on `--rejudge-frac 0.1`, and diagram/code detector precision & recall).
3. **Final report write-up:**
   - Incorporate the completed 600-run tables, per-group (`clean_spec` vs `spec_smells`) breakdowns, writer comparisons (`vertex` vs `nim`), and cost/latency/energy trade-offs into the final project report.
