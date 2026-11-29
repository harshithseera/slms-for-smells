# Final submission plan: design-time SLM advisory (Method 1)

Files you need: `smell_datasets_v2.zip` (data/, `smell_rules.py`, `make_datasets.py`, `README.md`) and your three notebooks.

> **Status summary:** Almost all **code & notebook engineering (Phases 0–3 + analysis code for Phase 5)** is done and verified locally. What remains is **running training & experiments on Google Colab (Phases 1 & 4)**, filling in the **results tracker (Phase 5)**, and writing the **final report (Phase 6)**.

---

## Phase 0: setup (30 min)
- [x] Unzip into one folder; keep `smell_rules.py` next to the notebooks (stored in `method_a/files/`; all three notebooks auto-locate/unpack `smell_datasets_v2.zip` or prompt for Colab upload)
- [x] Run `smell_rules.selftest(STORE, LIBRARY, NOTES)` in a cell. It must return True *(verified locally + asserted in `dad_pipeline.ipynb`)*
- [ ] Load the Qwen tokenizer and check real token lengths of `design_train` and `code_train` (system + user + assistant). Note the max. *(Cell is implemented in both training notebooks; run on Colab to verify)*
      If the design max is over ~3500, lower `max_tokens` in `make_datasets.py` and regenerate
- [ ] Decide dataset size: full (design 6000 / code 5000) or `--scale 0.6`. Rough guess is 3-4 h on a T4 at full size (unmeasured) *(config knobs `REGENERATE_DATA` and `SCALE = 0.6` ready in notebooks)*
- [ ] Decide on colon-style: do your real diagrams use `Class : +member` or `List<T>`? If yes, regenerate with `--train-colon 0.15` *(config knob `TRAIN_COLON` ready in notebooks)*

## Phase 1: retrain adapters (start early, runs in background)
Design notebook (`method_a/detect-design-smells/scripts/design_smell_unsloth_t4.ipynb`)
- [x] Replace the generator cell with: load `data/design_train.jsonl`, `design_val.jsonl` (use only `messages`)
- [x] `max_seq_length = 4096`
- [x] SFTConfig: `group_by_length=True`, `save_strategy="epoch"` (set `OUTPUT_DIR` to Drive on Colab), keep 2 epochs, lr 2e-4
- [ ] **200-step smoke run first**: check loss falls and that the eval cell below runs end to end *(set `SMOKE_RUN = True`)*
- [ ] Full run *(set `SMOKE_RUN = False`)*
- [x] Eval cell implemented: for each `design_test_*` split, generate with `max_new_tokens=768`, parse with `smell_rules.extract_findings`, score with `smell_rules.score("design", ...)` *(needs Colab execution)*
- [ ] Save adapter as `design_smell_lora_v2` (keep v1 as-is — rename `SAVE_DIR` or downloaded zip so v1 is preserved)
- [ ] Record per-split P/R/F1 in the results tracker below

Code notebook (`method_a/detect-code-smells/scripts/code_smell_unsloth_t4.ipynb`)
- [x] Same loading with `code_*` files; `max_seq_length = 3072`
- [ ] Smoke run, then full run *(currently configured for 3 epochs; adjust `NUM_EPOCHS = 2` if short on time)*
- [x] Eval cell implemented on all `code_test_*` splits, `max_new_tokens=384` *(needs Colab execution)*
- [ ] Save `code_smell_lora_v2`; record results

Gate: if a v2 adapter is not clearly better than v1 on its ID test, regenerate with `--direct` (design) and retry once. Otherwise carry on and report v1 vs v2 honestly.

## Phase 2: pipeline changes (`method_a/dad_pipeline.ipynb`) — **DONE**
Server (`mcp_server.py`)
- [x] `from smell_rules import DESIGN_SYSTEM_REASONED, CODE_SYSTEM` (deleted hand-copied v2 prompts)
- [x] Adapter version setting (`ADAPTER_VERSION`: `"auto"` / `"v2_reasoned"` / `"v2_direct"` / `"v1"`)
- [x] Context guard: reserve 768 output tokens, design adapter context 4096
- [x] `max_new_tokens` 768 (design) / 384 (code)

Client / DAD
- [x] Replace `parse_findings` with `smell_rules.extract_findings`; use `smell_rules.diagram_classes`
- [x] Severity from `smell_rules.design_severity(smell, cls, parsed_obj)`
- [x] Group each cycle into one DAD row (list all members); add the metric evidence to the explanation

Conditions (added to existing baseline / A / B)
- [x] C1 generic prompt (`generic_nudge`): "avoid god classes, long parameter lists..." with no DAD
- [x] C2 oracle DAD (`oracle_dad`): built from `smell_rules.analyze_design/analyze_code` on the diagram
- [x] C3 misleading DAD (`misleading_dad`): wrong findings pointing to clean classes/members
- [x] C4 Gemini-as-detector DAD (`gemini_detector_dad`)
- [x] B2 (`B_untrained_fair_dad`): untrained base with the SAME definitions prompt as A (fair baseline). Kept old B (`B_untrained_skill_dad`) too

