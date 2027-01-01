"""Case 2 initial models of the three VLMs with tools, on one common drawing extent (Figure, Section 4.2).

Re-renders the approved draft (scratch case2-three-models/draw_three_models.py) with the Table 1 node
symbols (model_glyphs.py) and at its printed size, so that the panel letters are 10 pt on the page
like those of the other figures. Include without scaling. Graphs and coordinates are read as saved.

Run: MPLCONFIGDIR=<scratch dir> <python with matplotlib> -I figures/src/fig_case2_three_models.py
"""
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_glyphs import RUNS, glyph, load_run, sha

OUT = Path(__file__).resolve().parent / 'output' / 'fig_case2_three_models.pdf'
CROP = (150, 331, 3160, 1900)  # common drawing extent, drawing px
PANEL_W, LETTER = 330.0, 15.0  # printed width of each panel and the letter strip above it, pt
GLYPH_R, GLYPH_LW, EDGE_LW = 1.5, .5, .55  # pt
RENDER_SHA = 'cffc21eb11f16b70b6440b4c71c784f755a57f0eddb60937fbfd38e7f0b6ede1'
PANELS = [('claude-opus-5', 'factorial_case2_opus5_tools_grid_20261107',
           '8afdf69d1dac0f0ce7f7fd3d018d4ca5f57145ce6a8e0529bd4777d7a5a1fe9e'),
          ('gpt-6.1-sol', 'factorial_case2_gpt61sol_tools_grid_20261107',
           '2c24e85665a0cd7d5c19df928ac50456fd16f1ae32987dad6deea058cb0765e1'),
          ('claude-sonnet-5', 'factorial_case2_sonnet5_tools_grid_20261107',
           '690bffcd6d6b3ffd31258972df4aa37871ce91d8c9b189b225d597d0eb0e663c')]
RC = {'svg.fonttype': 'none', 'font.family': 'DejaVu Serif', 'pdf.fonttype': 42}


def main():
    image = RUNS / 'cpuc_sunrise_centraleast_500-230kV_figB-31/render/full-1.png'
    assert sha(image) == RENDER_SHA
    img = Image.open(image).convert('RGB')
    x0, y0, x1, y1 = CROP
    runs = [load_run(name, h) for _, name, h in PANELS]
    assert len({m['drawing_sha256'] for m, _ in runs}) == 1 and len({m['scope'] for m, _ in runs}) == 1
    for (model, _, _), (meta, graph) in zip(PANELS, runs):
        assert meta['model'] == model and meta['factorial']['tools'] and meta['factorial']['grid']
        assert meta['drawing_px'] == list(img.size)
        assert all(x0 <= n['x'] <= x1 and y0 <= n['y'] <= y1 for n in graph['nodes'])
    px_pt = (x1 - x0) / PANEL_W
    h = PANEL_W * (y1 - y0) / (x1 - x0)
    H = 3 * (h + LETTER)
    with plt.rc_context(RC):
        fig = plt.figure(figsize=(PANEL_W / 72, H / 72))
        for k, (_, graph) in enumerate(runs):
            bottom = H - (k + 1) * (h + LETTER)
            ax = fig.add_axes([0, bottom / H, 1, h / H])
            ax.set_xlim(x0, x1); ax.set_ylim(y1, y0); ax.set_aspect('equal'); ax.axis('off')
            fig.text(0, (bottom + h + 3) / H, f'({"abc"[k]})', fontfamily='DejaVu Serif', fontweight='bold',
                     fontsize=10, ha='left', va='baseline')
            ax.imshow(img.crop(CROP), extent=(x0, x1, y1, y0), alpha=.45, interpolation='lanczos', zorder=0)
            pos = {n['id']: (n['x'], n['y']) for n in graph['nodes']}
            for e in graph['edges']:
                (xa, ya), (xb, yb) = pos[e['a']], pos[e['b']]
                ax.plot([xa, xb], [ya, yb], color='#555555', lw=EDGE_LW, zorder=2)
            for n in graph['nodes']:
                glyph(ax, n, GLYPH_R * px_pt, GLYPH_LW)
        fig.savefig(OUT, dpi=300, facecolor='white', metadata={'CreationDate': None})
        plt.close(fig)
    print(OUT.name, f'{PANEL_W:.0f} x {H:.1f} pt;', [(len(g['nodes']), len(g['edges'])) for _, g in runs])


if __name__ == '__main__':
    main()
