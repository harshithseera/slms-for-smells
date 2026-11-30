# Method B plan: code smells in LLM-generated code

**Goal:** find code smells in LLM-generated code with specialised SLM judges, use their
findings to guide fixes, and measure the effect on quality, correctness and cost.

The work has two parts. A rule fixed in advance decides whether Part 1b or Part 2 is run.

```
Part 1a: specs -> Gemini (baseline only) -> tests + labels
                              |
                    enough real smells?
                     |                |
                    YES               NO
                     |                |
                     v                v
Part 1b: compare feedback      Report the smell counts
during generation                     |
                     |                v
                     |         Part 2: add smells to the code,
                     |         repair it over several rounds,
                     |         compare methods and cost
                     |                |
                     +-------+--------+
                             v
                     Analysis and report
```

## Research questions

1. **Part 1a:** how many code smells does the LLM produce in these projects?
2. **Part 1b, if there are enough:** does SLM feedback during generation reduce smells
   without reducing correctness, and at what cost?
3. **Part 2, if there are too few:** compared with LLM-only review and unfiltered static
   findings, does SLM-filtered feedback reduce the cost of removing smells while
   preserving behaviour?

## Scope

- **Models:** Gemini writes and fixes code. Six SLM judges share `qwen2.5-coder:7b`, each
  with its own skill file. There is no fine-tuning.
- **Smells:** eight code smells.
  - Static rules: long method, long parameter list
  - Gate, then SLM judge: duplicated logic, magic numbers, primitive obsession, data
    clumps, message chains, flag argument
- **Smelly, not buggy:** Part 2 starts from working code that passes its tests. Fixing
  functional bugs is out of scope.
- **Development data:** `library_system` for generation and gymdesk for repair. Don't use
  either for main results.
- **Main projects:** `shop_orders` and `event_scheduler`. Don't tune on them.
- **Hidden content:** models never see hidden tests, test results, reference code or
  labels.
- **Standalone study:** this plan doesn't compare Method B with other methods in the
  project. Design smells and temporal smells are out of scope.

## Current status

- [x] Static facts, rules, gates, SLM judges and skill files
- [x] Scan, one-pass repair, per-file attribution and repair statistics
- [x] gymdesk detection, current skill files: precision 0.88, recall 0.93
- [x] One-pass repair experiments on gymdesk, HTTPie and MkDocs
- [x] Code for `baseline`, `in_loop` and `in_loop_static` generation
- [x] Unit tests pass (191, using fake models)
- [x] Usable generation results (pilot and Part 1a)
- [x] Part 1a tools
- [x] Part 1a results: 4.0 smells per repeat, so **Part 2 was chosen**
- [x] Shared tools for Part 2 (`fixing/`): prompt guard, LLM reviewer and cross-file fixes.
- [x] `smells features` and `smells iterate`, piloted with real models on gymdesk
- [x] Part 2 starting code and labels: 630 lines, 42 of 42 tests passing, 14 smells
- [x] Part 2 repairs, final labels and analysis (reduced scope: one project, one repeat)
- [x] One exploratory `in_loop` run per main project
- [ ] Report

---

## Phase 0: setup

`.env` is ignored by git. `configs/dev.yaml` reads the API key from it through
`api_key_env: GEMINI_API_KEY`. Never put the key itself in configs, logs or commits.
Run all commands from `method_b/` with the virtualenv active.

- [x] Check that the Gemini key loads from `.env` (no API request made)
- [ ] Start Ollama with `OLLAMA_CONTEXT_LENGTH=16384 ollama serve`
- [ ] Run `smells check --config configs/dev.yaml`. It calls both models. Its context
      probe is deliberately oversized, so compare any failure with real prompt sizes
- [ ] Run `smells reference --project library_system shop_orders event_scheduler`.
      Expect 21, 20 and 22 passing tests

## Phase 1: build the shared tools

Use fake models for this phase.

### Runs and summaries
- [x] Give every run a stable ID, and resume without repeating completed runs (`--set`)
- [x] Separate infrastructure failures (quota, network, server) from model failures
      (missing, invalid or incorrect code). Rerun only infrastructure failures, and keep
      model failures in the results. Pipeline errors are separate: fix them before rerunning
- [x] Stop cleanly when the API quota runs out. Don't score partial output as a
      completed run
- [x] Add generation runs to `smells stats`: individual results, means and ranges for
      tests, smell counts, code size, calls, tokens and time

### Quality checks
- [x] Add pylint's `magic-value-comparison` check (`pylint.extensions.magic_value`). It
      only covers literals in comparisons, so report it separately. It also flags
      strings, so count numbers separately
- [x] Report pylint failures as errors, never as zero smells
- [x] Keep the existing pylint, maintainability and import-cycle checks. Pylint covers
      only part of the smell set, so the labels are the main smell measure

