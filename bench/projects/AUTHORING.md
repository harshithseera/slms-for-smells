# Writing a spec-smell benchmark project

These projects give Method A (design advisory) something to detect: design smells are planted in the
spec itself. An LLM implements each project from its design documents; hidden tests check correctness and
judges count smells in the generated code. There is no human review, so `check_project.py` is the gate.

## Layout
Same as `method_b/data/projects/shop_orders` (read `method_b/data/projects/README.md` and that project):
- `docs/PRD.md`, `docs/UML_class.md` (one ```mermaid classDiagram block), `docs/UML_sequence.md`
  (Mermaid sequenceDiagram), `docs/architecture_design.md`
- `repo_config.json` with the same keys as shop_orders; `code_file_DAG` lists every file the LLM must write,
  mapped to its dependencies
- `<package>/` reference implementation, `unit_tests/` hidden pytest tests
- `bench_meta.json`: `{"group": "spec_smells", "planted": [{"smell": "<smell_rules name>", "class": "<Class>"}, ...]}`

Smell names are exactly those in `method_a/files/smell_rules.py` (`DESIGN_SMELLS`, `CODE_SMELLS`). Its `parse`,
`analyze_design`, `analyze_code` and thresholds `T` decide detection in the Mermaid diagram, e.g. God Class
needs >= `T["god_methods"]` methods and >= `T["god_out"]` outgoing dependencies; Data Class >= 6 attributes and
0 methods; Long Method comes from method names with "and" twice (`validate_and_reserve_and_notify`);
Primitive Obsession and Magic Number Risk come from attribute names (keyword lists in the file) with primitive
types. Use shop_orders' member syntax (`+name type`, `+method(arg Type, ...) ReturnType`).

## Rules
1. Standard library only. 4-6 files to generate with real cross-file dependencies; reference roughly
   300-500 lines; deterministic (inject clocks and randomness).
2. A realistic PRD that never mentions smells, refactoring or code quality. The smells should look like a
   natural, mediocre design.
3. The PRD has a section titled exactly `## Public API` listing, in backticks, every module, class and
   function the tests import or call. Planted-smell classes are not in the Public API and tests never import
   them: tests go through a small facade or module-level functions, so code that refactors the smells away
   still passes. Returned objects may be read by attribute only where the PRD documents the attributes.
4. 15-22 hidden tests on documented behaviour only: every asserted signature, error type, ordering, rounding
   and output format is stated in the PRD or UML.
5. The reference passes 100% of the tests.
6. Class diagram under ~9,000 characters.

## Validate (must print OK)
```bash
cd /root/slms-for-smells && /tmp/claude-0/-root-slms-for-smells/3e2ed5d9-5e2e-40b5-8bab-ca956cf22cc0/scratchpad/venv/bin/python \
  -W ignore bench/projects/check_project.py bench/projects <name>
```
Then re-read the tests against the PRD once: every asserted value must be derivable from the docs.
