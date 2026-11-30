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
   - **Vertex AI `gemini-4-hydrogen`:** Verified on Ada (`1.9s` latency with `thinking_level="LOW"`, `max_output_tokens=16384`). Updated `bench/score.py` with `--judge-provider vertex --judge-model gemini-4-hydrogen --judge-key judge_hydrogen --claude-first --judge-only` and ran `judge-hydrogen` on Ada to completion (**600 / 600** codebases + **10 / 10** diagrams).
   - **Local final scoring:** Synced `score.json` files back from Ada and ran `bench/score.py --runs-dir runs --no-judge` locally, producing **600 / 600** complete rows in `bench/runs/scores.csv`.

---

## 6. Complete 600-Run Results (`gemini-4-hydrogen` Judge)

### 6.1 Data Coverage

| Writer | Repeat 1 | Repeat 2 | Repeat 3 | Total Scored |
|---|---|---|---|---|
| `nim` (`nvidia/nemotron-3.5-lightning-30b-a3b`) | 100 | 100 | 100 | **300** |
| `vertex` (`gemini-3.5-flash-lite`) | 100 | 100 | 100 | **300** |
| **Total** | **200** | **200** | **200** | **600** |

- **Judge comparison (N=388 overlapping runs):** Claude Sonnet averaged `15.55` smells/codebase; Gemini 4 Hydrogen averaged `7.24` smells/codebase (more selective).
- **Hydrogen self-consistency (N=52 rejudged runs):** Mean Jaccard overlap `0.696` (vs `0.54` for Claude Sonnet in repeat 1).

### 6.2 Per-Condition Averages (All 600 Runs)

| Condition | N | PassRate | Hyd (All) | Hyd (Med+High) | PyExamine | Rules A | Rules B | LOC |
|---|---|---|---|---|---|---|---|---|
| `baseline` | 60 | 0.449 | 6.6 | 4.0 | 12.1 | 13.9 | 9.8 | 281 |
| `nudge` | 60 | 0.483 | 6.1 | 3.8 | 12.2 | 13.1 | 9.7 | 296 |
| `A` | 60 | 0.433 | 6.0 | 4.1 | 12.9 | 13.7 | 9.8 | 285 |
| `llm_dad` | 60 | 0.429 | 6.3 | 4.1 | 13.7 | 13.8 | 10.0 | 290 |
| `rules_dad` | 60 | 0.459 | 6.5 | 3.9 | 12.6 | 14.0 | 10.2 | 278 |
| `B` | 60 | 0.450 | 6.5 | 3.7 | 12.4 | 11.8 | 8.3 | 302 |
| `llm_review` | 60 | 0.453 | 6.3 | 3.5 | 12.6 | 10.7 | 9.1 | 299 |
| `rules_repair` | 60 | 0.389 | 6.5 | 3.9 | 12.7 | 10.4 | 5.9 | 314 |
| `AB` | 60 | 0.476 | 6.1 | 3.7 | 13.2 | 12.2 | 8.4 | 307 |
| `ABi` | 60 | 0.481 | 6.5 | 4.0 | 13.5 | 11.8 | 8.5 | 317 |

### 6.3 Per-Writer Breakdown (`vertex` N=300, `nim` N=300)