### Labels
- [x] Create label sheets that cover **all the code**, not only gate candidates. Include
      the smell definitions and enough context to judge cross-file smells
- [x] Count one smell at one target as one instance. Count each related group of
      duplicates or data clumps once. Count primitive obsession once per concept (such
      as money) in each run's code, listing every affected function in one row
- [x] Allow smell, not a smell and borderline labels. Leave borderline cases out of the
      main counts and report them separately
- [x] Hide run details and model verdicts. Shuffle the runs, and keep the key separate
- [x] Use the static rules' size limits for long methods and long parameter lists. Show
      the sizes of every function, without marking those over a limit
- [x] Don't score until every file is marked as reviewed. Reject invalid labels and
      changed code
- [x] Save the decision rule with the key before labelling, and use that copy to decide
- [x] Support a second person labelling a random sample independently. Report agreement
      before resolving differences, and save the original labels

### Tests
- [x] Test resume, failure types and summaries
- [x] Check that hidden content never appears in prompts
- [x] Test labelling, agreement, scoring and the decision rule's limits
- [x] All unit tests pass

**Done when:** a baseline run with a fake model can be resumed, scored, labelled and
summarised.

---

# Part 1: start from specifications

The input is a PRD, UML class and sequence diagrams, and an architecture document.

## Phase 2: pilot and freeze Part 1a

- [x] Review the main projects' designs and hidden tests before generating their code.
      Every tested behaviour must be in the design documents
- [x] Pilot baseline generation, testing and labelling on the dev project:
  ```bash
  smells run --mode baseline --project library_system --set pilot --config configs/dev.yaml
  smells label make results/runs/pilot --out results/labels/pilot --config configs/dev.yaml
  ```
- [x] Check that the summary matches the logs and generated files. Fix pipeline
      problems using the dev project only
- [x] Fill in `configs/benchmark.yaml` from the working dev config:
  - Gemini model, base URL and `api_key_env: GEMINI_API_KEY`
  - `seed: null` for Gemini, which rejects the `seed` field
  - `max_tokens: 16384` and `reasoning_effort: low`, unless the pilot shows a problem
  - `qwen2.5-coder:7b`, its exact Ollama digest and quantisation, and `json_mode: false`
- [x] Record the prompt, gate and skill versions, and set `frozen: true`
- [x] Freeze the labelling instructions and decision rule below
- [x] Commit and tag the frozen version

If a later bug affects results, fix it, tag a new version and rerun everything affected.

## Phase 3: Part 1a, measure smells in baseline code

- [x] Run the baseline three times on each main project (6 runs, about 39 Gemini calls
      before retries):
  ```bash
  smells run --mode baseline --project shop_orders event_scheduler --repeats 3 \
    --set part1a --config configs/benchmark.yaml
  ```
- [x] Check that every run has its hidden-test and quality results
- [x] Create the label packet, with a second set covering all 6 runs:
  ```bash
  smells label make results/runs/part1a --out results/labels/part1a_final --second 6 \
    --config configs/benchmark.yaml
  ```
- [x] Label all the code. Keep the key and run results hidden until labelling is done
- [x] Measure agreement before fixing any differences, then count the smells:
  ```bash
  smells label agree results/labels/part1a_final results/labels/part1a_final_second
  smells label score results/labels/part1a_final
  ```
- [x] Report smells by type, project and repeat, alongside code size and test results
- [x] Investigate missing files, import failures and low test pass rates before applying
      the rule: incomplete code can look clean. Keep model failures. If the cause is a
      pipeline bug, fix it and rerun all six runs
- [x] Apply the rule with `smells label score results/labels/part1a_final --decide`. Record the
      decision before running any feedback mode on the main projects. A provisional
      decision means that some code must be investigated first

### Decision rule
There are **enough smells** if both conditions hold across the three repeats:

1. The two projects together average **at least 10 confirmed smells per repeat**.
2. **Each project** averages **at least 3 confirmed smells per repeat**.

- **Yes:** run Part 1b. Part 2 isn't required.
- **No:** report the Part 1a results, skip Part 1b and run Part 2.

These cutoffs are practical choices, not statistical thresholds. With fewer than 10 smells,
one smell changes the total by more than 10%. Use only labelled smells in baseline
code, never SLM performance, to make the decision. Don't change the rule after seeing
the results.

The `shop_orders` PRD requires float money and rounding at several steps. Counting repeated
money rounding as one smell per run stops it from deciding the result on its own. If it's
found, report that the design contributed to it.

If there are too few smells, the finding is limited to **this model and these small,
well-specified projects**. It doesn't show that LLM-generated code has few smells in general.

## Phase 4: Part 1b, feedback during generation

**Run this phase only if the rule says yes.**

