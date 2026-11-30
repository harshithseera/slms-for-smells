# Shared Benchmark Plan, Architecture, Execution Log & Interim Results (`bench/`)

> **Goal:** Establish a fair, lightweight, head-to-head benchmark comparing **Method A** (pre-generation design advisory via a fine-tuned 1.5B SLM) and **Method B** (post-generation static + 7B SLM code judge + single-round repair) on identical multi-file Python projects, large-model writers, prompts, and scoring criteria.

---

## 1. Why a Unified Benchmark Was Needed

Originally, Method A and Method B were not directly comparable:
- **Inputs:** Method A operated on 15 synthetic Mermaid class diagrams with planted design smells (single-file output, ~77 LOC, no unit tests); Method B operated on 3 realistic multi-file projects (4–7 files, ~450 LOC, 20–22 hidden unit tests) with clean specs.
- **Writers & Settings:** Method A used `gemini-3.1-flash-lite` (`temperature: 0.2`); Method B's pilot runs used `gemini-3.5-flash-lite` (`temperature: 0`).
- **Smell Rubrics & Ground Truth:** Method A targeted 6 design + 4 diagram-inferred code smells scored by `smell_rules.py`; Method B targeted 8 code smells in finished code scored by blind human labels.

`bench/` resolves this by evaluating both methods (plus ablations and combinations) on **one shared set of 10 projects**, **two independent large-model writers**, **one unified 14-smell rubric**, and **both automated and LLM-based scoring**, without modifying `method_a/` or `method_b/`.

---

## 2. Benchmark Design

### 2.1 Large-Model Writers (2)
Both writers use identical generation settings (`temperature: 0.2`, `max_tokens: 16384`, thinking disabled, `use_tools: false` with fenced code blocks):

| Writer ID | Provider | Model | Family | Rate Limit / Config |
|---|---|---|---|---|
| `vertex` | Google Vertex AI (`google-genai`) | `gemini-3.5-flash-lite` | Gemini | `min_interval_s: 0.2` |
| `nim` | NVIDIA NIM (`openai` compat) | `nvidia/nemotron-3.5-lightning-30b-a3b` | Nemotron | `min_interval_s: 1.6`, `enable_thinking: false` |

- Neither writer is from the Qwen family (since both SLMs — Method A's 1.5B LoRA and Method B's 7B judge — are Qwen).
- Nemotron 3.5 Lightning 30B-A3B was selected after probing NIM candidates: it ran at ~74 tok/s with thinking disabled and left smells unprompted at a similar rate to `gemini-3.5-flash-lite` (unlike MiniMax M3.1 Flash, which avoided magic numbers unprompted).

### 2.2 Projects (10 Reported + 1 Pilot)
Projects alternate between two groups so a partial run still covers both:
- **`clean_spec` (5):** Realistic specs that naturally tempt code smells (Method B's target).
- **`spec_smells` (5):** Newly authored projects in Method B's layout with 2–4 design smells planted in the spec/diagram (Method A's target). Tests only call the public front-end API, so refactoring smells away is never penalized.

