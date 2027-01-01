"""Add editable external-line labels to the Case 2 drawing (data/case2_sld.png)."""
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'data' / 'case2_sld.png'
OUT = HERE / 'output'
STEM = 'fig_case2_sld_labeled'
LABELS = [
    {'id': 'L1', 'name': 'Imperial Valley', 'voltage': '500 kV',
     'text_xy': [700, 650], 'leader_start': [500, 845], 'terminal_xy': [111, 998]},
    {'id': 'R1', 'name': 'Sycamore Canyon #2', 'voltage': '230 kV',
     'text_xy': [2430, 45], 'leader_start': [2635, 260], 'terminal_xy': [2768, 329]},
    {'id': 'R2', 'name': 'Sycamore Canyon #1', 'voltage': '230 kV',
     'text_xy': [2430, 760], 'leader_start': [2635, 960], 'terminal_xy': [2768, 1040]},
]


def main():
    img = Image.open(SOURCE).convert('RGB')
    width, height = img.size
    assert (width, height) == (3010, 1569), img.size
    OUT.mkdir(exist_ok=True)
    width_pt = 390.0
    height_pt = width_pt * height / width
    px_per_pt = width / width_pt
    rc = {'svg.fonttype': 'none', 'pdf.fonttype': 42, 'font.family': 'DejaVu Serif'}
    with plt.rc_context(rc):
        fig = plt.figure(figsize=(width_pt / 72, height_pt / 72), facecolor='white')
        ax = fig.add_axes([0, 0, 1, 1])
        ax.imshow(img, extent=(0, width, height, 0), interpolation='lanczos', zorder=0)
        ax.set(xlim=(0, width), ylim=(height, 0))
        ax.set_aspect('equal')
        ax.axis('off')
        text_boxes = []
        colour = '#34495e'
        for item in LABELS:
            x, y = item['text_xy']
            names = item['name'].split(' ', 1) if item['name'].startswith('Sycamore') else [item['name']]
            lines = [(item['id'], 9.0, 'bold')]
            lines += [(name, 8.5, 'normal') for name in names]
            lines += [(item['voltage'], 8.5, 'normal')]
            spacing = 8.8 if len(lines) == 4 else 10.5
            for index, (text, size, weight) in enumerate(lines):
                artist = ax.text(x, y + index * spacing * px_per_pt, text,
                                 ha='center', va='top', color=colour,
                                 fontsize=size, fontweight=weight, zorder=5)
                artist.set_gid(f"label-{item['id']}-{index}")
                text_boxes.append(artist)
            arrow = ax.annotate('', xy=item['terminal_xy'], xytext=item['leader_start'],
                                arrowprops={'arrowstyle': '->', 'color': colour,
                                            'lw': 0.6, 'linestyle': (0, (2.5, 2.5)),
                                            'shrinkA': 0, 'shrinkB': 2}, zorder=4)
            arrow.set_gid(f"leader-{item['id']}")
        fig.canvas.draw()
        bounds = fig.bbox
        for artist in text_boxes:
            box = artist.get_window_extent(fig.canvas.get_renderer())
            assert bounds.contains(box.x0, box.y0) and bounds.contains(box.x1, box.y1), artist.get_text()
        for ext in ['svg', 'pdf', 'png']:
            fig.savefig(OUT / f'{STEM}.{ext}', dpi=300, facecolor='white')
        plt.close(fig)
    print('wrote', ', '.join(f'{STEM}.{ext}' for ext in ['svg', 'pdf', 'png']))

if __name__ == '__main__':
    main()