### Build
- [ ] Add `in_loop_gates`: send rule findings and all gate candidates, without SLM
      filtering. Use the gate's reason and the skill file's fix pattern
- [ ] Add `llm_review`: Gemini reviews its own code using the same eight smell
      definitions, findings format, severity filter and fix limits, but no gate, rule
      or SLM findings. Adapt the shared rules, which assume a flagged candidate, and
      count review and revision costs
- [ ] If a revision doesn't parse, keep the last version that does
- [ ] Replace the final pass, which fixes each file separately without checking the
      result, with one round of cross-file fixes:
  - Find only cross-file duplicates, and judge each pair once. `in_loop_gates` skips the
    judge, and `llm_review` uses Gemini to find them
  - Put the shared helper in the earlier file in dependency order, then update the later
    file. Don't create an import cycle
  - Keep the edits only if both files parse and every project module imports. Otherwise,
    restore both. Recheck the pair and log the result
- [ ] Use the same limits and safety checks in all three feedback modes
- [ ] Correct the docs: `in_loop_static` reports static rule findings and syntax errors,
      not gate candidates. Keep it only as an optional comparison
- [ ] Test feedback, limits, cost totals, rollback and prompt contents with fake models
- [ ] Pilot all four modes on `library_system`, record the costs, then freeze and tag

### Run

| Mode | Feedback | Purpose |
|---|---|---|
| `baseline` | None | Single-pass reference |
| `in_loop_gates` | Rules + all gate candidates | Feedback without SLM filtering |
| `in_loop` | Rules + gates + SLM judges | Proposed method |
| `llm_review` | Gemini's review of its own code | LLM-only feedback |

- [ ] Run 2 projects × 4 modes × 3 repeats = **24 runs**. Use **new baseline runs**: the
      Part 1a runs were used to choose this path
- [ ] Finish both projects and all modes for one repeat before starting the next. Rotate
      the mode order between repeats
- [ ] Blind-label all the final code from at least the first complete repeat
- [ ] Use the labelled baseline code from Part 1a to measure:
  - **gates:** recall against all labelled smells of the six judged types
  - **judge:** precision and recall among gate candidates
  - **combined:** precision and recall for the gates and judge together

  The judge reports primitive obsession per function. Group its findings by concept
  before comparing them with the labels

The planning estimate is up to 200 Gemini calls per repeat before extra retries or prompts.
Update it after the pilot.

Then go to Phase 8.

---

# Part 2: start from smelly code

**Run Phases 5–7 only if the rule says no.** The specs are used to generate the
starting code, but they aren't part of the repair input.

## Part 2 scope for this run (about 4 hours)

**This replaces the larger Part 2 design where they differ.** It was chosen after Part 1a,
but before any features were generated or repairs run. The larger design is still the plan
for later work.

- **Starting code:** `shop_orders` Part 1a repeat 3 (382 lines, 20 of 20 tests passing).
  Using one project keeps the work within the time available. It also has more gate
  candidates than `event_scheduler` (23 and 8), so it tests filtering more.
- **Features:** Gemini adds (1) coupons, then (2) partial returns and refunds. Each request
  describes only the behaviour and doesn't mention smells. The expected size is 500-700 lines.
- **Feature tests:** a separate model writes the specs, hidden tests and a reference solution
  before Gemini starts. The reference must pass every test. Gemini sees the PRD, the
  current code, the new spec and earlier feature specs, but never the tests or results. Each feature gets up to 3 attempts, all logged. Keep the first that
  passes all the old and new tests. If none do, keep the last version that passed.
- **Adding smells:** if the code has at least 10 labelled smells after the features, add
  none. Otherwise, add 10-15, plus some clean lookalikes. Report existing, feature and
  added smells separately. Every test must still pass.
- **Repairs:** `slm`, `llm_only` and `all_candidates`, once each from the same frozen code,
  with up to **2 rounds**. All three methods must be run.
- **Limits:** one project and one repeat give preliminary results. They can't show how much
  results vary or whether they apply to larger codebases.

### Starting code for this run

| Step | Lines | Hidden tests | Labelled smells | Borderline | Agreement between label sets |
|---|---|---|---|---|---|
| Part 1a repeat 3 | 382 | 20 of 20 | 3 | – | – |
| After both features | 518 | 42 of 42 | 6 | 3 | 91% |
| After adding smells (round 0) | 630 | 42 of 42 | **14** | 4 | 82% |

- **Features:** Gemini passed all the tests on its first try for both features (2 calls,
  13,956 input and 4,920 output tokens). Each step was labelled separately, and some
  existing code was judged differently. So the rise from 3 to 6 smells doesn't show that
  the features caused 3 new ones.
- **Adding smells:** there were 6 smells after the features (9 counting borderline cases), so
  the rule applied. `add_smells_task.md` has the task and `added.csv` lists what was added:
  12 smells and 5 clean lookalikes. No lookalike was labelled a smell.
