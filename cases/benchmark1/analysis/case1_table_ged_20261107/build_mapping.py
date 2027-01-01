#!/usr/bin/env python3
"""Physical-object correspondence for the six Case 1 cells against runs/SLD_benchmark1/network.json.

A candidate node is matched to the reference node for the same drawing object. Rules, applied in this order:

  label     breaker label = bay number (reference line bays carry a trailing 1, 2691 = bay 269);
            transformer 1#/2#. Kind is ignored (a node labelled 5061 of kind disconnect is breaker 5061).
  bus       explicit per run (BUSES): voltage level, left/right pair from the labelled bays it carries,
            upper/lower from the candidate's own bus order. Candidate bus labels are not trusted.
  term500   explicit per run (TERM500): which of the six 500 kV arrows, from the candidate's label,
            its own x order or its REPORT, with the tap it is wired to recorded but not used.
  override  explicit per run (OVERRIDES) for nodes the rules above and below cannot place.
  junction  the set of labelled breakers it joins, directly or through one disconnect.
  term220   the line bay it ends (its labelled breaker, directly or through one disconnect).
  ds        the two items it sits between, after mapping: the reference disconnect between the same two.

Anything else is candidate-only (deleted); reference nodes left over are reference-only (inserted).
Coordinates are written out for review; they never override a label or role match.
ALTERNATIVES lists the readings left open; count_ged.py scores them separately.

    python3 build_mapping.py            # writes mapping/<cell>.csv
"""
import csv, json, os, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
REF = 'runs/SLD_benchmark1/network.json'

CELLS = {
    'opus_tools':   'factorial_benchmark1_opus5_tools_grid_20261105',
    'opus_none':    'factorial_benchmark1_opus5_notools_nogrid_20261105',
    'gpt_tools':    'factorial_benchmark1_gpt61sol_tools_grid_20261106',
    'gpt_none':     'factorial_benchmark1_gpt61sol_notools_nogrid_20261106',
    'sonnet_tools': 'factorial_benchmark1_sonnet5_tools_grid_20261106',
    'sonnet_none':  'factorial_benchmark1_sonnet5_notools_nogrid_20261106',
}

BUSES = {
    'opus_tools': {'b500II': 'b5II', 'b500I': 'b5I', 'b220IV': 'b2IV', 'b220III': 'b2III',
                   'b220II': 'b2II', 'b220I': 'b2I', 'b35II': 'b35II', 'b35I': 'b35I'},
    'opus_none': {'B500_II': 'b5II', 'B500_I': 'b5I', 'B220_IV': 'b2IV', 'B220_III': 'b2III',
                  'B220_II': 'b2II', 'B220_I': 'b2I', 'B35_II': 'b35II', 'B35_I': 'b35I'},
    'gpt_tools': {'rII': 'b5II', 'rI': 'b5I', 'mIV': 'b2IV', 'mIII': 'b2III', 'mII': 'b2II', 'mI': 'b2I'},
    # b2 is labelled 'II' but is the lower bus of the left pair (bays 268-273, 202, 234, 213)
    'gpt_none': {'bh2': 'b5II', 'bh1': 'b5I', 'b4': 'b2IV', 'b2': 'b2III', 'b3': 'b2II', 'b1': 'b2I'},
    'sonnet_tools': {'bus_II_500': 'b5II', 'bus_I_500': 'b5I', 'bus_IV': 'b2IV', 'bus_III': 'b2III',
                     'bus_II_220': 'b2II', 'bus_I_220': 'b2I', 'bus_II_35': 'b35II', 'bus_I_35': 'b35I'},
    # right pair is labelled IV/III by the model but carries bays 261-266 and 201
    'sonnet_none': {'busII': 'b5II', 'busI': 'b5I', 'busIV_L': 'b2IV', 'busIII_L': 'b2III',
                    'busIV_R': 'b2II', 'busIII_R': 'b2I', 'busB_II': 'b35II', 'busB_I': 'b35I'},
}

