"""Claude Opus 5 Case 2 initial models without and with tools: Imperial Valley line and 230 kV
autotransformer leads (Figure, Section 4.2).

Re-renders the approved draft (cases/centraleast/figures/opus5_lead_comparison_20261108/
draw_opus5_lead_comparison.py) with three changes: the columns follow the order of the text, without
tools left (a, c) and with tools right (b, d); the nodes use the Table 1 symbols (model_glyphs.py);
and the figure is drawn at the 468 pt text width, so it is included unscaled with 10 pt panel letters.
Crops, saved graphs and the highlighted edges are unchanged.

Run: MPLCONFIGDIR=<scratch dir> <python with matplotlib> -I figures/src/fig_case2_opus5_lead_comparison.py
"""
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_glyphs import RUNS, glyph, load_run, sha

OUT = Path(__file__).resolve().parent / 'output' / 'fig_case2_opus5_lead_comparison.pdf'
NONE, TOOLS = 'factorial_case2_opus5_notools_nogrid_20261107', 'factorial_case2_opus5_tools_grid_20261107'
NETWORK_SHA = {TOOLS: '8afdf69d1dac0f0ce7f7fd3d018d4ca5f57145ce6a8e0529bd4777d7a5a1fe9e',
               NONE: '1ef7f98f9a9f1457b952b9d8b522cdcbf573a09fea65f6730a5d7d6e31d8706a'}
RENDER_SHA = 'cffc21eb11f16b70b6440b4c71c784f755a57f0eddb60937fbfd38e7f0b6ede1'
# one common drawing crop (x0, y0, x1, y1) per row; left panel without tools, right panel with tools
ROWS = [('imperial_valley_line', (150, 790, 925, 1480)), ('autotransformer_230kv_leads', (1540, 600, 2610, 1530))]
COLUMNS = (NONE, TOOLS)
# saved edges of the three connections under discussion, drawn above the equipment glyphs
FOCUS = {TOOLS: [('jR', 'jIVtap'), ('T1', 'jT1x'), ('T2', 'jT2x')],
         NONE: [('j_iv_right', 'bus_500n'), ('xf1', 'bus_230n'), ('xf2', 'bus_230n')]}
FOCUS_COLOUR = '#7b3fa0'
WIDTH_PT, GAP_PT, LETTER_PT = 468.0, 10.0, 15.0
GLYPH_R, GLYPH_LW = 2.0, .6  # pt
RC = {'svg.fonttype': 'none', 'font.family': 'DejaVu Serif', 'pdf.fonttype': 42}


def main():
    image = RUNS / 'cpuc_sunrise_centraleast_500-230kV_figB-31/render/full-1.png'  # same drawing render for all Case 2 runs
    assert sha(image) == RENDER_SHA
    img = Image.open(image).convert('RGB')
    metas, graphs = {}, {}
    for run, tools in ((TOOLS, True), (NONE, False)):
        metas[run], graphs[run] = load_run(run, NETWORK_SHA[run])
        m = metas[run]
        assert m['model'] == 'claude-opus-5' and m['factorial']['tools'] == tools == m['factorial']['grid']
        assert m['drawing_px'] == list(img.size)
        saved = {frozenset((e['a'], e['b'])) for e in graphs[run]['edges']}
        assert all(frozenset(e) in saved for e in FOCUS[run])
    assert metas[TOOLS]['scope'] == metas[NONE]['scope']
    w = (WIDTH_PT - GAP_PT) / 2
    heights = [w * (v[3] - v[1]) / (v[2] - v[0]) for _, v in ROWS]
    H = sum(h + LETTER_PT for h in heights)
    with plt.rc_context(RC):
        fig = plt.figure(figsize=(WIDTH_PT / 72, H / 72))
        top = H
        for i, ((_, view), h) in enumerate(zip(ROWS, heights)):
            x0, y0, x1, y1 = view
            px_pt = (x1 - x0) / w
            r = GLYPH_R * px_pt
            bottom = top - LETTER_PT - h
            for j, run in enumerate(COLUMNS):
                left = j * (w + GAP_PT)
                ax = fig.add_axes([left / WIDTH_PT, bottom / H, w / WIDTH_PT, h / H])
                ax.set_xlim(x0, x1); ax.set_ylim(y1, y0); ax.set_aspect('equal'); ax.axis('off')
                fig.text(left / WIDTH_PT, (bottom + h + 3) / H, f'({"abcd"[2 * i + j]})', fontfamily='DejaVu Serif',
                         fontweight='bold', fontsize=10, ha='left', va='baseline')
                ax.imshow(img.crop(view), extent=(x0, x1, y1, y0), alpha=.45, interpolation='lanczos', zorder=0)
                g = graphs[run]
                pos = {n['id']: (n['x'], n['y']) for n in g['nodes']}
                focus = {frozenset(e) for e in FOCUS[run]}
                for e in g['edges']:
                    (xa, ya), (xb, yb) = pos[e['a']], pos[e['b']]
                    hot = frozenset((e['a'], e['b'])) in focus
                    ax.plot([xa, xb], [ya, yb], color=FOCUS_COLOUR if hot else '#555555', lw=1.3 if hot else .65,
                            zorder=4.5 if hot else 2, solid_capstyle='round')
                for n in g['nodes']:
                    if x0 - 3 * r <= n['x'] <= x1 + 3 * r and y0 - 3 * r <= n['y'] <= y1 + 3 * r:
                        glyph(ax, n, r, GLYPH_LW)
            top = bottom
        fig.savefig(OUT, dpi=300, facecolor='white', metadata={'CreationDate': None})
        plt.close(fig)
    print(OUT.name, f'{WIDTH_PT:.0f} x {H:.1f} pt; columns: without tools (a, c), with tools (b, d)')


if __name__ == '__main__':
    main()