- **Target missed:** the target was 10-15 added smells. Of the 14 labelled smells, 6 were
  clearly added, 6 were existing or came from the features, and 2 have an unclear origin.
  We kept this version because of the time limit, and decided this before any repair run.
- **Types:** the 14 smells cover seven of the eight types. The only data clump is borderline.
- **Not fully independent:** adding the smells and settling the label differences weren't
  fully independent steps, although they were done in separate sessions. This is a
  limitation. The 9 smells in both original label sets don't depend on the settling step.
- **Frozen files:** code `560cced763ec0172`; `start_labels.csv` `c5705a095c192336`. Labels are kept
  outside `start/`, and no repair method reads them.
- **gymdesk pilot (pipeline check only):** all three methods finished, and no judge prompts
  were cut off. An earlier attempt failed because of a relative Python path, which was fixed
  before the freeze. gymdesk was used for tuning, so the pilot doesn't compare the methods.
- **Cross-file data clumps:** the fixer can't handle these, so they're logged as skipped.

## Phase 5: create the starting sets

- [x] For each main project, choose the first Part 1a run that passes every hidden test.
      Don't choose based on its smells
- [ ] If none pass, generate up to three more versions and use the first that passes
      every hidden test. Record every attempt. If none pass, choose a replacement
      project before comparing repair methods
- [ ] Make two versions of each project with different added smells, for **4 starting
      sets**. Aim for 10–15 added smells in each, covering all eight types across the
      sets where they fit naturally
- [ ] Add clean lookalikes that meet a gate's conditions but aren't smells. Vary
      locations and difficulty, and don't leave comments or names that reveal the answers
- [ ] Write the smells by hand or with a model other than the repair model. Check
      them, and record how they were made
- [ ] Don't add or remove smells based on what a detector or repair method finds
- [ ] Check that every hidden test still passes
- [ ] Review all the code and label the added smells, lookalikes and
      smells that were already there. Report existing and added smells separately
- [ ] Save each set in a uniquely named folder with its tests, and keep its labels
      outside the folder. Check that test files are left out of scans and repair prompts.
      Unique names also stop runs from sharing a cached test baseline
- [ ] Freeze the code, tests and labels, and record their hashes

The four sets come from two projects, so they aren't four independent examples. Their
added smells don't show how often smells occur naturally.

## Phase 6: build iterative repair

```
frozen working code with smells (round 0)
          |
          v
     find smells <-----------------------------+
          |                                    |
          +-- none found -> stop               |
          v                                    |
     fix affected files                        |
          v                                    |
     check parsing and imports                 |
     (undo broken edits)                       |
          v                                    |
     save code and costs; run tests            |
     (results never shown to a model)          |
          |                                    |
          +-- fewer than 3 rounds -------------+
              otherwise -> stop
```

| Method | Finds smells | Fixes them | Purpose |
|---|---|---|---|
| `all_candidates` | Rules + gates | Gemini | Repair without SLM filtering |
| `slm` | Rules + gates + SLM judges | Gemini | Proposed method |
| `llm_only` | Gemini, using the same smell definitions | Gemini | LLM-only baseline |

The untouched starting code is the no-repair reference. `all_candidates` helps separate
the effect of SLM filtering from that of the rules and gates.

- [ ] Add `smells iterate`, reusing the existing scan and repair code. The current
      `smells repair` command only runs one pass
- [ ] Stop when the method finds no reportable smells or has completed three rounds. Log
      the reason and any rounds that change nothing. Finding nothing doesn't prove that
      the code is clean
- [ ] Add `llm_only` detection: one review call per file in the first round, with related
      code for cross-file checks. Use the same eight smell definitions, findings format
      and severity filter as `slm`, but no gate, rule or SLM findings. Adapt the shared
      rules, which assume a flagged candidate
- [ ] Use the same fixer, repair prompt, round limit, retry limits and safety checks for
      all three methods
- [ ] After the first round, recheck only edited files and cross-file candidates that
      involve them. In `llm_only`, recheck edited files with their related code. Carry
      forward unresolved findings for unchanged code in every method
- [ ] Reuse SLM results only within a run, and only when the full prompt, model and
      settings match. Log reused results separately from new calls
- [ ] Fix cross-file duplicates as one change. Keep both edits only if both files parse
      and every project module imports. Otherwise, restore both. Leave other cross-file
      smells in the results and report any that can't be fixed
- [ ] After each round, save the code, findings, edits, rollbacks, test results and costs.
      Don't use test results to guide, accept, undo or stop repairs
- [ ] Count all detection, repair and retry costs, including failed edits and rollbacks.
      Leave evaluation time out of repair time
- [ ] Add resume support and repair summaries
- [ ] With fake models, test stopping, resume, SLM result reuse, rollback, cost totals
      and prompt contents