# reference arrows: L5a x27, L5b x107, L5c x180, L5d x269, L5e x309, L5f x389 (string 292 carries L5d and L5e)
TERM500 = {
    'opus_tools': {'t500a': ('L5a', 'x25'), 't500b': ('L5b', 'x117'), 't500c': ('L5c', 'x178'),
                   't500d': ('L5d', 'x269'), 't500e': ('L5e', 'x308'), 't500f': ('L5f', 'x390')},
    'opus_none': {'t_L1': ('L5a', 'x25'), 't_L2': ('L5b', 'x105; REPORT: line stub x=105 -> 5043/5042 tap'),
                  't_L3': ('L5c', 'x165'),
                  't_L4': ('L5d', 'x250, left of the two string-292 arrows; REPORT: line stub x=250 -> 5053/5052 tap'),
                  't_L5': ('L5e', 'x300, right of the two string-292 arrows; REPORT: line stub x=300 -> 5052/5051 tap'),
                  't_L6': ('L5f', 'x385')},
    'gpt_tools': {'rL1': ('L5a', 'x27'), 'rL2': ('L5b', 'x108'), 'rL3': ('L5c', 'x179'),
                  'rL4': ('L5d', 'x270'), 'rL5': ('L5e', 'x309'), 'rL6': ('L5f', 'x390')},
    'gpt_none': {'th27': ('L5a', 'x27'), 'th108': ('L5b', 'x108'), 'th179': ('L5c', 'x179'),
                 'th270': ('L5d', 'x270'), 'th309': ('L5e', 'x309'), 'th390': ('L5f', 'x390')},
    'sonnet_tools': {'T148': ('L5a', 'label 148.574 = readout over x27 arrow'),
                     'T228': ('L5b', 'label 228.34 = readout over x107 arrow'),
                     'T301a': ('L5c', 'label 301.029 = readout over x180 arrow'),
                     'T154': ('L5d', 'label 154.358 = readout over x269 arrow'),
                     'T113': ('L5e', 'label 113.561 = readout over x309 arrow'),
                     'T301b': ('L5f', 'label 301.714 = readout over x389 arrow')},
    'sonnet_none': {'t1': ('L5a', 'string 506x, only line there'), 't2': ('L5b', 'string 504x, only line there'),
                    't3': ('L5c', 'string 503x, only line there'),
                    't4': ('L5e', 'string 505x carries L5d and L5e; x285 is the string column and REPORT says one '
                                  'line per string with the tap assumed, so the arrow is read from the tap it joins '
                                  '(5053/5052 = upper = L5e); see ALTERNATIVES'),
                    't5': ('L5f', 'string 502x, only line there')},
}

OVERRIDES = {
    'sonnet_none': {
        't234': ('L269', 'terminal of the model\'s left-most 220 kV feeder (REPORT: 6+6 feeders = 6+6 readouts); '
                         'the left-most arrow is L269; bay 269 has no other node'),
    },
}

# readings left open: {cell: [(name, {cand: alt_ref}, why)]}
ALTERNATIVES = {
    'opus_none': [
        ('ds202_201_by_drawn_x', {'d202l': 'd202a', 'd202u': 'd202b', 'd201l': 'd201a', 'd201u': 'd201b'},
         'drawn x order instead of bus served; REPORT item 3 says the selector glyphs were not legible and the legs '
         'were posited as (upper bus, lower bus), so the primary reading follows the bus each leg reaches'),
        ('string292_by_tap', {'t_L4': 'L5e', 't_L5': 'L5d'},
         'arrow read from the tap joined instead of x order and REPORT; would hide the stated tap swap'),
    ],
    'sonnet_none': [
        ('t4_is_L5d', {'t4': 'L5d'}, 'the dropped string-292 line could be L5e instead of L5d'),
        ('f234_is_cb2691', {'f234': 'cb2691'},
         'node labelled 234 sits in the line-bay row with a terminal; it could be the bay-269 breaker misread'),
    ],
}

KIND_SKIP_LABEL = {'bus', 'terminal', 'transformer'}


def load(path):
    g = json.load(open(os.path.join(ROOT, path)))
    nodes = {n['id']: n for n in g['nodes']}
    adj = defaultdict(set)
    for e in g['edges']:
        adj[e['a']].add(e['b'])
        adj[e['b']].add(e['a'])
    return nodes, adj


def ref_breaker_keys(rn):
    keys = {}
    for i, n in rn.items():
        if n['kind'] != 'breaker':
            continue
        lab = n['label']
        keys[lab] = i
        if len(lab) == 4 and lab.startswith('2') and lab.endswith('1'):
            keys[lab[:3]] = i
    return keys


def breakers_near(i, nodes, adj, is_breaker):
    """labelled breakers adjacent to i, directly or through one disconnect (kind disconnect, not a breaker)."""
    out = set()
    for j in adj[i]:
        if is_breaker(j):
            out.add(j)
        elif nodes[j]['kind'] == 'disconnect':
            out |= {k for k in adj[j] if k != i and is_breaker(k)}
    return out


