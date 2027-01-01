"""Table 1 node symbols for substation models drawn over a drawing in Matplotlib.

Same kind-specific geometry and dark gray as table_node_symbols.py and fig_case1_ai_revision.py
(reference half-size 5.2: bus 20 x 4, square 10.4, transformer circles r 4 at +/-2.5, junction r 2.1,
outline 1.8), scaled to a half-size r given in drawing pixels. The axes are expected to run
y downward (drawing pixel coordinates), as in every overlay figure.
"""
import json
import hashlib
from pathlib import Path

from matplotlib.patches import Circle, Polygon, Rectangle

DARK = '#303030'
RUNS = Path(__file__).resolve().parents[1] / 'runs'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def glyph(ax, node, r, lw, color=DARK, z=4):
    """One node: shape = node kind (Table 1); r = half-size in drawing px, lw = outline in pt."""
    x, y, kind = node['x'], node['y'], node['kind']
    u = r / 5.2
    if kind == 'bus':
        ax.add_patch(Rectangle((x - 10 * u, y - 2 * u), 20 * u, 4 * u, facecolor=color, edgecolor='none', zorder=z))
    elif kind in ('breaker', 'disconnect'):
        ax.add_patch(Rectangle((x - r, y - r), 2 * r, 2 * r, facecolor=color if kind == 'breaker' else 'white',
                               edgecolor=color, lw=lw, zorder=z))
        if kind == 'disconnect':
            ax.plot([x - r, x + r], [y + r, y - r], color=color, lw=lw, solid_capstyle='butt', zorder=z + .1)
    elif kind == 'transformer':
        for dx in (-2.5 * u, 2.5 * u):
            ax.add_patch(Circle((x + dx, y), 4 * u, facecolor='white', edgecolor=color, lw=lw, zorder=z))
    elif kind == 'terminal':
        ax.add_patch(Polygon([(x, y - r), (x + r, y + r), (x - r, y + r)], facecolor=color, edgecolor=color,
                             lw=lw, zorder=z))
    elif kind == 'junction':
        ax.add_patch(Circle((x, y), 2.1 * u, facecolor=color, edgecolor='none', zorder=z + .5))
    else:
        raise ValueError(f'Unknown node kind: {kind}')


def load_run(name, network_sha=None):
    """run.json and network.json of a saved run, read as saved; optional hash check of the graph."""
    run = RUNS / name
    assert run.is_dir(), f'{run} not found'
    path = run / 'network.json'
    if network_sha:
        # The figures show the graph as it was when drawn; later review edits are kept in
        # network_before_review.json and revisions/*/pre/network.json, so take the saved
        # version whose hash matches.
        saved = [path, run / 'network_before_review.json', *sorted(run.glob('revisions/*/pre/network.json'))]
        matches = [p for p in saved if p.exists() and sha(p) == network_sha]
        assert matches, f'{name}: no saved network.json with hash {network_sha}'
        path = matches[0]
    graph = json.loads(path.read_text())
    assert len({n['id'] for n in graph['nodes']}) == len(graph['nodes'])
    return json.loads((run / 'run.json').read_text()), graph