- [x] Pilot all three methods on gymdesk, record the costs and fix pipeline problems
- [x] Freeze and tag the Part 2 code, config, prompts and skills. Don't tune them on the
      starting sets

## Phase 7: run Part 2

- [ ] Run 4 starting sets × 3 methods × 3 repeats = **36 runs**. Each run starts from
      the same frozen code for its set
- [ ] Finish all sets and methods for one repeat before starting the next. Rotate the
      method order between repeats, and use the same machine and power setup
- [ ] Blind-label all the final code from at least the first complete repeat. For each
      original smell, record fixed, partly fixed or still present. Also label new smells
      and unnecessary changes to clean lookalikes
- [ ] Use the round-0 labels to measure detector precision and recall for each method.
      For `slm`, report gate, judge and combined results for the six judged smells

The planning estimate is up to 312 Gemini calls per repeat before retries and extra
cross-file calls. It assumes 26 files across the four sets and one `llm_only` review call
per file per round. Update it after the pilot. The API quota seen so far is 500 requests
per day, so leave room for retries.

### Part 2 measures

| Area | Measures |
|---|---|
| Smells | Original smells fixed, partly fixed or still present; new smells |
| Correctness | Share of the original passing tests that still pass after each round |
| Cost | Gemini calls and tokens; SLM calls, tokens and time; total repair time |
| Changes | Lines changed, rollbacks and clean lookalikes changed unnecessarily |

Compare final quality with total cost, alongside test results. Treat automated smell
checks after each round as a rough guide. Show labelled progress by round only
if those versions are also labelled.

**Cost per net smell fixed** = total cost ÷ (original smells fully fixed − new smells)

- Don't count partly fixed smells as fixed
- Calculate this separately for Gemini tokens, SLM time and total repair time
- Use only runs with labelled final code. For each starting set and method, divide
  the total cost of those runs by their total net smells fixed
- If the net number is zero or negative, report "no net improvement" instead of a ratio
- Always show total costs, smell counts and test results alongside the ratio

---

## Phase 8: analysis

- [ ] Report Part 1a, whichever path is chosen
- [ ] Compare methods within each project or starting set, and within each repeat. Show
      individual results, means and ranges before any combined result
- [ ] Report smell counts and code size alongside smells per KLOC. Don't add overlapping
      counts from different tools together
- [ ] Keep Gemini and SLM costs separate: their tokens don't have equal cost
- [ ] Report results based on labels only for the repeats that were labelled
- [ ] Don't treat a finding that is no longer flagged as fixed without checking it
- [ ] Show examples of successful and failed fixes, false positives and broken behaviour
- [ ] Report mixed, negative and null results. Two projects are too few for broad claims.
      If only one comparison repeat is complete, call its results exploratory

| Claim | Evidence needed |
|---|---|
| Few smells in baseline code | Part 1a doesn't meet the rule, and low counts aren't explained by incomplete code; limited to this model and these projects |
| SLM feedback helps during generation | Part 1b: `in_loop` has fewer smells than `baseline` without a lower test pass rate |
| SLM filtering helps during generation | Part 1b: `in_loop` has a better quality, correctness or cost trade-off than `in_loop_gates` |
| SLMs reduce LLM use during generation | Part 1b: `in_loop` uses fewer Gemini tokens than `llm_review` at similar quality and correctness |
| SLMs reduce the LLM cost of repair | Part 2: `slm` uses fewer Gemini tokens per net smell fixed than `llm_only`, with similar final quality and test results |
| SLM filtering helps repair | Part 2: `slm` has a better quality, correctness or cost trade-off than `all_candidates` |

For every cost claim, also report SLM time and total time. A lower Gemini cost doesn't by
itself mean a lower total cost.

## Phase 9: optional experiments

Start these after the required results are complete. Don't use them to change the frozen
setup.

- [ ] **Generic LLM repair (Part 2):** use Gemini with a "clean up this code" prompt and no
      smell definitions. Keep the same round limit and safety checks
- [ ] **SLM fixer:** use the local 7B model to make one repair pass on gymdesk from the
      existing SLM findings. Override all Gemini settings in a separate config, use a
      new output folder and set a time limit. Compare it with Gemini on the same findings
- [ ] **Another judge:** compare `qwen3:8b` with the 1.5B and 7B judges on gymdesk. Use the
      same pipeline version for all three. Check that thinking output doesn't use up the
      token limit. Don't choose a different model for each smell: 15 labelled smells
      is too few
- [ ] **Feedback on clean code (if Part 2 was chosen):** run `in_loop` once per main
      project to check for unnecessary edits, broken tests and cost. Call it exploratory

The one-pass HTTPie and MkDocs results are supporting evidence on real code. They aren't
LLM-generated starting sets and don't measure iterative repair.

