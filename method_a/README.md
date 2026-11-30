# Method A: Design-Time Smell Advisory (DAD)

Method A checks Mermaid UML class diagrams for design and code smells before code generation using two fine-tuned `Qwen2.5-1.5B-Instruct` LoRA adapters served over MCP, and passes a structured Design Advisory Document (DAD) to the code-generating LLM.

## Contents

- [Report for Method 1.md](Report%20for%20Method%201.md) — technical report covering the dataset, adapter evaluations, 600-file DAD pipeline study, and live case study.
- [dad_pipeline.ipynb](dad_pipeline.ipynb) — 8-condition, 15-project DAD pipeline (MCP server, NVML energy measurement, DAD builder, threaded generation, static/AST/radon/pylint checks, persistence, and paired bootstrap CIs).
- `files/` — shared rule engine and dataset generator (`smell_rules.py`, `make_datasets.py`, `smell_datasets_v2.zip`).
- `detect-design-smells/` — design-smell LoRA training notebook, trained adapter (`artifacts/design_smell_lora.zip`), and skill specification (`skills/design_skill.md`).
- `detect-code-smells/` — code-smell LoRA training notebook, trained adapter (`artifacts/code_smell_lora.zip`), and skill specification (`skills/code_skill.md`).
- `case_study/` — live end-to-end case study on the `expense_ledger` diagram (`expense_ledger.mmd`, `expense_ledger_case_study.ipynb`, `expense_ledger_case_study_live.zip`, `CASE_STUDY.md`).
