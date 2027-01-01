#!/usr/bin/env python3
"""Hand-made checks of count_ged.score.   python3 check_count.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from count_ged import score  # noqa: E402


def g(nodes, edges):
    return set(nodes), {frozenset(e) for e in edges}


def raises(f):
    try:
        f()
    except AssertionError:
        return True
    return False


def check_identity():
    r = g('abc', ['ab', 'bc'])
    assert score(r, r, {x: x for x in 'abc'})['GED'] == 0


def check_missing_degree2_node():
    # reference a-x-b, candidate bypasses x: insert x, insert a-x and x-b, delete the bypass a-b
    s = score(g('axb', ['ax', 'xb']), g('ab', ['ab']), {'a': 'a', 'b': 'b'})
    assert (s['V+'], s['V-'], s['E+'], s['E-'], s['GED']) == (1, 0, 2, 1, 4), s
    assert s['E+_at_inserted_node'] == 2 and s['E-_between_matched'] == 1


def check_extra_node():
    s = score(g('ab', ['ab']), g('abz', ['ab', 'az', 'bz']), {'a': 'a', 'b': 'b'})
    assert (s['V+'], s['V-'], s['E+'], s['E-'], s['GED']) == (0, 1, 0, 2, 3), s


def check_swapped_taps():
    # labelled j1, j2 fixed; terminals fixed by position: both attachments wrong
    r = g(['j1', 'j2', 't1', 't2'], [('j1', 't1'), ('j2', 't2'), ('j1', 'j2')])
    c = g(['J1', 'J2', 'T1', 'T2'], [('J1', 'T2'), ('J2', 'T1'), ('J1', 'J2')])
    s = score(r, c, {'J1': 'j1', 'J2': 'j2', 'T1': 't1', 'T2': 't2'})
    assert (s['E+'], s['E-'], s['GED']) == (2, 2, 4), s


def check_kind_and_ids_free():
    # renamed ids cost nothing; the score sees only the mapping
    r = g('ab', ['ab'])
    assert score(r, g('xy', ['xy']), {'x': 'a', 'y': 'b'})['GED'] == 0


def check_rejects_non_injective():
    r = g('ab', ['ab'])
    assert raises(lambda: score(r, g('xy', ['xy']), {'x': 'a', 'y': 'a'}))


def check_rejects_unknown_node():
    r = g('ab', ['ab'])
    assert raises(lambda: score(r, g('xy', ['xy']), {'x': 'a', 'q': 'b'}))


if __name__ == '__main__':
    checks = [v for k, v in sorted(globals().items()) if k.startswith('check_')]
    for c in checks:
        c()
        print('ok   ', c.__name__)
    print(f'{len(checks)}/{len(checks)} passed')