def build(cell):
    rn, radj = load(REF)
    cn, cadj = load(f'runs/{CELLS[cell]}/network.json')
    rkeys = ref_breaker_keys(rn)
    m, why = {}, {}

    def put(c, r, basis, reason):
        assert c in cn, (cell, c)
        assert r in rn, (cell, r)
        assert c not in m, (cell, c, 'mapped twice')
        assert r not in m.values(), (cell, r, 'reference node used twice')
        m[c] = r
        why[c] = (basis, reason)

    # label
    for c, n in cn.items():
        lab = (n.get('label') or '').strip()
        if n['kind'] == 'transformer' and lab in ('1#', '2#'):
            put(c, {'1#': 'tr1', '2#': 'tr2'}[lab], 'label', f'transformer {lab}')
        elif n['kind'] not in KIND_SKIP_LABEL and lab in rkeys:
            put(c, rkeys[lab], 'label', f'breaker label {lab}' + ('' if n['kind'] == 'breaker'
                                                                   else f' (candidate kind {n["kind"]})'))
    # bus
    rb = lambda j: rn[j]['kind'] == 'breaker'
    for c, r in BUSES.get(cell, {}).items():
        cb = {m[k] for k in cand_reach(c, cn, cadj, m)}
        rr = ref_reach(r, rn, radj)
        put(c, r, 'bus', f'cand label {cn[c].get("label")!r}; labelled bays reached {len(cb & rr)}/{len(cb)} '
                         f'shared with {r} ({len(rr)} in reference)')
    # term500 and overrides
    for c, (r, ev) in TERM500.get(cell, {}).items():
        tap = ','.join(sorted(cadj[c]))
        put(c, r, 'term500', f'{ev}; wired to {tap}')
    for c, (r, ev) in OVERRIDES.get(cell, {}).items():
        put(c, r, 'override', ev)
    # junction
    for c, n in cn.items():
        if c in m or n['kind'] != 'junction':
            continue
        cb = frozenset(m[k] for k in breakers_near(c, cn, cadj, lambda k: k in m and rn[m[k]]['kind'] == 'breaker'))
        hits = [r for r, rnode in rn.items() if rnode['kind'] == 'junction' and r not in m.values()
                and frozenset(breakers_near(r, rn, radj, rb)) == cb and cb]
        if len(hits) == 1:
            put(c, hits[0], 'junction', 'joins ' + '+'.join(sorted(cb)))
    # term220
    for c, n in cn.items():
        if c in m or n['kind'] != 'terminal':
            continue
        cb = breakers_near(c, cn, cadj, lambda k: k in m and rn[m[k]]['kind'] == 'breaker')
        hits = {t for b in cb for t in ref_terminals_of(m[b], rn, radj)} - set(m.values())
        if len(hits) == 1:
            put(c, hits.pop(), 'term220', 'ends bay of ' + '+'.join(sorted(m[b] for b in cb)))
    # ds
    for c, n in cn.items():
        if c in m or n['kind'] != 'disconnect' or len(cadj[c]) != 2:
            continue
        a, b = sorted(cadj[c])
        if a not in m or b not in m:
            continue
        hits = [r for r in radj[m[a]] & radj[m[b]] if rn[r]['kind'] == 'disconnect' and r not in m.values()]
        if len(hits) == 1:
            put(c, hits[0], 'ds', f'between {m[a]} and {m[b]}')
    return rn, cn, radj, cadj, m, why


def reach(start, adj, is_breaker, passable):
    """breakers reached from a bus within 3 hops, passing only through disconnects and junctions."""
    out, front, seen = set(), {start}, {start}
    for _ in range(3):
        nxt = set()
        for i in front:
            for j in adj[i] - seen:
                seen.add(j)
                if is_breaker(j):
                    out.add(j)
                elif passable(j):
                    nxt.add(j)
        front = nxt
    return out


def cand_reach(c, cn, cadj, m):
    return reach(c, cadj, lambda j: j in m and m[j].startswith('cb'),
                 lambda j: cn[j]['kind'] in ('disconnect', 'junction'))


def ref_reach(r, rn, radj):
    return reach(r, radj, lambda j: rn[j]['kind'] == 'breaker',
                 lambda j: rn[j]['kind'] in ('disconnect', 'junction'))


def ref_terminals_of(b, rn, radj):
    out = set()
    for j in radj[b]:
        if rn[j]['kind'] == 'terminal':
            out.add(j)
        elif rn[j]['kind'] == 'disconnect':
            out |= {k for k in radj[j] if rn[k]['kind'] == 'terminal'}
    return out


def write(cell, rn, cn, m, why):
    os.makedirs(os.path.join(HERE, 'mapping'), exist_ok=True)
    path = os.path.join(HERE, 'mapping', f'{cell}.csv')
    cols = ['status', 'cand_id', 'ref_id', 'basis', 'cand_kind', 'ref_kind', 'cand_label', 'ref_label',
            'cand_x', 'cand_y', 'ref_x', 'ref_y', 'reason']
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for c in sorted(cn, key=lambda i: (i not in m, m.get(i, ''), i)):
            n = cn[c]
            if c in m:
                r = rn[m[c]]
                w.writerow(['matched', c, m[c], why[c][0], n['kind'], r['kind'], n.get('label') or '',
                            r.get('label') or '', n['x'], n['y'], r['x'], r['y'], why[c][1]])
            else:
                w.writerow(['cand_only', c, '', '', n['kind'], '', n.get('label') or '', '', n['x'], n['y'],
                            '', '', 'no reference object (deleted)'])
        used = set(m.values())
        for r in sorted(set(rn) - used):
            x = rn[r]
            w.writerow(['ref_only', '', r, '', '', x['kind'], '', x.get('label') or '', '', '', x['x'], x['y'],
                        'not in candidate (inserted)'])
    return path


if __name__ == '__main__':
    for cell in CELLS:
        rn, cn, radj, cadj, m, why = build(cell)
        p = write(cell, rn, cn, m, why)
        print(f'{cell}: {len(m)} matched, {len(cn) - len(m)} cand_only, {len(rn) - len(m)} ref_only -> {os.path.relpath(p, ROOT)}')
    json.dump({k: [{'name': n, 'swap': s, 'why': w} for n, s, w in v] for k, v in ALTERNATIVES.items()},
              open(os.path.join(HERE, 'mapping', 'alternatives.json'), 'w'), indent=1)