Measurement
- [x] Gold labels from `smell_rules` instead of hand-written lists
- [x] Energy: NVML total-energy counter minus idle draw (`EnergyMeter`); repeat each SLM call 3 times (`SLM_LATENCY_REPEATS = 3`)
- [x] Code checks: file imports and runs (`imports_ok`); class / method / relationship coverage against the diagram
- [x] Add radon (complexity + MI) next to pylint; automated instantiation smoke tests implemented *(custom 8-10 unit tests per project optional if time)*
- [x] Per-gold-smell persistence: was it flagged by the advisory? does it survive in the generated code? (`smell_persistence.csv`)
- [x] Pin the Gemini model string (`MODEL` + exact `model_version` logged); `N_RUNS = 5`; run calls in threads with rate-limit backoff

## Phase 3: evaluation set (1-2 h)
- [ ] *(Optional)* Ask Gemini for 10-15 varied class diagrams from different requirement sentences (mix of formats) *(12 hand-crafted multi-domain diagrams are already in `dad_pipeline.ipynb`; replace or augment with Gemini-generated ones if desired)*
- [x] Label them with `smell_rules` and verify all 6 design + 4 code smells and clean cases *(all 15 diagrams verified against `smell_rules`)*
- [x] Keep your 3 original seeded diagrams in the set (`store`, `library`, `notes`)
- [x] Target: 15+ projects total *(15 projects ready: 27 gold design smells, 31 gold code smells, 4 clean/hard-negative diagrams)*

## Phase 4: run the experiments (after adapters are saved)
- [ ] Detection quality: all conditions on the held-out splits and on the real eval set
- [ ] Generation: conditions x projects x 5 runs. Save every `.py` output and the CSV
- [ ] Back up artifacts to Drive after each stage

## Phase 5: analysis
- [ ] Paired per-project differences with bootstrap CIs (no pooled means) *(code implemented in Cell 20 -> `paired_bootstrap_ci.csv`; populate after Phase 4)*
- [ ] ID vs OOD gap table for both adapters, v1 vs v2 *(code implemented in training notebooks; populate after Phase 1)*
- [ ] Flagged-vs-missed persistence table *(code implemented in Cell 18 -> `smell_persistence.csv`; populate after Phase 4)*
- [ ] Cost table: latency, energy, tokens per condition *(code implemented in Cell 20 -> `summary.csv`; populate after Phase 4)*
- [ ] Note surprises, including negative ones. They are fine if the controls explain them

## Phase 6: report
- [ ] Scope: Method 1 only; in-loop and iterative arms are future work
- [ ] What changed since the mid-submission and why (shortcut parameter names, label noise, canned reasons, severity)
- [ ] Limitations: labels are rule-defined, not human-validated; Long Method is a name heuristic; a parser gets 100%, so say what the SLM adds
- [ ] Include the rule-based baseline in the results
- [ ] Figures/tables from the CSVs; README for the repo; submit with a buffer

---

## Fallback ladder (cut from the top when behind)
1. Drop B2, C4 and the smoke tests
2. Drop NVML energy; keep latency only
3. Use N_RUNS = 3 and 10 projects
4. Skip retraining one adapter: keep v1 for it and report v1 as-is
5. Skip both retrains: keep v1 adapters, run all the controls, oracle and the OOD eval set, and report the generalisation gap as the finding
6. Never cut: generic-prompt control, oracle DAD, OOD evaluation, paired statistics

## Optional split across three people
- Person 1: Phase 1 (data, training, adapter evals)
- Person 2: Phase 2 pipeline + conditions + Phase 4 runs
- Person 3: Phase 3 eval set, metrics (code checks, persistence), Phase 5 tables
- Everyone: Phase 6 sections

## Results tracker (fill in)
| Split | Adapter | Micro P | Micro R | Micro F1 | Notes |
|---|---|---|---|---|---|
| design_test_id | v1 | | | | |
| design_test_id | v2 | | | | |
| design_test_ood_style | v2 | | | | |
| design_test_ood_names | v2 | | | | |
| design_test_ood_scale | v2 | | | | |
| code_test_id | v1 | | | | |
| code_test_id | v2 | | | | |
| code_test_ood_style | v2 | | | | |
| code_test_ood_names | v2 | | | | |
| code_test_ood_lexical | v2 | | | | |
| code_test_ood_scale | v2 | | | | |

| Condition | Smells (gold) persisting | Compiles/runs | Coverage | LLM tokens | SLM latency (s) | SLM energy (J) |
|---|---|---|---|---|---|---|
| baseline | | | | | | |
| generic prompt | | | | | | |
| A fine-tuned DAD | | | | | | |
| B untrained DAD | | | | | | |
| oracle DAD | | | | | | |
| misleading DAD | | | | | | |