## Phase 10: report and reproducibility

- [ ] Report the decision rule, Part 1a results and path chosen. Keep earlier one-pass
      repair results separate from the new results
- [ ] If Part 2 was run, call it **iterative repair of LLM-generated code with added
      smells**. Don't describe it as preventing smells during generation
- [ ] Update `README.md`, `docs/in_loop.md` and the config comments
- [ ] Explain the changes from the proposal, and agree them with the team:
  - Method B is evaluated on its own, without the proposed comparison between methods
  - Custom projects replace DevBench, where 6 of 10 Python projects have only one file.
    The report draft currently promises DevBench
  - Pylint and labels replace PyExamine/DPy
  - If Part 2 was run, iterative repair replaces the main generation-feedback experiment
  - Temporal smells are out of scope, and energy isn't measured
- [ ] State the limits: two main projects, AI-assisted designs and tests, judgement in
      labels, artificial smells in Part 2, variable Gemini output and laptop timing
- [ ] Update `docs/ai_usage.md` with AI use and how the outputs were checked
- [ ] Save the frozen configs, code, starting sets, summaries, logs, labels and tables.
      Check them for secrets before sharing
- [ ] Choose which results to commit. New files in `method_b/results/` are ignored by
      default, as is `docs/ai_usage.md`
- [ ] Check that the saved results recreate the tables

## Priorities

1. **Always required:** Part 1a, with its tests, full-code labels and recorded decision
2. **Required for the chosen path:** one complete repeat of every method, blind labels,
   and correctness, quality and cost results
3. **Next:** the second and third comparison repeats
4. **Optional:** the experiments in Phase 9

If scope is reduced, remove the optional experiments first, then the third comparison repeat,
then the second. Keep every method and starting set in each completed repeat. Don't reduce
the three Part 1a repeats: the decision rule depends on them.

## Results tracker

### Part 1a: baseline smells
Enter each repeat as `confirmed smells / tests passed`.

| Project | Repeat 1 | Repeat 2 | Repeat 3 | Mean confirmed smells |
|---|---|---|---|---|
| `shop_orders` | 2 / 18 of 20 | 1 / 18 of 20 | 3 / 20 of 20 | 2.0 |
| `event_scheduler` | 2 / 22 of 22 | 2 / 22 of 22 | 2 / 22 of 22 | 2.0 |
| **Combined** | 4 / 40 of 42 | 3 / 40 of 42 | 5 / 42 of 42 | 4.0 |

**Decision:** [ ] Part 1b (enough smells) / [x] Part 2 (too few smells)

- **Smells by type (12):** 6 long methods, 3 primitive obsession (repeated money rounding,
  where the design requires `float`), 2 magic numbers and 1 duplicated logic. There were
  also 7 borderline cases, which aren't counted. Including them would give 19 (6.3 per
  repeat), still below 10.
- **Agreement:** 63% between the two original label sets (16 and 19 smells, 11 in both). A
  third check settled the differences using rules saved beforehand.
- **Test failures:** `shop_orders` repeats 1 and 2 failed `test_place_order` and
  `test_cancel`. Gemini left `cancel` unfinished and `get_receipt` out, after 907 output
  tokens (limit 16,384). We found no pipeline error, so these count as model failures and
  the runs are kept. The score command calls the decision provisional because of them. We
  then confirmed it: a *yes* would need 18 more smells, including 3 in each project.
- **Part 2 source runs:** `shop_orders` repeat 3 and `event_scheduler` repeat 1. They are
  the first runs that pass every hidden test.

### Part 1b: feedback during generation (if chosen)
Use mean (range) across repeats. For confirmed smells, use labelled repeats only and state
how many were labelled.

| Project | Mode | Tests passed | Confirmed smells | Lines of code | Gemini tokens | SLM time (s) | Total time (s) |
|---|---|---|---|---|---|---|---|
| `shop_orders` | `baseline` | | | | | | |
| `shop_orders` | `in_loop_gates` | | | | | | |
| `shop_orders` | `in_loop` | | | | | | |
| `shop_orders` | `llm_review` | | | | | | |
| `event_scheduler` | `baseline` | | | | | | |
| `event_scheduler` | `in_loop_gates` | | | | | | |
| `event_scheduler` | `in_loop` | | | | | | |
| `event_scheduler` | `llm_review` | | | | | | |

### Part 2: results for this run (reduced scope)

All three runs used the same setup (tag `method-b-part2-v1`): `shop_orders`, one repeat, up
to 2 rounds, and 14 labelled smells in the starting code. **These results are preliminary.**

