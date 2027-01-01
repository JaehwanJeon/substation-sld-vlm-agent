#!/usr/bin/env python3
"""Count the agreed Case 1 graph edit distance for each cell from mapping/<cell>.csv, and collect elapsed times.

Undirected simple graphs, every declared node and edge, unit cost, edit path candidate -> reference:
  V+  reference node with no candidate node (inserted)    V-  candidate node with no reference node (deleted)
  E+  reference edge absent between the mapped endpoints  E-  candidate edge with no reference edge (deleted)
Edges at an inserted or deleted node are counted separately. No label, kind, voltage or coordinate cost; no contraction.
The mapping is read, never searched. After counting, the edits are applied to the candidate and the result must equal
the reference exactly.

    python3 count_ged.py        # writes out/summary.json and out/<cell>_edits.csv
"""
import csv, hashlib, json, os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, HERE)
from build_mapping import CELLS, REF  # noqa: E402

CONTROLLERS = {
    'opus': 'cases/benchmark1/analysis/factorial_grid_tools_20261105/execution.json',
    'gpt': 'cases/benchmark1/analysis/factorial_grid_tools_gpt61sol_20261106/execution.json',
    'sonnet': 'cases/benchmark1/analysis/factorial_grid_tools_sonnet5_20261106/execution.json',
}


def load_graph(path):
    g = json.load(open(path))
    ids = [n['id'] for n in g['nodes']]
    assert len(ids) == len(set(ids)), f'{path}: duplicate node id'
    nodes = set(ids)
    edges = set()
    for e in g['edges']:
        a, b = e['a'], e['b']
        assert a in nodes and b in nodes, f'{path}: edge endpoint missing {a}-{b}'
        assert a != b, f'{path}: self-loop {a}'
        k = frozenset((a, b))
        assert k not in edges, f'{path}: duplicate edge {a}-{b}'
        edges.add(k)
    return nodes, edges


def load_mapping(path, cand_nodes, ref_nodes):
    m, seen_c, seen_r = {}, Counter(), Counter()
    for r in csv.DictReader(open(path)):
        if r['cand_id']:
            seen_c[r['cand_id']] += 1
        if r['ref_id']:
            seen_r[r['ref_id']] += 1
        if r['status'] == 'matched':
            m[r['cand_id']] = r['ref_id']
    assert set(seen_c) == cand_nodes and max(seen_c.values()) == 1, f'{path}: candidate rows incomplete or repeated'
    assert set(seen_r) == ref_nodes and max(seen_r.values()) == 1, f'{path}: reference rows incomplete or repeated'
    return m


def score(ref, cand, m):
    (rn, re), (cn, ce) = ref, cand
    assert set(m) <= cn and set(m.values()) <= rn, 'mapping names an unknown node'
    assert len(set(m.values())) == len(m), 'mapping not injective'
    v_ins = sorted(rn - set(m.values()))
    v_del = sorted(cn - set(m))
    kept, e_del = set(), []
    for e in ce:
        a, b = sorted(e)
        if a in m and b in m and frozenset((m[a], m[b])) in re:
            kept.add(frozenset((m[a], m[b])))
        else:
            e_del.append((a, b))
    e_ins = sorted(tuple(sorted(e)) for e in re - kept)
    e_del.sort()
    inv = {r: c for c, r in m.items()}
    # apply the edits to the candidate, renamed into reference ids
    name = lambda c: m.get(c, ('cand', c))
    hn = {name(c) for c in cn}
    he = {frozenset(map(name, e)) for e in ce}
    hn -= {('cand', c) for c in v_del}
    he -= {frozenset(map(name, e)) for e in e_del}
    hn |= set(v_ins)
    he |= {frozenset(e) for e in e_ins}
    assert hn == rn and he == re, 'edited candidate differs from the reference'
    assert len(kept) + len(e_del) == len(ce) and len(kept) + len(e_ins) == len(re)
    assert len(m) + len(v_del) == len(cn) and len(m) + len(v_ins) == len(rn)
    at_del = sum(1 for a, b in e_del if a not in m or b not in m)
    at_ins = sum(1 for a, b in e_ins if a not in inv or b not in inv)
    return {
        'V+': len(v_ins), 'V-': len(v_del), 'E+': len(e_ins), 'E-': len(e_del),
        'GED': len(v_ins) + len(v_del) + len(e_ins) + len(e_del),
        'nodes_matched': len(m), 'edges_matched': len(kept),
        'E+_at_inserted_node': at_ins, 'E+_between_matched': len(e_ins) - at_ins,
        'E-_at_deleted_node': at_del, 'E-_between_matched': len(e_del) - at_del,
        '_ops': {'V+': v_ins, 'V-': v_del, 'E+': e_ins, 'E-': [tuple(e) for e in e_del]},
    }


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def timing(cell, run):
    rd = os.path.join(ROOT, 'runs', run)
    ex = json.load(open(os.path.join(ROOT, CONTROLLERS[cell.split('_')[0]])))
    [er] = [r for r in ex['runs'] if r['name'] == run]
    wall = er['finished'] - er['started']
    if 'wall_seconds' in er:
        assert abs(er['wall_seconds'] - wall) < 0.06, (run, er['wall_seconds'], wall)
    usage = json.load(open(os.path.join(rd, 'usage.json')))
    rj = json.load(open(os.path.join(rd, 'run.json')))
    reqs = [json.loads(l) for l in open(os.path.join(rd, 'requests.jsonl')) if l.strip()]
    reqs = [q for q in reqs if 'call' in q]  # last line is a closing event record
    api_sum = sum(q['t1'] - q['t0'] for q in reqs)
    from datetime import datetime
    iso = lambda s: datetime.fromisoformat(s).timestamp()
    return {
        'wall_seconds': round(wall, 1),
        'wall_source': f'{CONTROLLERS[cell.split("_")[0]]} runs[name={run}] finished - started'
                       + (' (= stored wall_seconds)' if 'wall_seconds' in er else ' (no stored wall_seconds)'),
        'controller_started_unix': er['started'], 'controller_finished_unix': er['finished'],
        'api_seconds_total': usage['seconds_total'],
        'api_seconds_source': f'runs/{run}/usage.json seconds_total',
        'api_seconds_recomputed_from_requests': round(api_sum, 1),
        'run_json_started_at': rj['started_at'], 'run_json_finished_at': rj['finished_at'],
        'run_json_span_seconds': iso(rj['finished_at']) - iso(rj['started_at']),
        'calls': len(reqs), 'status': er['status'], 'outcome': er['outcome'],
        'models_requested': sorted({q['model'] for q in reqs}), 'models_served': sorted({q['served'] for q in reqs}),
        'run_json_model': rj['model'], 'run_json_model_served': rj.get('model_served'),
        'grid': rj['grid'], 'tools': len(rj['tools']), 'arm': rj['factorial']['arm'],
    }