| Order | Project | Group | Source | Tests | Planted / Notes |
|---|---|---|---|---|---|
| 1 | `shop_orders` | `clean_spec` | Method B | 20 | Realistic spec |
| 2 | `clinic_scheduling` | `spec_smells` | Authored | 19 | God Class (`FrontDesk`), Data Class (`PatientRecord`), Long Parameter List, Primitive Obsession, Magic Number Risk |
| 3 | `hone` | `clean_spec` | DevBench | 7 | CSV-to-JSON (4 files) |
| 4 | `warehouse_ops` | `spec_smells` | Authored | 20 | Cyclic Dependency (3-class), Hub-like Modularization (`FulfilmentDesk`), Long Method |
| 5 | `event_scheduler` | `clean_spec` | Method B | 22 | Realistic spec |
| 6 | `course_portal` | `spec_smells` | Authored | 20 | Deep Hierarchy (`FinalExam`), Wide Hierarchy (`Assessment`), Data Class (`StudentRecord`) |
| 7 | `readtime` | `clean_spec` | DevBench | 8 | Read-time estimator (3 files) |
| 8 | `expense_ledger` | `spec_smells` | Authored | 20 | God Class (`LedgerManager`), Cyclic Dependency, Magic Number Risk, Primitive Obsession |
| 9 | `particle-swarm-optimization` | `clean_spec` | DevBench | 5 | PSO library (2 files) |
| 10 | `fleet_dispatch` | `spec_smells` | Authored | 17 | Hub-like Modularization (`Dispatcher`), 4-class Cycle, Data Class (`TripLog`), Long Parameter List |
| Pilot | `library_system` | `clean_spec` | Method B | 21 | Pilot only, not in main 600 runs |

