"""Table 4 of report/main.tex: change from baseline per condition, paired bootstrap 95% CI over
writer-project pairs (* = CI excludes 0). Run from bench/:  python report_tables.py

results/scores.csv is runs/scores.csv plus hyd_total / hyd_medium_high (gemini-4-hydrogen judge).
Its judge_* columns are the older Claude/MiniMax judge (411 of 600 runs)."""
import pandas as pd, numpy as np
d = pd.read_csv('results/scores.csv')
d['b_total'] = d[[c for c in d if c.startswith('b_')]].sum(axis=1)
d['ra_kloc'] = d.a_ast_smells_total/d.loc_*1000 if 'loc_' in d else d.a_ast_smells_total/d['loc']*1000
d['rb_kloc'] = d.b_total/d['loc']*1000
d['pyx_kloc'] = d.pyx_total/d['loc']*1000
d['tok'] = d.llm_tokens_in.fillna(0)+d.llm_tokens_out.fillna(0)
C = ['baseline','nudge','A','llm_dad','rules_dad','B','llm_review','rules_repair','AB','ABi']
M = ['test_pass_rate','loc','a_ast_smells_total','ra_kloc','a_too_many_args','a_long_methods','a_god_classes','a_classes_in_cycles','a_magic_numbers',
     'b_total','rb_kloc','b_duplicated_logic','b_magic_numbers','b_primitive_obsession','b_data_clumps','b_message_chains','b_flag_argument','b_long_method','b_long_parameter_list',
     'pyx_total','pyx_kloc','pyx_Code','pyx_Structural','pyx_Architectural','a_radon_cc_avg','a_radon_cc_max','a_radon_mi','a_diagram_class_coverage','a_diagram_method_coverage','a_diagram_rel_coverage','llm_seconds','tok']
cell = d.groupby(['writer','project','condition'])[M].mean()
rng = np.random.default_rng(0)
out = {}
for m in M:
    base = cell.xs('baseline', level='condition')[m]
    row = {'baseline': f'{base.mean():.3g}'}
    for c in C[1:]:
        x = (cell.xs(c, level='condition')[m] - base).dropna().values
        bs = np.array([rng.choice(x, len(x)).mean() for _ in range(4000)])
        lo, hi = np.percentile(bs, [2.5, 97.5])
        row[c] = f'{x.mean():+.3g}' + ('*' if lo > 0 or hi < 0 else '')
    out[m] = row
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 20)
print(pd.DataFrame(out).T[C])