def main():
    rp = os.path.join(ROOT, REF)
    ref = load_graph(rp)
    alts = json.load(open(os.path.join(HERE, 'mapping', 'alternatives.json')))
    os.makedirs(os.path.join(HERE, 'out'), exist_ok=True)
    summary = {'reference': {'path': REF, 'sha256': sha(rp), 'nodes': len(ref[0]), 'edges': len(ref[1])},
               'cost_model': __doc__.split('\n\n')[1].strip(), 'cells': {}}
    for cell, run in CELLS.items():
        cp = os.path.join(ROOT, 'runs', run, 'network.json')
        cand = load_graph(cp)
        mp = os.path.join(HERE, 'mapping', f'{cell}.csv')
        m = load_mapping(mp, cand[0], ref[0])
        s = score(ref, cand, m)
        ops = s.pop('_ops')
        with open(os.path.join(HERE, 'out', f'{cell}_edits.csv'), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['op', 'a', 'b'])
            for op in ('V+', 'V-'):
                w.writerows([op, x, ''] for x in ops[op])
            for op in ('E+', 'E-'):
                w.writerows([op, a, b] for a, b in ops[op])
        alt_out = []
        for a in alts.get(cell, []):
            m2 = dict(m)
            m2.update(a['swap'])
            s2 = score(ref, cand, m2)
            s2.pop('_ops')
            alt_out.append({'name': a['name'], 'swap': a['swap'], 'GED': s2['GED'], 'delta': s2['GED'] - s['GED'],
                            'V+': s2['V+'], 'V-': s2['V-'], 'E+': s2['E+'], 'E-': s2['E-'], 'why': a['why']})
        summary['cells'][cell] = {
            'run_id': run, 'network': f'runs/{run}/network.json', 'network_sha256': sha(cp),
            'candidate_nodes': len(cand[0]), 'candidate_edges': len(cand[1]),
            'mapping': os.path.relpath(mp, ROOT), **s, 'alternatives': alt_out, **timing(cell, run)}
    json.dump(summary, open(os.path.join(HERE, 'out', 'summary.json'), 'w'), indent=1)
    hdr = f'{"cell":13} {"V+":>3} {"V-":>3} {"E+":>4} {"E-":>4} {"GED":>4}  {"wall s":>7} {"api s":>7}  model / arm'
    print(hdr)
    for cell, c in summary['cells'].items():
        alt = '; '.join(f'{a["name"]} {a["delta"]:+d}' for a in c['alternatives'])
        print(f'{cell:13} {c["V+"]:3} {c["V-"]:3} {c["E+"]:4} {c["E-"]:4} {c["GED"]:4}  {c["wall_seconds"]:7.1f} '
              f'{c["api_seconds_total"]:7.1f}  {",".join(c["models_served"])} / {c["arm"]}' + (f'  [{alt}]' if alt else ''))


if __name__ == '__main__':
    main()
