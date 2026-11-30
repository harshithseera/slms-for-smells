# Live Case Study: `expense_ledger`

End-to-end live run of Method A on the verbatim `expense_ledger` UML class diagram from the shared benchmark (`15 classes, 12 dependencies, 6 inheritance edges`), executed on a T4 GPU with `gemini-3.5-flash-lite`.

Files:
- [expense_ledger.mmd](expense_ledger.mmd) — verbatim Mermaid class diagram.
- [expense_ledger_case_study.ipynb](expense_ledger_case_study.ipynb) — executed notebook with all cell outputs.
- [expense_ledger_case_study_live.zip](expense_ledger_case_study_live.zip) — generated DADs, Python files for all 5 conditions, and `expense_ledger_results.csv`.

## 1. Detection Quality and NVML Energy (Idle GPU = 27.44 W)

| Detector | Design P / R / F1 | Code P / R / F1 | Detection Time | Local Net GPU Energy | Extra Cloud Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fine-tuned 1.5B SLM (`SLM v2`) | 0.50 / 0.50 / 0.50 | 0.83 / 0.83 / 0.83 | 30.18 s | 447.2 J (0.12 Wh) | 0 |
| Gemini (`gemini-3.5-flash-lite`) | 0.80 / 1.00 / 0.89 | 0.00 / 0.00 / 0.00 | 3.46 s | 0 J local | 3,029 (2,137 in / 892 out) |
| Oracle (`smell_rules.py`) | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | <0.01 s | ~0 J (CPU) | 0 |

The 1.5B design adapter found both 1-hop counting smells (`Data Class: Claim`, `God Class: LedgerManager`), missed the 2-class cycle (`ApprovalWorkflow <-> LedgerManager`), and flagged one false cycle (`StatementBuilder <-> Account`). The 1.5B code adapter found 5 of 6 gold smells (0.83 F1), while Gemini-as-detector scored 0.00 F1 on code smells.

## 2. Code Generation Comparison (`gemini-3.5-flash-lite`)

| Condition | Compiles / Imports | Classes | LOC | AST Smells Total | Too Many Args | God Classes | Magic Numbers | pylint R09 | Radon CC Max | Radon MI | Writer Tokens (in / out) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline` | True / True | 15 | 256 | 17 | 2 | 1 | 14 | 5 | 6 | 39.9 | 935 / 3,285 |
| `generic_nudge` | False / False | - | - | - | - | - | - | - | - | - | 977 / 3,255 |
| `A_finetuned_dad` | True / True | 18 | 266 | 7 (-58.8%) | 3 | 0 | 4 | 7 | 6 | 36.1 | 1,322 / 3,389 |
| `oracle_dad` | True / True | 18 | 322 | 10 (-41.2%) | 2 | 1 | 7 | 5 | 6 | 33.5 | 1,295 / 3,809 |
| `gemini_detector_dad` | True / True | 18 | 337 | 15 (-11.8%) | 3 | 1 | 11 | 7 | 6 | 36.7 | 1,169 / 3,852 |

`A_finetuned_dad` achieved the lowest smell count (7 vs. 17 baseline, 10 oracle, 15 Gemini), cut magic numbers from 14 to 4, was the only condition to eliminate the God Class, compiled and imported cleanly, and kept the code compact (266 LOC) at 447.2 J net GPU energy. `generic_nudge` failed to compile, and `gemini_detector_dad` used 3,029 extra cloud tokens while leaving 15 AST smells in the code.
