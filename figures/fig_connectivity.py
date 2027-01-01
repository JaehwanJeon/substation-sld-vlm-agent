"""Line-terminal connectivity heatmaps for Case 1 and Case 2 (Section 4), in km/h.

Re-renders the approved figures (Case 1: scratch render_s3_preview_v5.py, Benchmark 1, s3 wind only,
dead-end structures excluded; Case 2: scratch render_case2_s4.py, Combined I, dead-end structures
included) with the same 2x2 layout, colour ramps and fonts. Inputs are the saved per-cell values
written by those renders (data/*_values.csv): the Monte Carlo loss probabilities at the stored grid
points and the saved pairwise lognormal fits. No simulation, interpolation or refitting.

Changes from the approved renders: the median theta is converted from mph to km/h
(1 mph = 1.609344 km/h) on the colourbar, and the colourbar symbol P_loss is written with the
pair state of Section 2.3, P(C_ij = 0). The plotted probabilities and beta are unchanged.

Run: MPLCONFIGDIR=<scratch dir> <python with matplotlib> -I figures/src/fig_connectivity.py
"""
from pathlib import Path
import csv

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize, LinearSegmentedColormap
from matplotlib.cm import ScalarMappable
from matplotlib.patches import Rectangle

SRC = Path(__file__).resolve().parent
OUT = SRC / 'output'
KMH_PER_MPH = 1.609344
# stem, values file, probability columns of (a) and (b), theta ticks in km/h, beta ticks, outputs
# (Case 1 keeps its PNG, which the manuscript included before the PDF)
CASES = [
    ('fig_case1_connectivity', 'fig_case1_connectivity_values.csv',
     ('p_loss_panel_a_150mph', 'p_loss_panel_b_160mph'), [244, 248, 252, 256], [.025, .027, .029, .031],
     ('pdf', 'png')),
    ('fig_case2_connectivity', 'fig_case2_connectivity_values.csv',
     ('p_loss_panel_a_85mph', 'p_loss_panel_b_90mph'), [143, 144, 145], [.027, .029, .031], ('pdf',)),
]
METADATA = {'pdf': {'CreationDate': None}, 'svg': {'Date': None}, 'png': None}
TEXT_WIDTH_PT = 468.0  # main.log: \textwidth=468.0pt (elsarticle 3p)
BODY, TICK, LETTER = 8.5, 7.5, 10
RC = {'text.usetex': False, 'font.family': 'serif', 'font.serif': ['DejaVu Serif'],
      'font.size': BODY, 'mathtext.fontset': 'dejavuserif', 'svg.fonttype': 'none',
      'pdf.fonttype': 42, 'axes.linewidth': .8, 'hatch.linewidth': .5, 'hatch.color': '#737373',
      'svg.hashsalt': 'connectivity'}
DIAG = '#d9d9d9'   # diagonal, not applicable
NF_FACE = '#ffffff'  # not fitted: white, hatched
BLUE = LinearSegmentedColormap.from_list('dark_to_light_blue', ['#0f4170', '#1f77b4', '#8fbde0', '#cfe3f4'])
ORANGE = LinearSegmentedColormap.from_list('dark_to_light_orange', ['#8a4a17', '#d9832f', '#f0b77e', '#fbdcb9'])


def load(name, cols):
    """Matrices in display order (rows of the values file are already L..., R...)."""
    with open(SRC / 'data' / name, newline='') as fh:
        rows = list(csv.DictReader(fh))
    labels = list(dict.fromkeys(r['row_display'] for r in rows))
    n = len(labels)
    assert len(rows) == n * n
    num = lambda v: np.nan if v == '' else float(v)
    grid = lambda key: np.array([[num(rows[i * n + j][key]) for j in range(n)] for i in range(n)])
    for i in range(n):
        for j in range(n):
            r = rows[i * n + j]
            assert (r['row_display'], r['column_display']) == (labels[i], labels[j])
    P = [grid(c) for c in cols]
    theta, beta = grid('theta_mph') * KMH_PER_MPH, grid('beta')
    eye = np.eye(n, dtype=bool)
    for a in P + [theta, beta]:
        assert np.array_equal(a, a.T, equal_nan=True)
    for p in P:
        assert np.isnan(p[eye]).all() and (p[~eye] >= 0).all() and (p[~eye] <= 1).all()
    nf = np.isnan(theta) & ~eye  # pairs whose loss probability was not fitted
    return labels, P, theta, beta, nf


