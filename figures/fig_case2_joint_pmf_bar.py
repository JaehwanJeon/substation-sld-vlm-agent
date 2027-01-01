"""Case 2: conditional joint pmf P_FS(f | im) of the terminal-pair connectivity state at two intensities.

(a) 136.55 km/h (84.85 mph) and (b) 145.33 km/h (90.30 mph): the grid points of Figure 15 (a), (b)
(137 and 145 km/h there); the pair marginals of these counts equal Figure 15's values to six decimals.
Input: joint_case2_s4_p100.json (counts of the eight states, 10^6 samples per point, seed 0).
f = (C_L1R1, C_L1R2, C_R1R2), C = 1 connected; the three states with exactly one disconnected pair
violate transitivity and have zero probability.
"""
import json, sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

IN = Path(sys.argv[1]); OUT = Path(sys.argv[2])
MM = 1 / 25.4
BODY, TICK, SMALL, LETTER = 8.5, 7.5, 7, 10
plt.rcParams.update({'font.family': 'serif', 'font.serif': ['DejaVu Serif'], 'font.size': BODY,
                     'mathtext.fontset': 'cm', 'pdf.fonttype': 42, 'svg.fonttype': 'none',
                     'axes.linewidth': .6, 'xtick.labelsize': TICK, 'ytick.labelsize': TICK,
                     'xtick.major.width': .6, 'ytick.major.width': .6, 'svg.hashsalt': 'case2-joint-bar'})
BAR = '#d9832f'          # Case 2 orange, as in Figures 15 and 17
INK, GREY = '#1f1f1e', '#8a8a85'

d = json.load(open(IN)); n = d['n_mc']
PTS = [41, 50]
assert [round(d['grid'][i], 3) for i in PTS] == [84.848, 90.303]
P = {i: np.array(d['counts'][i], float) / n for i in PTS}

ORDER = [7, 4, 2, 1, 0, 6, 5, 3]          # feasible states first (all connected -> all separated), then the intransitive ones
bits = lambda f: ((f >> 2) & 1, (f >> 1) & 1, f & 1)
POS = {'L1': (-0.22, 0.0), 'R1': (0.22, 0.13), 'R2': (0.22, -0.13)}
PAIR = [('L1', 'R1'), ('L1', 'R2'), ('R1', 'R2')]
FEAS = {7, 4, 2, 1, 0}

fig, axes = plt.subplots(1, 2, figsize=(140 * MM, 58 * MM), sharey=True)
fig.subplots_adjust(left=0.085, right=0.99, top=0.86, bottom=0.33, wspace=0.08)
for k, (ax, i) in enumerate(zip(axes, PTS)):
    p = P[i]; xs = np.arange(8)
    ax.bar(xs, [p[f] for f in ORDER], width=0.62, color=BAR, lw=0)
    for x, f in zip(xs, ORDER):
        v = p[f]
        if f not in FEAS: lab = '0'
        elif v >= 0.01: lab = f'{v:.3f}'
        else:
            m, e = f'{v:.1e}'.split('e'); lab = f'{m}e{int(e)}'
        ax.text(x, v + 0.015, lab, ha='center', va='bottom', fontsize=SMALL, color=INK,
                rotation=90 if f in FEAS and v < 0.9 else 0)
    ax.set_ylim(0, 1.05); ax.set_xlim(-0.6, 7.6)
    ax.set_yticks(np.linspace(0, 1, 6))
    ax.set_xticks([])
    for s in ('top', 'right'): ax.spines[s].set_visible(False)
    ax.text(-0.02, 1.08, f'({"ab"[k]})', transform=ax.transAxes, fontsize=LETTER, fontweight='bold', ha='left', va='bottom')
    # state vectors under each bar
    for x, f in zip(xs, ORDER):
        b = bits(f)
        ax.text(x, -0.03, f'({b[0]}, {b[1]}, {b[2]})', transform=ax.get_xaxis_transform(), ha='center', va='top',
                fontsize=SMALL, color=INK, rotation=90)
axes[0].set_ylabel(r'$P_{\mathbf{F}_S}(\mathbf{f} \mid im)$')
fig.text(0.5, 0.035, r'Terminal connectivity state $\mathbf{f} = (C_{L1R1},\, C_{L1R2},\, C_{R1R2})$', ha='center', fontsize=BODY)
for ext in ('pdf', 'svg', 'png'):
    fig.savefig(OUT.with_suffix('.' + ext), dpi=600 if ext == 'png' else None,
                metadata={'pdf': {'CreationDate': None}, 'svg': {'Date': None}, 'png': None}[ext])
print('saved', OUT)