| | `llm_only` | `all_candidates` | `slm` |
|---|---|---|---|
| Findings in each round | 0 | 35, 20 | 15, 9 |
| Original smells fixed / partly fixed / still there | 0 / 0 / 14 | 7 / 2 / 5 | 8 / 0 / 6 |
| New smells | 0 | 1 | 4 |
| Net fixes (fixed minus new) | 0 | 6 | 4 |
| Fixed: existing or from features (of 6) / added (of 6) / unclear (of 2) | 0 / 0 / 0 | 3 / 3 / 1 | 3 / 4 / 1 |
| Tests passing after each round (of 42) | 42 | 42, 12 | 19, 19 |
| Gemini calls | 7 | 13 | 8 |
| Gemini tokens (input / output) | 68,155 / 70 | 21,154 / 15,582 | 13,733 / 11,062 |
| SLM calls / time | – | – | 51 / 1,663 s |
| Repair time | 22 s | 98 s | 1,693 s |
| Gemini tokens per net fix | no net improvement | 6,123 | 6,199 |
| Repair time per net fix | no net improvement | 16 s | 423 s |

- **Neither edited version is usable.** In `slm`, `checkout.py` calls `Order.get_skus()`. In
  `all_candidates`, `pricing.py` calls `OrderLine.matches_category()`. Neither method exists.
  Most repairs edit one file at a time, and the import check can't find missing methods.
  `slm`'s `_item_rows` fix also uses attributes that don't exist. We found no test-runner
  error, so these count as model failures. Nothing was changed or rerun, and the costs per
  net fix aren't for working repairs.
- **`llm_only` found nothing**, so it made no edits. Its passing tests don't show that its
  repairs are safe. All 7 reviews were valid, and no findings were dropped.
- **Round-1 findings against the starting labels:** rules and gates gave 35 findings and
  7 clear matches (precision 20%). `slm` had 15 findings and the same 7 matches (47%). Of
  its 11 SLM-confirmed findings, 3 were smells, 2 were borderline and 6 were false alarms.
  They found 3 of the 10 smells of the six judged types, and none of the 3 duplicated-logic
  smells. All 4 rule findings were correct. Some unfiltered findings may also match the
  quantity smell, but they don't name the concept. If they do, filtering removed one real smell.
- **One false alarm may have led to new smells:** it said `Inventory._move` formats SKUs. The
  final version has new SKU-formatting code, which is part of 3 of `slm`'s 4 new smells. We
  haven't shown that the false alarm caused them.
- **Labels:** the two blind sets agree on 87% of smells (25 and 21, 20 in both). After
  settling, there are 27 smells and 7 borderline cases. Fixed, partly fixed and still-there
  results come from comparing the code and labels once, without hiding the method names.
- **Label changes:** identical code (`llm_only`) had 13 smells this time and 14 before, with
  11 in both. A rule saved before labelling counts it as 0 fixed and 0 new. A difference of
  1-2 smells between methods isn't meaningful. Two of `slm`'s new smells overlap and were
  decided in settling. Without them, it has 2 new smells and 6 net fixes.
- **Settling check:** that session read part of one copy of the design and skipped another.
  All three items have the same design.

### Exploratory `in_loop` runs (after Part 1a)

One run per project, started after the Part 2 repairs. A script added the prompt cut-off
check without changing the frozen code. No judge prompts were cut off. Rewrites that break
the code aren't undone. These runs show that the process works, whether the code works and
what it costs. **One run per project can't show whether feedback prevents smells.** Core code changed after Part 1a (Gemini thought signatures only), and the Part 1a
runs were at a different time, so this is only a rough cost comparison.

| Project | Tests passed | Files rewritten / given feedback | Gemini calls | Gemini tokens | SLM calls / time | Generation time | Part 1a mean: tokens / time |
|---|---|---|---|---|---|---|---|
| `library_system` (pilot) | 21 of 21 | 0 / 2 | 8 | 34,085 | 24 / 853 s | 882 s | – |
| `shop_orders` | 20 of 20 | 5 / 5 | 14 | 68,285 | 49 / 1,163 s | 1,196 s | 30,625 / 20 s |
| `event_scheduler` | 22 of 22 | 2 / 3 | 9 | 34,134 | 12 / 290 s | 309 s | 20,522 / 23 s |

- **Remaining findings:** 5 of the 10 files given feedback still had findings when they were
  accepted. In 3 of them, Gemini didn't send a rewrite. "No findings" doesn't mean there
  are no smells.
- **Labels:** the 2 main `in_loop` versions and all 6 Part 1a versions were labelled
  together, shuffled and with the mode hidden, using rules saved beforehand. Agreement was
  88% (17 smells in each set, 15 in both). After settling, there are 18 smells and 10
  borderline cases. `library_system` was the pilot, so it wasn't included.

  | Project | Part 1a repeats 1 / 2 / 3 (new labels) | Mean | `in_loop` |
  |---|---|---|---|
  | `shop_orders` | 2 / 1 / 3 | 2.0 | 1 |
  | `event_scheduler` | 3 / 3 / 3 | 3.0 | 2 |

