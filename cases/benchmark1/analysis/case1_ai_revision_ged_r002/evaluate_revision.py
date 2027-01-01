"""Evaluate saved Case I revision against the existing manuscript reference.

Run on Yonsei from the project root with python3 -B. Reuses the existing
Case I correspondence/count convention without changing its earlier outputs.
"""
from pathlib import Path
import csv
import hashlib
import json
import socket
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PREVIOUS = ROOT / 'cases/benchmark1/analysis/case1_table_ged_20261107'
sys.path.insert(0, str(PREVIOUS))
import build_mapping as mapping
import count_ged as counter
import check_count as checks

RUN = ROOT / 'runs/factorial_benchmark1_opus5_tools_grid_20261105'
REVISION = RUN / 'revisions/r002-20261108T164515-9e3e2a'
REFERENCE = ROOT / mapping.REF


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assert ROOT == Path.cwd().resolve(), 'Run from the server project root.'
    assert not (HERE / 'summary.json').exists(), 'Preserve the existing evaluation.'
    inputs = [REFERENCE, REVISION / 'pre/network.json', REVISION / 'network.json',
              REVISION / 'revision.json', RUN / 'network.json',
              PREVIOUS / 'mapping/opus_tools.csv', PREVIOUS / 'source_hashes_before.sha256',
              PREVIOUS / 'out/summary.json', PREVIOUS / 'build_mapping.py',
              PREVIOUS / 'count_ged.py', PREVIOUS / 'check_count.py']
    hashes = {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    tests = [v for k, v in sorted(vars(checks).items()) if k.startswith('check_')]
    for test in tests:
        test()
    record = json.loads((REVISION / 'revision.json').read_text())
    assert record['status'] == 'applied' and record['outcome'] == 'submitted'
    assert digest(REVISION / 'pre/network.json') == record['parent']['network']
    assert digest(REVISION / 'network.json') == record['applied'] == digest(RUN / 'network.json')
    old = json.loads((PREVIOUS / 'out/summary.json').read_text())
    assert digest(REFERENCE) == old['reference']['sha256']
    assert digest(REVISION / 'pre/network.json') == old['cells']['opus_tools']['network_sha256']
    reference = counter.load_graph(str(REFERENCE))
    before = counter.load_graph(str(REVISION / 'pre/network.json'))
    after = counter.load_graph(str(REVISION / 'network.json'))
    m_before = counter.load_mapping(str(PREVIOUS / 'mapping/opus_tools.csv'), before[0], reference[0])
    before_score = counter.score(reference, before, m_before)
    assert before_score['GED'] == old['cells']['opus_tools']['GED']
    mapping.CELLS['opus_tools'] = str(REVISION.relative_to(ROOT / 'runs'))
    rn, cn, _, _, m_after, why = mapping.build('opus_tools')
    assert all(m_after.get(c) == r for c, r in m_before.items()), 'Prior correspondence changed.'
    after_score = counter.score(reference, after, m_after)
    # Independently verify an explicit isomorphism witness, not just equal counts.
    assert set(m_after) == after[0] and set(m_after.values()) == reference[0]
    assert {frozenset(m_after[v] for v in e) for e in after[1]} == reference[1]
    assert after_score['GED'] == 0
    with (HERE / 'mapping_after.csv').open('x', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['candidate_id', 'reference_id', 'basis', 'reason'])
        for candidate, ref in sorted(m_after.items()):
            writer.writerow([candidate, ref, *why[candidate]])
    for stage, score in [('before', before_score), ('after', after_score)]:
        ops = score.pop('_ops')
        with (HERE / f'{stage}_edits.csv').open('x', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['operation', 'a', 'b'])
            for op, entries in ops.items():
                for entry in entries:
                    writer.writerow([op, entry, ''] if op.startswith('V') else [op, *entry])
    assert hashes == {str(p.relative_to(ROOT)): digest(p) for p in inputs}
    summary = {
        'host': socket.gethostname(), 'project_root': str(ROOT),
        'revision': record['id'], 'request': record['request'], 'model': record['model'],
        'reference': {'path': str(REFERENCE.relative_to(ROOT)), 'sha256': digest(REFERENCE),
                      'nodes': len(reference[0]), 'edges': len(reference[1])},
        'method': 'Existing Case I physical-object correspondence; independent unit node/edge insertion/deletion costs; no attribute costs or contractions.',
        'before': {'path': str((REVISION / 'pre/network.json').relative_to(ROOT)),
                   'nodes': len(before[0]), 'edges': len(before[1]), **before_score},
        'after': {'path': str((REVISION / 'network.json').relative_to(ROOT)),
                  'nodes': len(after[0]), 'edges': len(after[1]), **after_score},
        'after_exact_zero_verified_by_bijection_and_edge_set': True,
        'before_interpretation': 'Reproduces the existing table correspondence-based edit count; not an unrestricted minimum-search certificate.',
        'tests_passed': len(tests), 'input_sha256': hashes, 'inputs_unchanged': True,
    }
    with (HERE / 'summary.json').open('x') as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
