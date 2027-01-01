#!/usr/bin/env python3
"""Case II Sonnet5 (post-revision r001) fixed drawing-object-mapping GED vs CURRENT reference.
Reuses score()/load_graph() from cases/benchmark1/analysis/case1_table_ged_20261107/count_ged.py (unit V+/V-/E+/E-,
no attribute/coordinate cost, no contraction, edits applied and checked against reference). Mapping is fixed, not searched.
    python3 -I -B score_ged.py
"""
import csv, hashlib, json, os, sys, types
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
CNT = os.path.join(ROOT, 'cases/benchmark1/analysis/case1_table_ged_20261107')
sys.modules['build_mapping'] = types.SimpleNamespace(CELLS={}, REF='')  # avoid executing Case 1 mapping builder
sys.path.insert(0, CNT)
import count_ged, check_count  # noqa: E402
CAND = 'runs/factorial_case2_sonnet5_tools_grid_20261107/network.json'
REV = 'runs/factorial_case2_sonnet5_tools_grid_20261107/revisions/r001-20261124T124334-bd202c/network.json'
PRE = 'runs/factorial_case2_sonnet5_tools_grid_20261107/revisions/r001-20261124T124334-bd202c/pre/network.json'
REF = 'runs/cpuc_sunrise_centraleast_500-230kV_figB-31/network.json'
EXP = {CAND: 'b8344c9978ed9071928f1066ceafbda27374773c9618012b0ca5a03136688a0f',
       REV: 'b8344c9978ed9071928f1066ceafbda27374773c9618012b0ca5a03136688a0f',
       PRE: '690bffcd6d6b3ffd31258972df4aa37871ce91d8c9b189b225d597d0eb0e663c',
       REF: 'f606c548218cc922e398a91e5d706efb3b73fe1672f35d3d0a33174188c456ac',
       'cases/benchmark1/analysis/case1_table_ged_20261107/count_ged.py': None,
       'cases/benchmark1/analysis/case1_table_ged_20261107/check_count.py': None}
A = 'drawing position + same neighbours/chain order'
# cand_id: (ref_id, region, basis)
MAP = {
 'n1': ('t_iv', '500kV IV line entrance', 'terminal label IMPERIAL VALLEY'),
 'n2': ('j_lnL', '500kV IV line entrance', A), 'n3': ('d21', '500kV IV line entrance', A),
 'n4': ('n1', '500kV IV line entrance', 'upper ring breaker, ' + A), 'n5': ('d22', '500kV IV line entrance', A),
 'n6': ('j_lnR', '500kV IV line entrance', A), 'n7': ('d23', '500kV IV line entrance', A),
 'n53': ('n3', '500kV IV line entrance', 'lower-left junction, same xy (355,1394)'),
 'n8': ('n2', '500kV IV line entrance', 'lower ring breaker, xy (383,1422)~(383,1427)'),
 'n54': ('n4', '500kV IV line entrance', 'lower-right junction, xy (412,1394)~(412,1395)'),
 'n9': ('d24', '500kV IV line entrance', A),
 'n10': ('b500n', '500kV bus', 'label 500kV North Bus'), 'n11': ('b500s', '500kV bus', 'label 500kV South Bus'),
 'n12': ('d7', '500kV Bay 2', 'label Bay 2, N-bus side'), 'n13': ('j_t1h', '500kV Bay 2', 'Bay 2 mid tap to AT1'),
 'n14': ('d8', '500kV Bay 2', 'S-bus side'),
 'n16': ('tr1', 'AT1', 'label Auto Transformer #1'), 'n25': ('tr2', 'AT2', 'label Auto Transformer #2'),
 'n18': ('d1', '500kV Bay 1', 'label Bay 1, N-bus side'), 'n19': ('cb1', '500kV Bay 1', A),
 'n20': ('d2', '500kV Bay 1', A), 'n21': ('j_iv', '500kV Bay 1', 'Bay 1 first mid tap (to IV ring), x=750'),
 'n22': ('d3', '500kV Bay 1', A), 'n23': ('cb2', '500kV Bay 1', A), 'n56': ('d4', '500kV Bay 1', A),
 'n57': ('j_t2h', '500kV Bay 1', 'Bay 1 second mid tap (to AT2), x~1022-1027'), 'n58': ('d5', '500kV Bay 1', A),
 'n59': ('cb3', '500kV Bay 1', A), 'n60': ('d6', '500kV Bay 1', 'S-bus side'),
 'n27': ('b230n', '230kV bus', 'label 230kV North Bus'), 'n28': ('b230s', '230kV bus', 'label 230kV South Bus'),
 'n40': ('t_sc2', '230kV upper bay', 'label SYCAMORE CANYON #2'), 'n52': ('t_sc1', '230kV lower bay', 'label SYCAMORE CANYON #1'),
}
for c, r in zip(['n29', 'n30', 'n31', 'n32', 'n33', 'n34', 'n35', 'n36', 'n37', 'n38', 'n39'],
                ['d9', 'cb4', 'd10', 'j_t1x', 'd11', 'cb5', 'd12', 'j_sc2', 'd13', 'cb6', 'd14']):
    MAP[c] = (r, '230kV upper bay (AT1/SC2)', A)
for c, r in zip(['n41', 'n42', 'n43', 'n44', 'n45', 'n46', 'n47', 'n48', 'n49', 'n50', 'n51'],
                ['d15', 'cb7', 'd16', 'j_t2x', 'd17', 'cb8', 'd18', 'j_sc1', 'd19', 'cb9', 'd20']):
    MAP[c] = (r, '230kV lower bay (AT2/SC1)', A)
