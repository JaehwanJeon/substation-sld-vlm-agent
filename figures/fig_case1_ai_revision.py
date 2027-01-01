"""Create a separate Figure-5-style draft from the saved Case I AI revision.

Preserves panel (a) and panel geometry from fig_case1_topology.svg.
Panels (b)/(c) use the revision pre-state/submitted state without graph edits.
Run with: python figures/fig_case1_ai_revision.py (needs cairosvg)
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET

import cairosvg

PAPER = Path(__file__).resolve().parent
RUN = Path(__file__).resolve().parents[1] / 'runs/factorial_benchmark1_opus5_tools_grid_20261105'
REV = RUN / 'revisions/r002-20261108T164515-9e3e2a'
OUT = PAPER / 'output'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
ET.register_namespace('xlink', 'http://www.w3.org/1999/xlink')
DARK = '#303030'
BLUE = '#C62828'


def tag(name):
    return '{' + NS + '}' + name


def add(parent, name, **attrs):
    return ET.SubElement(parent, tag(name), {k.replace('_', '-'): str(v) for k, v in attrs.items()})


def edge_set(graph):
    return {tuple(sorted((e['a'], e['b']))) for e in graph['edges']}


def require(parent, selector):
    element = parent.find(selector)
    assert element is not None, selector
    return element


def glyph(parent, node, color):
    """Retain the manuscript's kind-specific shapes with monochrome styling."""
    x, y = node['x'], node['y']
    r = 5.2
    kind = node['kind']
    common = dict(stroke=color, stroke_width=1.8)
    if kind == 'bus':
        add(parent, 'rect', x=x-10, y=y-2, width=20, height=4, fill=color)
    elif kind in ('breaker', 'disconnect'):
        add(parent, 'rect', x=x-r, y=y-r, width=2*r, height=2*r,
            fill=color if kind == 'breaker' else 'white', **common)
        if kind == 'disconnect':
            add(parent, 'line', x1=x-r, y1=y+r, x2=x+r, y2=y-r, **common)
    elif kind == 'transformer':
        for dx in (-2.5, 2.5):
            add(parent, 'circle', cx=x+dx, cy=y, r=4, fill='white', **common)
    elif kind == 'terminal':
        add(parent, 'polygon', points=f'{x},{y-r} {x+r},{y+r} {x-r},{y+r}', fill=color, **common)
    elif kind == 'junction':
        add(parent, 'circle', cx=x, cy=y, r=2.1, fill=color)
    else:
        raise ValueError(f'Unknown node kind: {kind}')


def main():
    assert RUN.is_dir() and REV.is_dir(), f'missing input: {REV}'
    baseline = PAPER / 'data' / 'fig_case1_topology.svg'
    if not baseline.exists():
        raise SystemExit(f'missing input: {baseline.relative_to(PAPER.parent)} (not included in this repository)')
    root = ET.parse(baseline).getroot()
    figure = require(root, f'{tag("g")}[@id="figure_1"]')
    panels = [require(figure, f'{tag("g")}[@id="axes_{i}"]') for i in (1, 2, 3)]
    before_a = ET.tostring(panels[0])
    source_bytes = {name: (REV / name).read_bytes() for name in ('pre/network.json', 'network.json', 'revision.json')}
    before = json.loads(source_bytes['pre/network.json'])
    after = json.loads(source_bytes['network.json'])
    record = json.loads(source_bytes['revision.json'])
    assert record['status'] == 'applied' and record['outcome'] == 'submitted'
    assert hashlib.sha256(source_bytes['pre/network.json']).hexdigest() == record['parent']['network']
    assert hashlib.sha256(source_bytes['network.json']).hexdigest() == record['applied']
    bn = {n['id']: n for n in before['nodes']}
    an = {n['id']: n for n in after['nodes']}
    added_nodes = an.keys() - bn.keys()
    assert not bn.keys() - an.keys()
    assert all(an[k] == v for k, v in bn.items())
    assert sorted(added_nodes) == record['diff']['added_nodes']
    added_edges = edge_set(after) - edge_set(before)
    assert added_edges == {tuple(sorted(e)) for e in record['diff']['added_edges']}
    counts = []
    for panel, graph, letter, oy in zip(panels[1:], (before, after), ('b', 'c'), (188.472774, 363.196274)):
        background = deepcopy(panel[0])
        label = deepcopy(next(g for g in panel if g.find(tag('text')) is not None))
        panel.clear()
        panel.set('id', f'panel_{letter}')
        # IDs in the reference are duplicated between panels; make these unique.
        for item in background.iter():
            if 'id' in item.attrib:
                item.set('id', f'{letter}_{item.get("id")}')
        panel.append(background)
        edge_group = add(panel, 'g', id=f'{letter}_edges', transform=f'translate(3.00024 {oy}) scale(0.3)')
        nodes = {n['id']: n for n in graph['nodes']}
        for edge in graph['edges']:
            a, b = edge['a'], edge['b']
            color = BLUE if letter == 'c' and tuple(sorted((a, b))) in added_edges else DARK
            n1, n2 = nodes[a], nodes[b]
            add(edge_group, 'line', id=f'{letter}_edge_{a}_{b}',
                x1=n1['x'], y1=n1['y'], x2=n2['x'], y2=n2['y'],
                stroke=color, stroke_width=2.2, stroke_linecap='round')
        node_group = add(panel, 'g', id=f'{letter}_nodes', transform=f'translate(3.00024 {oy}) scale(0.3)')
        for node in graph['nodes']:
            color = BLUE if letter == 'c' and node['id'] in added_nodes else DARK
            g = add(node_group, 'g', id=f'{letter}_node_{node["id"]}', data_kind=node['kind'], data_change='added' if color == BLUE else 'unchanged')
            glyph(g, node, color)
        panel.append(label)
        counts.append({'panel': letter, 'nodes': len(nodes), 'edges': len(graph['edges'])})
    assert ET.tostring(panels[0]) == before_a, 'Protected panel (a) changed.'
    OUT.mkdir(exist_ok=True)
    svg = OUT / 'fig_case1_ai_revision.svg'
    ET.ElementTree(root).write(svg, encoding='utf-8', xml_declaration=True)
    parsed = ET.parse(svg).getroot()
    assert ET.tostring(require(parsed, f'.//{tag("g")}[@id="axes_1"]')) == before_a
    for letter, graph in zip(('b', 'c'), (before, after)):
        assert len(require(parsed, f'.//{tag("g")}[@id="{letter}_nodes"]')) == len(graph['nodes'])
        assert len(require(parsed, f'.//{tag("g")}[@id="{letter}_edges"]')) == len(graph['edges'])
    cairosvg.svg2png(url=str(svg), write_to=str(svg.with_suffix('.png')), output_width=1560)
    cairosvg.svg2pdf(url=str(svg), write_to=str(svg.with_suffix('.pdf')))
    for name, data in source_bytes.items():
        assert (REV / name).read_bytes() == data, f'Source changed: {name}'
    print(json.dumps({'outputs': [str(svg.with_suffix(s)) for s in ('.svg', '.pdf', '.png')],
                      'panel_a_xml_unchanged': True, 'counts': counts,
                      'highlighted_nodes': len(added_nodes), 'highlighted_edges': len(added_edges),
                      'source_unchanged': True}, indent=2))


if __name__ == '__main__':
    main()
