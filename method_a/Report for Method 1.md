# Design-Time Smell Detection and Advisory with SLMs (Method A)

Shruthi Bathini, Harshith Seera, Harshit Lalwani

## 1. Overview

Method A tests whether small language models (SLMs) can detect architectural design smells and implementation-level code smells directly from Mermaid UML class diagrams before code is written, and whether passing a structured Design Advisory Document (DAD) to a code-generating LLM reduces smells in the generated Python code.

The system uses two 4-bit QLoRA adapters fine-tuned on `Qwen2.5-1.5B-Instruct` (one for design smells, one for diagram-inferred code smells), served from a single local MCP server (`smell-advisor`). A shared rule module (`files/smell_rules.py`) defines the Mermaid parser, formal smell thresholds, system prompts, deterministic severity computation, JSON output parsing, and scoring across data generation, training, serving, and evaluation.

Summary of main results:
- **Code smell adapter (`code_smell_lora.zip`):** 0.989 micro-F1 in-distribution (0/500 invalid JSON, 90/90 clean accuracy) and 0.954-0.991 micro-F1 across four held-out OOD splits, including 0.963 micro-F1 on unseen lexical synonyms (`vat`, `gst`, `iban`, `pincode`, `ttl`, `maxAttempts`). Clean accuracy is 298/298 (100%) with 0/1,450 invalid JSON across all splits.
- **Design smell adapter (`design_smell_lora.zip`):** 0.895-0.948 F1 on all four 1-hop counting smells (God Class 0.948, Wide Hierarchy 0.932, Data Class 0.902, Hub-like Modularization 0.895), with derived severity accuracy of 69.2% and 1/1,400 invalid JSON. Multi-hop graph traversal smells remain weak at 1.5B scale (Cyclic Dependency 0.283, Deep Hierarchy 0.319).
- **Standalone DAD pipeline (15 projects x 8 conditions x 5 runs = 600 files):** All 600 generated Python files compile and import. Average smells per project drop from 2.76 (no advice) to 1.63 (generic reminder) and 1.53 (misleading advice), and down to 0.85 with the fine-tuned 1.5B SLM (`A_finetuned_dad`), matching the deterministic rule oracle (0.89) and Gemini-as-detector (0.91).
- **Live `expense_ledger` case study (15-class pre-existing diagram):** The 1.5B SLM achieved 0.83 code F1 and 0.50 design F1 at 447.2 J net GPU energy (0 extra cloud tokens), compared to 0.00 code F1 and 3,029 extra cloud tokens for Gemini-as-detector. In generation, `A_finetuned_dad` cut total AST smells by 58.8% (17 to 7), reduced magic numbers from 14 to 4, and was the only condition to remove the God Class.

## 2. Repository Structure (`method_a/`)

| Path | Description |
| --- | --- |
| `files/smell_rules.py` | Mermaid parser, deterministic analyzers (`analyze_design`, `analyze_code`), system prompts, `design_severity`, JSON extraction, and `score`. |
| `files/make_datasets.py`, `files/smell_datasets_v2.zip` | Synthetic dataset generator and pre-generated train/val/ID/OOD JSONL splits with no structural duplicates across splits. |
| `detect-design-smells/scripts/design_smell_unsloth_t4.ipynb` | Design adapter training (2 epochs on 6,000 diagrams) and ID + 3 OOD evaluations; exports `artifacts/design_smell_lora.zip`. |
| `detect-code-smells/scripts/code_smell_unsloth_t4.ipynb` | Code adapter training (3 epochs on 5,000 diagrams) and ID + 4 OOD evaluations; exports `artifacts/code_smell_lora.zip`. |
| `detect-design-smells/skills/design_skill.md`, `detect-code-smells/skills/code_skill.md` | Smell definitions, standard fixes, DAD table schema, and legacy skill prompt. |
| `dad_pipeline.ipynb` | 8-condition, 15-project DAD pipeline with MCP server, NVML energy measurement, DAD builder, threaded generation, static/AST/radon/pylint checks, per-smell persistence, and paired bootstrap CIs. |
| `case_study/` | Live end-to-end run on the verbatim `expense_ledger` diagram (`expense_ledger.mmd`, `expense_ledger_case_study.ipynb`, `expense_ledger_case_study_live.zip`, `CASE_STUDY.md`). |

