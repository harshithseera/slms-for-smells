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
| `score.py` | Resumable scorer writing `score.json` per condition and `runs/scores.csv`. Runs hidden unit tests, Method A AST/coverage rules (`rules_a`), Method B static rules (`rules_b`), PyExamine (`code-quality-analyzer==0.2.3`), and an LLM judge (`--judge-provider vertex --judge-model gemini-4-hydrogen`, with `--rejudge-frac 0.1` consistency sampling). |
| `analyze.py` | Reads `runs/` and produces `runs/analysis.md` + CSVs: per-condition means, paired bootstrap 95% CIs over projects, and detector precision/recall against diagram/code judge findings. |
| `jobs/ada_bench.sh` | SLURM job script for Ada (2 GPUs), launching one `ollama serve` instance per GPU in node-local `/scratch` for Method B's 7B judge. |
| `projects/` | `check_project.py` (automated acceptance gate), `fetch_devbench.sh` (fetches DevBench projects), `AUTHORING.md`, `devbench/` (git-ignored), and the 5 newly authored `spec_smells` projects. |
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

## 3. Status

All 600 runs are generated and scored (hidden tests, PyExamine, Method A and B rule counts, and the
`gemini-4-hydrogen` LLM judge as a secondary signal). The code that produced them is tagged
`bench-600-frozen`. Per-run results are committed in `results/scores.csv`. The raw runs
(`runs/`, 78 MB) are not committed.

| Script | Output |
|---|---|
| `report_tables.py` | Table 4 of the report (change from baseline, paired bootstrap 95% CIs) |
| `report_figures.py` | Figure 4 of the report (Pareto front) |
| `mechanism.py` | Table 6 of the report (Method A detection and uptake, Method B filter and repair); needs `runs/` |

`interim_results.md`, `plan.md` and `analyze.py` are earlier working documents. The final
numbers are the ones in `report/main.pdf`.