UNMATCHED = {  # candidate-only, with reason (provisional where physical reading is open)
 'n55': ('500kV IV line entrance', 'element on lower-ring bypass between n53/n54; reference models this bypass as a plain edge n3-n4 '
         '(PROVISIONAL: candidate itself flags one-vs-two devices; reference convention = no device node)'),
 'n15': ('AT1 HV lead', 'disconnect labelled H1 between Bay 2 tap and AT1; reference connects j_t1h-tr1 directly (H1 bushing marker, no device node)'),
 'n17': ('AT1 LV lead', 'disconnect labelled X1 between AT1 and 230kV tap; reference connects tr1-j_t1x directly'),
 'n24': ('AT2 HV lead', 'disconnect labelled H1 between Bay 1 tap and AT2; reference connects j_t2h-tr2 directly'),
 'n26': ('AT2 LV lead', 'disconnect labelled X1 between AT2 and 230kV tap; reference connects tr2-j_t2x directly'),
}


def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), 'rb').read()).hexdigest()


def kinds(p):
    return {n['id']: n for n in json.load(open(os.path.join(ROOT, p)))['nodes']}


def main():
    before = {p: sha(p) for p in EXP}
    for p, h in EXP.items():
        assert h is None or before[p] == h, f'hash mismatch {p}'
    for f in [v for k, v in sorted(vars(check_count).items()) if k.startswith('check_')]:
        f()
    ref, cand = count_ged.load_graph(os.path.join(ROOT, REF)), count_ged.load_graph(os.path.join(ROOT, CAND))
    m = {c: r for c, (r, _, _) in MAP.items()}
    assert set(MAP) | set(UNMATCHED) == cand[0] and not set(MAP) & set(UNMATCHED)
    s = count_ged.score(ref, cand, m)
    ops = s.pop('_ops')
    # independent recount: relabel candidate edges into reference ids, plain set differences
    rn, re_ = ref; cn, ce = cand
    lab = {c: m.get(c, 'CAND:' + c) for c in cn}
    ce2 = {frozenset(lab[x] for x in e) for e in ce}
    ind = {'V+': len(rn - set(m.values())), 'V-': len(cn - set(m)), 'E+': len(re_ - ce2), 'E-': len(ce2 - re_)}
    ind['GED'] = sum(ind.values())
    assert all(ind[k] == s[k] for k in ind), (ind, s)
    after = {p: sha(p) for p in EXP}
    assert after == before, 'source changed during run'
    ck, rk = kinds(CAND), kinds(REF)
    with open(os.path.join(HERE, 'mapping.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['cand_id', 'cand_kind', 'ref_id', 'ref_kind', 'status', 'region', 'basis'])
        for c in sorted(cn, key=lambda x: int(x[1:])):
            if c in MAP:
                r, reg, b = MAP[c]; w.writerow([c, ck[c]['kind'], r, rk[r]['kind'], 'matched', reg, b])
            else:
                reg, b = UNMATCHED[c]; w.writerow([c, ck[c]['kind'], '', '', 'cand_only', reg, b])
    with open(os.path.join(HERE, 'edits.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['op', 'a', 'b'])
        for op in ('V+', 'V-'):
            w.writerows([op, x, ''] for x in ops[op])
        for op in ('E+', 'E-'):
            w.writerows([op, a, b] for a, b in ops[op])
    summary = {
        'scope': 'CURRENT post-revision Sonnet5 Case II candidate vs CURRENT reference; fixed drawing-object mapping; not minimum GED',
        'cost_model': count_ged.__doc__.split('\n\n')[1].strip(),
        'counter': 'cases/benchmark1/analysis/case1_table_ged_20261107/count_ged.py score() (check_count.py checks passed)',
        'candidate': {'path': CAND, 'sha256': before[CAND], 'nodes': len(cn), 'edges': len(ce),
                      'equals_revision_output': before[CAND] == before[REV], 'revision': 'r001-20261124T124334-bd202c'},
        'reference': {'path': REF, 'sha256': before[REF], 'nodes': len(rn), 'edges': len(re_)},
        'pre_revision_hash_only': {'path': PRE, 'sha256': before[PRE], 'scored': False},
        'result': s, 'independent_recount': ind,
        'edits': ops,
        'candidate_only_nodes': {c: {'kind': ck[c]['kind'], 'label': ck[c].get('label'), 'xy': [ck[c]['x'], ck[c]['y']],
                                     'region': UNMATCHED[c][0], 'note': UNMATCHED[c][1]} for c in sorted(UNMATCHED)},
        'provisional': 'n55 bypass element (one vs two devices / reference plain-edge convention) and the four H1/X1 nodes '
                       '(reference has no device between transformer and its bay tap) were not physically re-audited; '
                       'GED is exact for this mapping and reference, the physical-error reading is provisional.',
        'source_hashes_before': before, 'source_hashes_after': after, 'unchanged': after == before,
    }
    json.dump(summary, open(os.path.join(HERE, 'summary.json'), 'w'), indent=1)
    print(json.dumps({k: s[k] for k in s}, indent=None)); print('independent', ind)
    print('V-', ops['V-']); print('V+', ops['V+']); print('E+', ops['E+']); print('E-', ops['E-'])


if __name__ == '__main__':
    main()