## 3. Method Design

### 3.1 Smell Taxonomy and Rules (`smell_rules.py`)

All training labels, gold labels, and oracle advisories are computed directly from the rendered Mermaid text by `smell_rules.py`.

Design smells (6):
- **God Class:** at least 12 methods and at least 4 distinct outgoing dependencies.
- **Hub-like Modularization:** at least 5 incoming and at least 5 outgoing distinct dependencies.
- **Data Class:** at least 6 attributes and 0 methods.
- **Cyclic Dependency:** strongly connected component (Tarjan's algorithm) of 2 or more classes in the directed dependency graph, excluding inheritance.
- **Deep Hierarchy:** leaf class at inheritance depth 4 or more.
- **Wide Hierarchy:** parent class with 8 or more direct subclasses.

Code smells (4):
- **Long Parameter List:** method with 6 or more top-level parameters (commas inside `<...>` or `~...~` generics are ignored).
- **Long Method:** method name joining 3 or more actions with word-boundary `And` (at least two `And` tokens; name heuristic).
- **Primitive Obsession:** attribute with a primitive type (`String`, `str`, `int`, `long`, `float`, `double`, etc.) used for email, phone, postal/zip, or currency concepts (plus held-out synonyms `telephone`, `pincode`, `postcode`, `fax`, `iban`). Dedicated value objects such as `EmailAddress` or `Money` are treated as negatives.
- **Magic Number Risk:** attribute with a numeric primitive type used for tax, discount, retry, timeout, interest, or commission (plus held-out synonyms `vat`, `gst`, `retries`, `attempts`, `markup`, `ttl`).

### 3.2 Evidence-First Design Format and MCP Serving

Because 1.5B models struggle to count methods and edges in a single step, the design adapter is trained to output evidence first (`metrics` for classes near thresholds, `cycles`, and `hierarchies`) followed by `smells`. Severity is not predicted by the model; instead, `smell_rules.design_severity` computes it deterministically from the model's extracted metrics.

A single stdio MCP server (`smell-advisor`) loads the 4-bit `Qwen2.5-1.5B-Instruct` base model once and attaches both LoRA adapters, exposing `read_design_doc`, `detect_design_smells`, and `detect_code_smells`. It imports prompts directly from `smell_rules.py`, enforces context budgets (4,096 tokens for design with 768 output tokens reserved; 3,072 for code with 384 reserved), supports `finetuned`, `base_fair`, and `base_skill` modes, and retries once with mild sampling (`temperature=0.3, top_p=0.9`) on invalid JSON.

Validated findings are compiled into a Markdown DAD table sorted by severity. Members of each dependency cycle are grouped into one row (for example, `ApprovalWorkflow -> LedgerManager -> ApprovalWorkflow`), and each row includes the extracted evidence and suggested fix.

## 4. Adapter Training and OOD Evaluation

Both adapters use 4-bit `Qwen2.5-1.5B-Instruct` with LoRA (`r=16`, `alpha=16`, all attention and MLP projections; 1.18% trainable parameters), trained with Unsloth (`2026.11.12`, PyTorch `2.14.1+cu130`, Transformers `5.17.0`, TRL `1.15.0`, PEFT `0.21.2`) using assistant-only loss, per-epoch validation, and per-epoch checkpointing (`load_best_model_at_end=True`). Token-length checks with the Qwen2.5 tokenizer confirmed 0 sequence truncations and 0 response truncations across all splits.

- **Design adapter:** 6,000 train / 300 val, Tesla T4, 2 epochs (750 steps), effective batch size 16, lr `2e-4`, `max_seq_length=4096`, `max_new_tokens=768`, final train loss 0.126 (2.22 h).
- **Code adapter:** 5,000 train / 250 val, NVIDIA L4, 3 epochs (1,875 steps), effective batch size 8, lr `1e-4`, `max_seq_length=3072`, `max_new_tokens=384`, final train loss 0.023 (46 min).

### 4.1 Design Smell Adapter Results

| Split | n | Micro P | Micro R | Micro F1 | Macro F1 | Exact | Clean Acc | Invalid JSON | Derived Sev Acc | Rule Baseline F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `design_test_id` | 600 | 0.407 | 0.661 | 0.503 | 0.713 | 0.288 | 52/162 | 0/600 | 69.2% | 1.000 |
| `design_test_ood_style` | 300 | 0.392 | 0.587 | 0.470 | 0.614 | 0.233 | 17/73 | 0/300 | 56.8% | 1.000 |
| `design_test_ood_names` | 300 | 0.391 | 0.613 | 0.477 | 0.695 | 0.243 | 19/77 | 1/300 | 65.0% | 1.000 |
| `design_test_ood_scale` | 200 | 0.321 | 0.590 | 0.416 | 0.645 | 0.060 | 3/34 | 0/200 | 67.4% | 1.000 |

Per-smell F1 (design):

| Split | God Class | Hub-like | Wide Hierarchy | Data Class | Cyclic Dependency | Deep Hierarchy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `design_test_id` | 0.948 | 0.895 | 0.932 | 0.902 | 0.283 | 0.319 |
| `design_test_ood_style` | 0.733 | 0.816 | 0.813 | 0.698 | 0.336 | 0.288 |
| `design_test_ood_names` | 0.944 | 0.941 | 0.916 | 0.900 | 0.291 | 0.178 |
| `design_test_ood_scale` | 0.940 | 0.838 | 0.907 | 0.883 | 0.198 | 0.101 |

The four 1-hop counting smells (God Class, Hub-like Modularization, Wide Hierarchy, Data Class) all reach 0.895-0.948 F1 on ID and remain strong on unseen names (0.900-0.944) and 39-class diagrams (0.838-0.940). Overall micro-precision (0.407) is pulled down by the two multi-hop graph-traversal smells (Cyclic Dependency 0.283, Deep Hierarchy 0.319), where a false cycle adds 2-5 false-positive class entries at once.

### 4.2 Code Smell Adapter Results

| Split | n | Micro P | Micro R | Micro F1 | Macro F1 | Exact | Clean Acc | Invalid JSON | Rule Baseline F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `code_test_id` | 500 | 0.993 | 0.986 | 0.989 | 0.990 | 0.974 | 90/90 | 0/500 | 1.000 |
| `code_test_ood_style` | 250 | 0.959 | 0.949 | 0.954 | 0.955 | 0.940 | 51/51 | 0/250 | 1.000 |
| `code_test_ood_names` | 250 | 0.975 | 0.978 | 0.977 | 0.977 | 0.968 | 54/54 | 0/250 | 1.000 |
| `code_test_ood_scale` | 150 | 0.995 | 0.986 | 0.991 | 0.991 | 0.980 | 39/39 | 0/150 | 1.000 |
| `code_test_ood_lexical` | 300 | 0.977 | 0.949 | 0.963 | 0.962 | 0.917 | 64/64 | 0/300 | 1.000 |

Per-smell F1 (code):

| Split | Long Parameter List | Primitive Obsession | Long Method | Magic Number Risk |
| --- | ---: | ---: | ---: | ---: |
| `code_test_id` | 0.982 | 0.991 | 1.000 | 0.986 |
| `code_test_ood_style` | 0.957 | 0.977 | 0.919 | 0.968 |
| `code_test_ood_names` | 0.956 | 1.000 | 0.959 | 0.994 |
| `code_test_ood_scale` | 0.991 | 1.000 | 0.985 | 0.990 |
| `code_test_ood_lexical` | 0.977 | 0.963 | 1.000 | 0.908 |

Clean accuracy is 298/298 (100%) and invalid JSON is 0/1,450 across all five splits. On `code_test_ood_lexical`, the model scores 0.963 micro-F1 on unseen synonyms (`vat`, `gst`, `iban`, `pincode`, `ttl`, `maxAttempts`) that never appeared in training or the prompt, showing semantic generalization beyond fixed keyword lists.

## 5. Standalone DAD Pipeline Evaluation (600 Generated Files)

`dad_pipeline.ipynb` evaluates 15 hand-checked multi-domain projects (27 gold design smells, 31 gold code smells, all 10 smell categories, and 4 clean/hard-negative diagrams) across 8 conditions and 5 runs per condition (600 generated Python files total):

1. `baseline`: requirements and Mermaid diagram only.
2. `generic_nudge`: generic "avoid smells" instruction, no DAD (isolates prompt-nudge effect).
3. `A_finetuned_dad`: fine-tuned 1.5B LoRA adapters via MCP -> DAD.
4. `B_untrained_fair_dad`: untrained Qwen2.5-1.5B with the exact same `smell_rules` prompt as A.
5. `B_untrained_skill_dad`: untrained Qwen2.5-1.5B with the skill-table prompt.
6. `oracle_dad`: deterministic `smell_rules.py` parser -> DAD (rule-based ceiling).
7. `misleading_dad`: advisory pointing to clean/wrong classes and members.
8. `gemini_detector_dad`: Gemini prompted with `smell_rules` -> DAD.

All 600 generated files compile and import cleanly.

| Condition | Avg Smells / Project | Change vs. Baseline | Method Coverage (Raw) | Method Coverage (Normalized) |
| --- | ---: | ---: | ---: | ---: |
| No advice (`baseline`) | 2.76 | - | 0.41 | 0.88 |
| Generic reminder (`generic_nudge`) | 1.63 | -40.9% | 0.21 | 0.68 |
| Wrong advice (`misleading_dad`) | 1.53 | -44.6% | 0.22 | 0.70 |
| Untrained, same prompt (`B_untrained_fair_dad`) | - | - | 0.29 | 0.85 |
| Fine-tuned 1.5B SLM (`A_finetuned_dad`) | 0.85 | -69.2% | 0.23 | 0.69 |
| Oracle rules (`oracle_dad`) | 0.89 | -67.8% | 0.20 | 0.64 |
| Gemini as detector (`gemini_detector_dad`) | 0.91 | -67.0% | 0.18 | 0.66 |

Observations:
- **Nudge vs. targeted advice:** Generic nudging (1.63) and misleading advice (1.53) explain roughly half the reduction from baseline (2.76). Accurate diagram-specific advice cuts smells in half again (0.85-0.91).
- **SLM parity with Oracle and Gemini:** `A_finetuned_dad` (0.85) achieves the lowest smell count, matching `oracle_dad` (0.89) and `gemini_detector_dad` (0.91).
- **Method coverage trade-off:** Raw AST matching undercounts coverage because Gemini renames camelCase Mermaid methods to Python `snake_case`. After manual normalization, conditions that actively refactor smells (`A` 0.69, `oracle` 0.64, `gemini` 0.66) retain fewer original method names than `baseline` (0.88) and `B_fair` (0.85), because splitting God Classes and Long Methods legitimately renames or extracts methods.

## 6. Live Case Study: Verbatim `expense_ledger` Diagram

We ran [case_study/expense_ledger_case_study.ipynb](case_study/expense_ledger_case_study.ipynb) live on a T4 GPU with `gemini-3.5-flash-lite` on the unmodified `expense_ledger` class diagram from the shared benchmark (15 classes, 12 dependencies, 6 inheritance edges, mixed colon/space syntax, Python `snake_case`, and unseen synonym `Account.iban`).

### 6.1 Detection Quality and NVML Energy (Idle GPU = 27.44 W)

| Detector | Design P / R / F1 | Code P / R / F1 | Detection Time | Local Net GPU Energy | Extra Cloud Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fine-tuned 1.5B SLM (`SLM v2`) | 0.50 / 0.50 / 0.50 | 0.83 / 0.83 / 0.83 | 30.18 s | 447.2 J (0.12 Wh) | 0 |
| Gemini (`gemini-3.5-flash-lite`) | 0.80 / 1.00 / 0.89 | 0.00 / 0.00 / 0.00 | 3.46 s | 0 J local | 3,029 (2,137 in / 892 out) |
| Oracle (`smell_rules.py`) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | <0.01 s | ~0 J (CPU) | 0 |

The 1.5B design adapter caught both 1-hop counting smells (`God Class: LedgerManager`, `Data Class: Claim`) and missed the 2-class cycle (`ApprovalWorkflow <-> LedgerManager`), flagging a false cycle (`StatementBuilder <-> Account`). The 1.5B code adapter caught 5 of 6 gold smells (0.83 F1), whereas Gemini-as-detector scored 0.00 F1 on code smells.

### 6.2 Live Code Generation Results

| Condition | Compiles / Imports | Classes | LOC | AST Smells Total | Too Many Args | God Classes | Magic Numbers | pylint R09 | Radon CC Max | Radon MI | Writer Tokens (in / out) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | True / True | 15 | 256 | 17 | 2 | 1 | 14 | 5 | 6 | 39.9 | 935 / 3,285 |
| `generic_nudge` | False / False | - | - | - | - | - | - | - | - | - | 977 / 3,255 |
| `A_finetuned_dad` | True / True | 18 | 266 | 7 (-58.8%) | 3 | 0 | 4 | 7 | 6 | 36.1 | 1,322 / 3,389 |
| `oracle_dad` | True / True | 18 | 322 | 10 (-41.2%) | 2 | 1 | 7 | 5 | 6 | 33.5 | 1,295 / 3,809 |
| `gemini_detector_dad` | True / True | 18 | 337 | 15 (-11.8%) | 3 | 1 | 11 | 7 | 6 | 36.7 | 1,169 / 3,852 |

`A_finetuned_dad` produced the lowest smell count (7 vs. 17 baseline, 10 oracle, 15 Gemini), cut magic numbers from 14 to 4, was the only condition to remove the God Class, compiled and imported cleanly, and stayed compact (266 LOC) at 447.2 J net GPU energy. `generic_nudge` produced a syntax error, and `gemini_detector_dad` spent 3,029 extra cloud tokens while leaving 15 AST smells in the code.

## 7. Energy, Efficiency, and Scope Boundary

- **Local GPU energy:** Measured via NVML's hardware total-energy counter minus idle draw. On the live `expense_ledger` case study, both 1.5B adapters combined used 447.2 J (30.18 s). Across the team's shared multi-file benchmark (`bench/`), Method A averaged ~14 s and ~1.5 kJ once per project (+ ~1.4k DAD input tokens), compared to ~22 s and ~5.0 kJ per run for Method B's 7B post-generation judge.
- **Cloud vs. local reporting:** Because the Gemini API reports token counts rather than server-side energy, local GPU Joules and cloud API tokens are reported separately. `oracle_dad` is the fastest and lowest-energy detector (~0 J GPU, <10 ms CPU) when diagrams strictly follow formal syntax and known keywords; `A_finetuned_dad` adds lexical/style generalization and schema reliability without extra cloud detection calls.
- **Standalone vs. shared multi-file benchmark:** In single-file Mermaid-to-Python generation (both the 600-file study and the live `expense_ledger` run), Method A substantially reduces smells (2.76 to 0.85 and 17 to 7). In the shared multi-file benchmark (`bench/`), where pre-written module layouts and unit-test interfaces constrain class structure tightly, pre-generation advice did not significantly change code over baseline, and post-generation repair (Method B) was more effective.

## 8. Limitations

1. **Rule-defined ground truth:** Synthetic training and OOD evaluation measure rule recovery under distribution shift rather than human-annotated smell accuracy; the deterministic parser (`oracle_dad`, F1 = 1.000) is included explicitly as a baseline.
2. **Name heuristic for Long Method:** Class diagrams do not contain method bodies, so Long Method is approximated from `And`-joined multi-verb names.
3. **Multi-hop graph traversal:** A 1.5B autoregressive model is weak on Cyclic Dependency (0.283) and Deep Hierarchy (0.319). A hybrid detector combining a deterministic graph pass for cycles/depth with the fine-tuned 1.5B SLM for local and semantic smells is the cleanest production architecture.