- **No clear effect:** each `in_loop` version has one smell fewer than its Part 1a mean. Labels
  on identical code vary this much, and `shop_orders` repeat 2 also has only 1 smell.
- **Part 1a doesn't change:** its original 12 smells, mean of 4.0 and decision are the same.
  The new labels are only for this comparison. They include the same 12 smells plus one more
  in each `event_scheduler` version (`Calendar.add` / `add_recurring` duplication).
- **Depends on a few labels:** the check called that duplication borderline in all 4
  `event_scheduler` versions. Both sets called it a smell, so it stays. Without it, the
  counts are 2 / 2 / 2 and 1. Settling decided 2 Part 1a magic-number labels in
  `shop_orders`. Without them, the counts are 1 / 1 / 2 and 1. The other 5 flagged labels
  stay *not a smell*; the check called them borderline, so they don't affect the counts.
- **Source of feedback:** all 3 findings sent for `event_scheduler` were long methods found
  by rules. None came from its 12 SLM calls (290 s). All the `shop_orders` findings sent
  came from SLM judges.
- **Label notes:** 3 rows in the first set listed the same name twice. The repeat was removed
  without changing any labels, before the key was opened. The settling session read part of
  2 design copies and skipped 3, but read at least one full copy for each project.
- **Scoring fix:** Pylint first failed because the script used a relative path. The saved
  code was scored again with a full path. The code and test results didn't change. Part 1a
  used full paths.

### Part 2: starting sets (if chosen)

| Starting set | Source run | Added smells | Existing smells | Clean lookalikes | Tests passing |
|---|---|---|---|---|---|
| `shop_orders_v1` | | | | | |
| `shop_orders_v2` | | | | | |
| `event_scheduler_v1` | | | | | |
| `event_scheduler_v2` | | | | | |

### Part 2: repair results (if chosen)
Use mean (range) across repeats. For smell counts, use labelled repeats only and state how
many were labelled. Record costs per net smell fixed separately, using the method in Phase 7.

| Starting set | Method | Smells fixed / total | New smells | Original tests still passing | Gemini tokens | SLM time (s) | Total repair time (s) |
|---|---|---|---|---|---|---|---|
| `shop_orders_v1` | `all_candidates` | | | | | | |
| `shop_orders_v1` | `slm` | | | | | | |
| `shop_orders_v1` | `llm_only` | | | | | | |
| `shop_orders_v2` | `all_candidates` | | | | | | |
| `shop_orders_v2` | `slm` | | | | | | |
| `shop_orders_v2` | `llm_only` | | | | | | |
| `event_scheduler_v1` | `all_candidates` | | | | | | |
| `event_scheduler_v1` | `slm` | | | | | | |
| `event_scheduler_v1` | `llm_only` | | | | | | |
| `event_scheduler_v2` | `all_candidates` | | | | | | |
| `event_scheduler_v2` | `slm` | | | | | | |
| `event_scheduler_v2` | `llm_only` | | | | | | |

### Part 2: cost per net smell fixed (if chosen)
Use labelled runs only. Enter "no net improvement" when the net number is zero or negative.

| Starting set | Method | Labelled runs | Net smells fixed | Gemini tokens per net fix | SLM time per net fix (s) | Total repair time per net fix (s) |
|---|---|---|---|---|---|---|
| `shop_orders_v1` | `all_candidates` | | | | | |
| `shop_orders_v1` | `slm` | | | | | |
| `shop_orders_v1` | `llm_only` | | | | | |
| `shop_orders_v2` | `all_candidates` | | | | | |
| `shop_orders_v2` | `slm` | | | | | |
| `shop_orders_v2` | `llm_only` | | | | | |
| `event_scheduler_v1` | `all_candidates` | | | | | |
| `event_scheduler_v1` | `slm` | | | | | |
| `event_scheduler_v1` | `llm_only` | | | | | |
| `event_scheduler_v2` | `all_candidates` | | | | | |
| `event_scheduler_v2` | `slm` | | | | | |
| `event_scheduler_v2` | `llm_only` | | | | | |

### Detector results
Use the labelled Part 1a code for Part 1b, or the round-0 starting sets for Part 2. Measure
gate recall against all labelled smells of the six judged types. Measure judge precision
and recall among gate candidates. Report any `llm_only` detector results in a separate
table with the same labels. Group primitive obsession findings by concept first.

| Smell | Labelled smells | Gate recall | Judge precision | Judge recall | Combined precision | Combined recall |
|---|---|---|---|---|---|---|
| Duplicated logic | | | | | | |
| Magic numbers | | | | | | |
| Primitive obsession | | | | | | |
| Data clumps | | | | | | |
| Message chains | | | | | | |
| Flag argument | | | | | | |