All 10 projects passed `bench/projects/check_project.py` (100% reference test pass rate, diagram < 3,000 tokens for A's 4096-token context, `smell_rules.py` confirms planted smells, public-API-only test isolation audited).

### 2.3 Experimental Conditions (10)
Run across `3 repeats × 10 projects × 2 writers × 10 conditions = 600 runs`:

| Condition | Type | Description |
|---|---|---|
| `baseline` | Generation | Writer alone from PRD, UML class/sequence diagrams, and architecture doc. |
| `nudge` | Generation | Generic prompt instruction to avoid smells (no detection). |
| `A` | Generation | Method A's fine-tuned `Qwen2.5-1.5B-Instruct` LoRA detects diagram smells → Design Advisory Document (DAD) in prompt. |
| `llm_dad` | Generation | Large writer generates the DAD (LLM-only ablation of Method A). |
| `rules_dad` | Generation | Method A's static `smell_rules.py` generates the DAD (no-SLM ablation of Method A). |
| `B` | Repair | Method B's static rules + `qwen2.5-coder:7b` judge scan `baseline` code → 1 repair round. |
| `llm_review` | Repair | Large writer reviews its own `baseline` code → 1 repair round (LLM-only ablation of Method B). |
| `rules_repair` | Repair | Method B's static rules (no 7B judge) scan `baseline` code → 1 repair round (no-SLM ablation of Method B). |
| `AB` | Combined | `A`'s generated code is scanned and repaired by `B` (stacked, independent). |
| `ABi` | Combined | Integrated `A+B`: unresolved DAD items from `A` (via `dad.dad_findings`) are merged with `B`'s confirmed findings into 1 repair round. |

---

## 3. Harness Architecture (`bench/`)

| File | Role |
|---|---|
| `bench/config.yaml` | Central configuration for writers, defaults, 7B judge, LoRA adapter paths, projects, and repeats. |
| `bench/dad.py` | Loads Method A's functions from `method_a/dad_pipeline.ipynb` via AST extraction without executing notebook cells; runs 1.5B LoRA inference (`EnergyMeter`, `parse_and_filter`, `build_dad`, `ast_and_coverage_metrics`, `check_smell_persisted`). |
| `bench/run.py` | Resumable orchestrator (`dad` and `run` subcommands). Wraps Method B's `UnitGenerator`, `scan`, and `repair`; handles fence-closing (`close_fence`), transient network/auth retries, parallel venv locking, and 1 syntax-feedback retry (`syntax_check`). |
| `bench/score.py` | Resumable scorer writing `score.json` per condition and `runs/scores.csv`. Runs hidden tests, `rules_a`, `rules_b`, PyExamine, and LLM judge (supports `vertex` and `nim` providers, `--judge-key`, `--claude-first`, `--judge-only`, `--rejudge-frac 0.1`). |
| `bench/analyze.py` | Aggregates `runs/` into `runs/analysis.md` + CSVs: per-condition means, paired bootstrap 95% CIs over projects, and detector precision/recall against diagram/code judge findings. |
| `bench/jobs/ada_bench.sh` | SLURM batch script for Ada (`--gres=gpu:2`), installing Ollama in `/scratch/$USER/ollama` and launching one `ollama serve` per GPU for `qwen2.5-coder:7b`. |
| `bench/projects/check_project.py` | Automated project acceptance gate. |
| `bench/projects/fetch_devbench.sh` | Fetches and adapts the 3 DevBench Python projects. |
| `bench/projects/AUTHORING.md` | Specification used to author the 5 `spec_smells` projects. |

---

## 4. Evaluation & Scoring Methodology

Each completed condition (`code/` directory, excluding test scaffolds) is scored on 5 axes:
1. **Hidden Unit Tests (`tests`):** Functional correctness via `pytest` in isolated per-project venvs (`bench/.venvs/`), reported as `pass_rate` over reference test count.
2. **PyExamine (`pyexamine`):** Independent open-source detector (`code-quality-analyzer==0.2.3`) counting `Code`, `Architectural`, and `Structural` smells.
3. **Method A Rules (`rules_a`):** AST smell counts (`too_many_args`, `long_methods`, `god_classes`, `classes_in_cycles`, `magic_numbers`), diagram coverage, `radon` CC/MI, and LOC.
4. **Method B Rules (`rules_b`):** Static candidate counts across Method B's 8 code smells.
5. **Independent LLM Judge (`judge` / `judge_hydrogen`):** Blind evaluation against a unified 14-smell rubric (`god_class`, `cyclic_dependency`, `hub_like_modularization`, `deep_hierarchy`, `wide_hierarchy`, `data_class`, `long_method`, `long_parameter_list`, `primitive_obsession`, `magic_numbers`, `duplicated_logic`, `data_clumps`, `message_chains`, `flag_argument`), with severity (`low`, `medium`, `high`) and 10% deterministic re-judging (`--rejudge-frac 0.1`) for self-consistency.

---

## 5. Execution Log & Key Engineering Fixes

1. **Pilot 1 & 2 (`library_system`):**
   - Fixed a parallel `venv` creation race (`_project_python_locked`).
   - Added `close_fence()` after observing Nemotron leaving markdown code blocks unclosed in ~1/4 replies.
   - Added `transient()` retries for Vertex OAuth token refresh errors.
   - Added `syntax_check()` (1 `SyntaxError` rewrite attempt) after Nemotron left docstrings closed with two quotes.
2. **Main Generation (Ada SLURM job `107744`):**
   - Completed **600 / 600** conditions in **3h 46m** with **0 failures**. All `run.json` and generated codebases synced locally.
3. **Scoring Phase:**
   - **Claude Sonnet (`claude-sonnet-5-5`):** Scored **388 / 600** conditions (`300/300` `nim`, `88/300` `vertex`) before hitting the Claude CLI 5-hour usage limit.
   - **NVIDIA NIM fallback tests:** `z-ai/glm-5.3-flash` timed out (>136s with 0 streaming bytes); DeepSeek was unavailable on the NIM key (`[]`); `mistralai/mistral-large-4-1t-a52b` timed out on full codebases (541s); `minimaxai/minimax-m3.1-flash` (`enable_thinking: false`) worked in 15.6s and scored **23** more `vertex` runs (`411/600` total) before hitting NIM upstream `429 Too Many Requests`.
   - **Vertex AI `gemini-4-hydrogen`:** Verified on Ada (`2.1s` latency). Updated `bench/score.py` with `--judge-provider vertex --judge-model gemini-4-hydrogen --judge-key judge_hydrogen --claude-first --judge-only` and launched `judge-hydrogen` on Ada (evaluating the 388 Claude-scored runs first, preserving Claude's `judge` field for comparison).

---

## 6. Interim Results (388 Claude-Scored Conditions)

> **Caveat:** These numbers reflect the **388 Claude-scored conditions** (`nim`: 300/300, `vertex`: 88/300 — mostly repeat 1). Because 77% of scored runs are `nim`, overall averages are skewed toward Nemotron.

### 6.1 Data Coverage (at 388-run snapshot)

| Writer | Repeat 1 | Repeat 2 | Repeat 3 | Scored | Generated |
|---|---|---|---|---|---|
| `nim` (`nvidia/nemotron-3.5-lightning-30b-a3b`) | 100 | 100 | 100 | **300** | 300 |
| `vertex` (`gemini-3.5-flash-lite`) | 81 | 7 | 0 | **88** | 300 |
| **Total** | **181** | **107** | **100** | **388** | **600** |

### 6.2 Per-Condition Averages (All 388 Conditions)

| Condition | N | PassRate | Judge (All) | Judge (Med+High) | PyExamine | Rules A | Rules B | LOC |
|---|---|---|---|---|---|---|---|---|
| `baseline` | 39 | 0.360 | 15.9 | 6.3 | 12.7 | 13.7 | 10.0 | 299 |
| `nudge` | 38 | 0.348 | 15.6 | 6.1 | 13.0 | 12.8 | 9.9 | 324 |
| `A` | 40 | 0.347 | 14.9 | 6.2 | 13.8 | 13.4 | 10.2 | 299 |
| `llm_dad` | 39 | 0.299 | 14.9 | 6.0 | 15.0 | 13.3 | 10.5 | 313 |
| `rules_dad` | 38 | 0.309 | 14.9 | 5.8 | 13.2 | 13.3 | 10.6 | 292 |
| `B` | 39 | 0.342 | 16.2 | 6.0 | 13.1 | 11.7 | 8.7 | 320 |
| `llm_review` | 39 | 0.371 | 16.5 | 6.2 | 13.5 | 10.5 | 9.8 | 322 |
| `rules_repair` | 37 | 0.292 | 15.9 | 6.3 | 12.9 | 10.2 | 6.2 | 326 |
| `AB` | 40 | 0.362 | 15.2 | 5.8 | 14.1 | 11.7 | 8.5 | 322 |
| `ABi` | 39 | 0.364 | 15.6 | 5.7 | 13.9 | 11.5 | 8.8 | 328 |

### 6.3 Per-Writer Breakdown

| Condition | `nim` N | `nim` PassRate | `nim` Judge (All / MH) | `vertex` N | `vertex` PassRate | `vertex` Judge (All / MH) |
|---|---|---|---|---|---|---|
| `baseline` | 30 | 0.226 | 15.6 / 6.3 | 9 | 0.806 | 16.9 / 6.3 |
| `nudge` | 30 | 0.242 | 15.1 / 6.1 | 8 | 0.743 | 17.2 / 6.0 |
| `A` | 30 | 0.259 | 14.6 / 6.2 | 10 | 0.614 | 15.7 / 6.2 |
| `llm_dad` | 30 | 0.179 | 14.6 / 5.8 | 9 | 0.698 | 16.0 / 6.6 |
| `rules_dad` | 30 | 0.234 | 14.9 / 5.9 | 8 | 0.593 | 15.0 / 5.4 |
| `B` | 30 | 0.231 | 15.9 / 5.9 | 9 | 0.712 | 17.1 / 6.4 |
| `llm_review` | 30 | 0.247 | 16.5 / 6.3 | 9 | 0.784 | 16.4 / 5.9 |
| `rules_repair` | 30 | 0.197 | 16.1 / 6.3 | 7 | 0.699 | 14.9 / 6.6 |
| `AB` | 30 | 0.218 | 15.2 / 5.7 | 10 | 0.794 | 15.3 / 6.3 |
| `ABi` | 30 | 0.243 | 15.3 / 5.7 | 9 | 0.766 | 16.7 / 5.8 |

### 6.4 Paired Differences vs Baseline (Per-Project Means Averaged)

*Negative ΔJudge = fewer smells (better). Positive ΔPassRate = higher test pass rate (better).*

| Condition | N (writer-project pairs) | ΔJudge (All) | ΔJudge (Med+High) | ΔPassRate |
|---|---|---|---|---|
| `nudge` | 18 | +0.02 | −0.18 | −0.009 |
| `A` | 18 | −0.54 | +0.20 | −0.098 |
| `llm_dad` | 18 | −1.08 | −0.19 | −0.080 |
| `rules_dad` | 18 | −1.09 | −0.55 | −0.080 |
| `B` | 18 | +0.24 | −0.16 | −0.045 |
| `llm_review` | 18 | +0.34 | −0.19 | +0.000 |
| `rules_repair` | 17 | +0.08 | +0.46 | −0.052 |
| `AB` | 18 | −0.46 | −0.12 | −0.010 |
| `ABi` | 17 | +0.49 | −0.18 | −0.024 |

### 6.5 Judge Severity & Top Smells (All 388 Conditions)

- **Top Smells:** `duplicated_logic` (1,565), `magic_numbers` (812), `primitive_obsession` (606), `data_clumps` (520), `long_method` (507), `message_chains` (417), `flag_argument` (380), `data_class` (337), `cyclic_dependency` (308), `long_parameter_list` (273), `god_class` (145), `hub_like_modularization` (97), `deep_hierarchy` (34), `wide_hierarchy` (33).
- **Per-Project Baseline PassRate / Smells:** `event_scheduler` (0.898 / 15.5), `particle-swarm-optimization` (0.867 / 5.3), `clinic_scheduling` (0.484 / 20.8), `fleet_dispatch` (0.294 / 20.2), `course_portal` (0.287 / 19.5), `expense_ledger` (0.263 / 17.8), `shop_orders` (0.250 / 16.0), `readtime` (0.167 / 8.7), `warehouse_ops` (0.100 / 20.8), `hone` (0.036 / 8.5).

### 6.6 Key Interim Takeaways
1. **Pre-generation advice** (`A`, `llm_dad`, `rules_dad`) reduces total judge-detected smells (~0.5–1.1 fewer smells) at the cost of hidden-test pass rate (−8% to −10%).
2. **Post-generation repair** (`B`, `llm_review`, `rules_repair`) lowers rule-based counts (`rules_b`: 10.0 → 6.2–8.7; `rules_a`: 13.7 → 10.2–11.7), but does not reduce total judge-detected smells (+0.08 to +0.34).
3. **Stacked `AB`** achieves a modest smell reduction (−0.46) with minimal correctness loss (−1.0%).
4. **`nudge`** has no meaningful effect on smells (+0.02) or pass rate (−0.009).
5. **Writer gap:** `vertex` (Gemini) passes 80.6% of baseline tests vs `nim` (Nemotron) at 22.6%, while both produce similar smell counts (16.9 vs 15.6).

---

## 7. Current Status & Remaining Work

- **Done:**
  - `600 / 600` generations complete.
  - `411 / 600` local `score.json` files populated (`388` Claude Sonnet, `23` MiniMax M3.1 Flash).
  - `judge-hydrogen` (`gemini-4-hydrogen` on Ada) running on all 600 codebases, prioritizing the 388 Claude-scored runs first.
- **Left:**
  1. Wait for `judge-hydrogen` on Ada to finish all 600 runs, then `rsync` `score.json` files back to local `bench/runs/`.
  2. Run `python bench/score.py --runs-dir runs --no-judge` locally to populate `tests`, `rules_a`, `rules_b`, `pyexamine`, and `scores.csv` for the remaining 189 `vertex` runs.
  3. Update `score.py` / `analyze.py` to support reading `judge_hydrogen` (and comparing `judge` vs `judge_hydrogen` on the 388 overlapping runs) and run `python bench/analyze.py --runs-dir runs`.
  4. Finalize the project report with the complete 600-run statistics.
