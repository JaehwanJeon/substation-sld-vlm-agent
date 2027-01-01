"""Case 1 models of Claude Sonnet 5 with and without tools over the whole drawing (Figure, Section 4.1).

Re-renders the approved draft (scratch case1-coordinate-comparison/draw_overlays.py) with the Table 1
node symbols at the size used in the Case 1 revision figure (model_glyphs.py, half-size 5.2 drawing px),
drawn at the 468 pt text width so that the panel letters are 10 pt on the page. Saved coordinates and
edges are unchanged; the drawing extent is the whole sheet.

Run: MPLCONFIGDIR=<scratch dir> <python with matplotlib> -I figures/src/fig_case1_sonnet_coordinate_comparison.py
"""
from pathlib import Path
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_glyphs import DARK, RUNS, glyph, load_run

OUT = Path(__file__).resolve().parent / 'output' / 'fig_case1_sonnet_coordinate_comparison'
PANELS = [('factorial_benchmark1_sonnet5_tools_grid_20261106', True,
           '6bae1e161758357362329b0bb0b33b0cb1953f5c5ade3a374b2f07ea1b32a869'),
          ('factorial_benchmark1_sonnet5_notools_nogrid_20261106', False,
           'fafe91579d59e88691070f5a3106f4f312213d1b3b21459d59f42b00ebaa04ab')]
WIDTH_PT, LETTER_PT = 468.0, 15.0
GLYPH_R_PX, GLYPH_LW = 5.2, .6  # half-size in drawing px as in the Case 1 revision figure; outline pt
EDGE_LW = .7
RC = {'svg.fonttype': 'none', 'font.family': 'DejaVu Serif', 'pdf.fonttype': 42}


def main():
    runs = [load_run(name, h) for name, _, h in PANELS]
    for (name, tools, _), (meta, _) in zip(PANELS, runs):
        assert meta['model'] == 'claude-sonnet-5' and meta['factorial']['tools'] == tools
    assert runs[0][0]['drawing_sha256'] == runs[1][0]['drawing_sha256'] and runs[0][0]['scope'] == runs[1][0]['scope']
    img = Image.open(RUNS / PANELS[0][0] / 'render/full-1.png').convert('RGB')
    W, H_px = img.size
    assert [W, H_px] == runs[0][0]['drawing_px'] == runs[1][0]['drawing_px']
    h = WIDTH_PT * H_px / W
    H = 2 * (h + LETTER_PT)
    with plt.rc_context(RC):
        fig = plt.figure(figsize=(WIDTH_PT / 72, H / 72))
        for k, (_, graph) in enumerate(runs):
            bottom = H - (k + 1) * (h + LETTER_PT)
            ax = fig.add_axes([0, bottom / H, 1, h / H])
            ax.set_xlim(0, W); ax.set_ylim(H_px, 0); ax.set_aspect('equal'); ax.axis('off')
            fig.text(0, (bottom + h + 3) / H, f'({"ab"[k]})', fontfamily='DejaVu Serif', fontweight='bold',
                     fontsize=10, ha='left', va='baseline')
            ax.imshow(img, extent=(0, W, H_px, 0), alpha=.55, zorder=0)
            pos = {n['id']: (n['x'], n['y']) for n in graph['nodes']}
            for e in graph['edges']:
                (xa, ya), (xb, yb) = pos[e['a']], pos[e['b']]
                ax.plot([xa, xb], [ya, yb], color=DARK, lw=EDGE_LW, zorder=2)
            for n in graph['nodes']:
                glyph(ax, n, GLYPH_R_PX, GLYPH_LW)
        for ext in ('pdf', 'png'):
            fig.savefig(f'{OUT}.{ext}', dpi=300, facecolor='white',
                        metadata={'CreationDate': None} if ext == 'pdf' else None)
        plt.close(fig)
    print(OUT.name, f'{WIDTH_PT:.0f} x {H:.1f} pt;', [(len(g['nodes']), len(g['edges'])) for _, g in runs])


if __name__ == '__main__':
    main()
