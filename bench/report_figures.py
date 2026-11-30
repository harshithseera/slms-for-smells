"""Pareto figure for report/main.tex: hidden-test pass rate vs smell reduction, one point per condition.
Run from bench/:  python report_figures.py   ->  ../report/fig_pareto.pdf

x = smells per KLOC removed relative to baseline (mean over 20 writer-project pairs, repeats averaged; positive =
fewer smells). y = mean hidden-test pass rate. Both are higher-is-better, so the Pareto front (conditions no other
condition beats on both) sits at the top right. Means only: the paired CIs are in Table 4 and overlap widely.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

d = pd.read_csv("results/scores.csv")
d["pyx_kloc"] = d.pyx_total / d["loc"] * 1000
d["rules_kloc"] = (d.a_ast_smells_total + d[[c for c in d if c.startswith("b_")]].sum(axis=1)) / d["loc"] * 1000
cell = d.groupby(["writer", "project", "condition"])[["test_pass_rate", "pyx_kloc", "rules_kloc"]].mean()
CONDS = ["baseline", "nudge", "A", "llm_dad", "rules_dad", "B", "llm_review", "rules_repair", "AB", "ABi"]
BLUE, GREY, INK, INK2 = "#257de0", "#b4b4b4", "#222222", "#6b6b6b"


def point(metric, cond):
    base = cell.xs("baseline", level="condition")
    c = cell.xs(cond, level="condition")
    return (base[metric] - c[metric]).dropna().mean(), c["test_pass_rate"].mean()


def front(pts):  # maximise both
    return sorted((k for k, p in pts.items()
                   if not any(q[0] >= p[0] and q[1] >= p[1] and q != p for q in pts.values())), key=lambda k: pts[k][0])


# label offsets in points; default (4, 4), tuned after rendering to avoid collisions
OFF = {"pyx_kloc": {"baseline": (-4, -10), "A": (-6, -10), "llm_dad": (-6, -10), "rules_dad": (-30, 4),
                    "B": (4, -9), "llm_review": (-22, 5), "AB": (-14, -10), "ABi": (4, 3), "nudge": (-28, 3),
                    "rules_repair": (-56, -3)},
       "rules_kloc": {"baseline": (4, -2), "A": (-9, -3), "llm_dad": (3, -9), "rules_dad": (-30, 3),
                      "nudge": (-10, 6), "AB": (-16, -10), "B": (4, -9), "ABi": (3, 5), "llm_review": (4, 3),
                      "rules_repair": (-56, -3)}}
TITLE = {"pyx_kloc": "(a) PyExamine smells (independent detector)",
         "rules_kloc": "(b) Rule-based smells (Method A + B rules)"}

plt.rcParams.update({"font.size": 7.5, "font.family": "serif", "axes.edgecolor": "#9c9c9c",
                     "axes.linewidth": 0.6, "xtick.color": "#555", "ytick.color": "#555"})
fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.3), sharey=True)
for ax, metric in zip(axes, ("pyx_kloc", "rules_kloc")):
    pts = {c: point(metric, c) for c in CONDS}
    fr = front(pts)
    fx, fy = [pts[k][0] for k in fr], [pts[k][1] for k in fr]
    ax.plot(fx, fy, color=BLUE, lw=9, alpha=0.15, solid_capstyle="round", zorder=1)
    ax.plot(fx, fy, color=BLUE, lw=1.4, zorder=2)
    for c, (x, y) in pts.items():
        on = c in fr
        ax.scatter(x, y, s=36 if on else 26, color=BLUE if on else GREY, edgecolor="white", linewidth=1.0, zorder=3)
        ax.annotate(c, (x, y), xytext=OFF[metric].get(c, (4, 4)), textcoords="offset points", fontsize=7,
                    color=INK if on else INK2, fontweight="bold" if c in ("A", "B") else "normal")
    ax.annotate("Pareto front (non-dominated)", (fx[0], fy[0]), xytext=(25, 13), textcoords="offset points", ha="right",
                fontsize=7.5, color=BLUE, fontweight="bold")
    ax.text(0.06, 0.10, "dominated", transform=ax.transAxes, fontsize=7.5, color=INK2, style="italic")
    lo, hi = min(p[0] for p in pts.values()), max(p[0] for p in pts.values())
    ax.set_xlim(lo - 0.12 * (hi - lo), hi + 0.12 * (hi - lo))
    ax.set_title(TITLE[metric], fontsize=7.5, loc="left")
    ax.set_xlabel("smells/KLOC removed vs baseline  (→ fewer)")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    print(metric, "front:", fr)
axes[0].set_ylabel("hidden-test pass rate  (↑ better)")
axes[0].set_ylim(0.37, 0.505)
fig.tight_layout()
fig.savefig("../report/fig_pareto.pdf", bbox_inches="tight")
fig.savefig("/tmp/claude-0/-root-slms-for-smells/c9898f07-2fb2-47ee-aece-45ecb5521832/scratchpad/fig_pareto.png", dpi=200, bbox_inches="tight")