def panel(fig, x, y, s, W, H, vals, cmap, norm, nf, labels, split):
    n = len(labels)
    ax = fig.add_axes([x / W, y / H, s / W, s / H])
    rgba = cmap(norm(np.nan_to_num(vals)))
    rgba[np.eye(n, dtype=bool)] = matplotlib.colors.to_rgba(DIAG)
    rgba[nf] = matplotlib.colors.to_rgba(NF_FACE)
    ax.imshow(rgba, origin='upper', extent=(-.5, n - .5, n - .5, -.5), interpolation='nearest')
    for i, j in zip(*np.nonzero(nf)):
        ax.add_patch(Rectangle((j - .5, i - .5), 1, 1, fill=False, hatch='//////', lw=0))
    ax.axhline(split - .5, color='#404040', lw=.6); ax.axvline(split - .5, color='#404040', lw=.6)
    ax.set_xlim(-.5, n - .5); ax.set_ylim(n - .5, -.5); ax.set_aspect('equal')
    ax.set_xticks(range(n), labels, rotation=90); ax.set_yticks(range(n), labels)
    ax.tick_params(length=0, pad=2, labelsize=TICK)
    return ax


def render(stem, values, cols, theta_ticks, beta_ticks, outputs):
    labels, P, theta, beta, nf = load(values, cols)
    n = len(labels)
    split = sum(l.startswith('L') for l in labels)
    assert min(theta_ticks) >= np.nanmin(theta) and max(theta_ticks) <= np.nanmax(theta)
    pnorm = Normalize(0.0, 1.0)  # identical in (a) and (b)
    tnorm = Normalize(np.nanmin(theta), np.nanmax(theta))
    bnorm = Normalize(np.nanmin(beta), np.nanmax(beta))
    none = np.zeros((n, n), bool)
    pair = r'$P(C_{ij}=0)$'
    specs = [  # letter, values, cmap, norm, nf, ticks, tick format, symbol above the colorbar
        ('a', P[0], BLUE, pnorm, none, [0, .25, .5, .75, 1], '{:.2f}', pair),
        ('b', P[1], BLUE, pnorm, none, [0, .25, .5, .75, 1], '{:.2f}', pair),
        ('c', theta, BLUE, tnorm, nf, theta_ticks, '{:.0f}', r'$\theta$ (km/h)'),
        ('d', beta, ORANGE, bnorm, nf, beta_ticks, '{:.3f}', r'$\beta$')]
    W, H, s = TEXT_WIDTH_PT, 404.0, 164.0
    cols_x, rows_y = (22.0, 252.0), (224.0, 22.0)
    with plt.rc_context(RC):
        fig = plt.figure(figsize=(W / 72, H / 72))
        for k, (letter, vals, cmap, norm, nfm, ticks, fmt, clabel) in enumerate(specs):
            x, y = cols_x[k % 2], rows_y[k // 2]
            panel(fig, x, y, s, W, H, vals, cmap, norm, nfm, labels, split)
            fig.text((x - 22) / W, (y + s + 6) / H, f'({letter})', ha='left', va='baseline',
                     fontsize=LETTER, fontweight='bold', family='DejaVu Serif')
            cax = fig.add_axes([(x + s + 6) / W, y / H, 6 / W, s / H])
            cb = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=cax)
            cb.set_ticks(ticks); cb.set_ticklabels([fmt.format(t) for t in ticks])
            cb.ax.tick_params(labelsize=TICK, length=2.5, width=.6, pad=2); cb.outline.set_linewidth(.6)
            fig.text((x + s + 9) / W, (y + s + 6) / H, clabel, ha='center', va='baseline', fontsize=BODY)
        fig.canvas.draw(); r = fig.canvas.get_renderer()
        boxes = []
        for t in fig.findobj(matplotlib.text.Text):
            if t.get_visible() and t.get_text():
                bb = t.get_window_extent(r)
                assert bb.x0 >= -.1 and bb.y0 >= -.1 and bb.x1 <= fig.bbox.width + .1 and bb.y1 <= fig.bbox.height + .1, t.get_text()
                boxes.append((t.get_text(), bb))
        overlaps = [(a, b) for k, (a, ba) in enumerate(boxes) for b, bb in boxes[k + 1:] if ba.overlaps(bb)]
        assert not overlaps, overlaps
        for ext in outputs:
            fig.savefig(OUT / f'{stem}.{ext}', dpi=300, metadata=METADATA[ext])
        plt.close(fig)
    rng = lambda a: (round(float(np.nanmin(a)), 2), round(float(np.nanmax(a)), 2))
    print(stem, 'theta km/h', rng(theta), 'beta', rng(beta), 'not fitted', int(nf.sum()) // 2)


if __name__ == '__main__':
    for case in CASES:
        render(*case)