| Condition | `vertex` PassRate | `vertex` Hyd (All / MH) | `vertex` Rules A / B | `nim` PassRate | `nim` Hyd (All / MH) | `nim` Rules A / B |
|---|---|---|---|---|---|---|
| `baseline` | 0.673 | 5.5 / 3.2 | 15.1 / 10.1 | 0.226 | 7.6 / 4.8 | 12.8 / 9.4 |
| `nudge` | 0.723 | 4.6 / 2.7 | 13.8 / 9.9 | 0.242 | 7.6 / 4.9 | 12.4 / 9.4 |
| `A` | 0.608 | 5.0 / 3.3 | 14.4 / 9.8 | 0.259 | 7.0 / 4.8 | 13.1 / 9.8 |
| `llm_dad` | 0.678 | 5.0 / 3.0 | 15.2 / 9.8 | 0.179 | 7.5 / 5.2 | 12.5 / 10.3 |
| `rules_dad` | 0.685 | 5.6 / 3.1 | 15.1 / 10.1 | 0.234 | 7.3 / 4.6 | 13.0 / 10.3 |
| `B` | 0.670 | 5.7 / 3.1 | 12.6 / 8.3 | 0.231 | 7.2 / 4.4 | 11.1 / 8.3 |
| `llm_review` | 0.660 | 4.7 / 2.5 | 11.5 / 8.5 | 0.247 | 8.0 / 4.5 | 9.8 / 9.6 |
| `rules_repair` | 0.580 | 5.2 / 3.2 | 10.7 / 5.3 | 0.197 | 7.9 / 4.6 | 10.1 / 6.5 |
| `AB` | 0.734 | 5.1 / 2.9 | 13.2 / 8.8 | 0.218 | 7.1 / 4.5 | 11.2 / 8.0 |
| `ABi` | 0.719 | 5.2 / 3.0 | 12.1 / 8.4 | 0.243 | 7.9 / 4.9 | 11.6 / 8.7 |

### 6.4 Paired Differences vs Baseline (20 Writer-Project Pairs, 3 Repeats Averaged)

*Negative ΔHyd = fewer smells (better). Positive ΔPassRate = higher test pass rate (better).*

| Condition | Pairs | ΔHyd (All) | ΔHyd (Med+High) | ΔPassRate |
|---|---|---|---|---|
| `nudge` | 20 | −0.48 | −0.23 | +0.033 |
| `A` | 20 | −0.58 | +0.07 | −0.016 |
| `llm_dad` | 20 | −0.32 | +0.10 | −0.021 |
| `rules_dad` | 20 | −0.13 | −0.15 | +0.010 |
| `B` | 20 | −0.12 | −0.27 | +0.001 |
| `llm_review` | 20 | −0.25 | −0.48 | +0.004 |
| `rules_repair` | 20 | −0.05 | −0.12 | −0.061 |
| `AB` | 20 | −0.45 | −0.28 | +0.027 |
| `ABi` | 20 | −0.05 | −0.02 | +0.032 |

### 6.5 Key Takeaways (Full 600 Runs)
1. **Method A (`A`)** gives the largest total smell reduction (`−0.58`), with a slight correctness drop (`−0.016`).
2. **Stacked `AB`** reduces both total (`−0.45`) and medium+high (`−0.28`) smells while *improving* test pass rate (`+0.027`); on `vertex`, `AB` reaches the highest pass rate (`0.734` vs `0.673` baseline).
3. **`llm_review`** achieves the largest medium+high smell reduction (`−0.48` overall; `2.5` vs `3.2` on `vertex`) without hurting correctness (`+0.004`).
4. **`rules_repair`** cuts `RulesB` the most (`9.8 → 5.9`) but causes the steepest correctness drop (`−0.061` ΔPassRate) without reducing judge-detected smells (`−0.05`).
5. **Writer gap:** `vertex` (Gemini) passes `67.3%` of baseline tests with `5.5` smells, whereas `nim` (Nemotron) passes `22.6%` with `7.6` smells.

---

## 7. Current Status & Remaining Work

- **Done:**
  - `600 / 600` generations complete.
  - `600 / 600` scored with `gemini-4-hydrogen` (`judge_hydrogen` + 52 consistency repeats), hidden unit tests, PyExamine, `rules_a`, and `rules_b` (`bench/runs/scores.csv` has 600 rows).
  - `388 / 600` also retain `claude-sonnet-5-5` judgements (`judge`) for cross-judge comparison.
- **Left:**
  1. Update `bench/score.py` `flatten()` / `bench/analyze.py` to read `judge_hydrogen` (currently `analyze.py` reads `judge`) and run `python bench/analyze.py --runs-dir runs` for bootstrap 95% CIs and detector precision/recall.
  2. Finalize the project report with the complete 600-run tables and per-group (`clean_spec` vs `spec_smells`) breakdowns.
