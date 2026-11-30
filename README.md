# slms-for-smells

**Design-Time and Post-Generation Code Smell Mitigation with Small Language Models**

Harshith Seera, Shruthi Bathini, Harshit Lalwani

Can small local language models (SLMs) keep code smells out of code that a large LLM writes,
and which point of intervention works best? We built one method for each intervention point and
compared them on a shared benchmark.

| folder | what it is | when the SLM intervenes |
|---|---|---|
| [`method_a/`](method_a/) | **Design-time advisory (DAD)**: a fine-tuned 1.5B SLM checks the UML class diagram and writes a Design Advisory Document that the code-generating LLM receives | before code is written |
| [`method_b/`](method_b/) | **Gate, judge and repair**: static rules nominate candidate smells, a 7B SLM judges each one, and the LLM repairs the confirmed findings | after code is written |
| [`bench/`](bench/) | **Shared benchmark**: both methods, their ablations and combinations on 10 projects × 2 writers × 3 repeats (600 runs) | both |
| [`report/`](report/) | **Final report** (ACM format, 8 pages): [`report/main.pdf`](report/main.pdf) | |

## Final report

[`report/main.pdf`](report/main.pdf), built from [`report/main.tex`](report/main.tex):

```bash
cd report && pdflatex main && bibtex main && pdflatex main && pdflatex main
```

The benchmark results in the report were produced with the code at tag
[`bench-600-frozen`](https://github.com/harshithseera/slms-for-smells/tree/bench-600-frozen) (Method A at `d6360cd`, Method B at `aaf0281`).

## Quick start: run the benchmark pipeline without models

Python 3.11+ with `pyyaml`, `radon`, `pandas`, `matplotlib` and `pytest` installed. Fake models
replace the LLM writers and the SLMs, so this needs no API keys or GPU and finishes in seconds:

```bash
cd bench
python run.py dad --fake --runs-dir runs_demo                # Method A's detection on every diagram
python run.py run --pilot --fake --runs-dir runs_demo        # all 10 conditions on the pilot project
```

Each condition writes `runs_demo/<writer>/<project>/r<k>/<condition>/{code/, run.json}`.

## Reproducing the report's numbers

From the committed per-run results ([`bench/results/scores.csv`](bench/results/scores.csv), 600 rows):

```bash
cd bench
python report_tables.py      # Table 4: change from baseline with paired bootstrap CIs
python report_figures.py     # Figure 4: Pareto front (writes ../report/fig_pareto.pdf)
```

`bench/mechanism.py` (Table 6) also needs the raw runs under `bench/runs/`, which are not
committed (78 MB).

## Running the full benchmark

This needs the two writers' API keys in `bench/keys.env` (see
[`bench/keys.env.example`](bench/keys.env.example)) and a GPU for the SLMs. We ran it on a SLURM
cluster with [`bench/jobs/ada_bench.sh`](bench/jobs/ada_bench.sh).

```bash
cd bench
python run.py dad                   # Method A's fine-tuned detectors on every class diagram (GPU)
python run.py run                   # 600 runs; resumable, rerun to continue after a failure
python score.py --runs-dir runs     # hidden tests, PyExamine, rule counts, LLM judge -> runs/scores.csv
```

See [`bench/README.md`](bench/README.md) for the design of the benchmark. Each method's own setup,
tests and standalone experiments are described in [`method_a/README.md`](method_a/README.md) and
[`method_b/README.md`](method_b/README.md).

## Tests

```bash
cd method_b && pytest        # Method B unit tests (fake models, no API calls)
```
