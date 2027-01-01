"""Joint pmf of the three terminal-pair connectivity states for Case 2 (s4, dead-ends included),
on the same samples as nf.compute.substation.curve (seed 0, 1e6 samples per point, 100 points)."""
import json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nf.compute import substation as S
from nf.link.tables import CASE_DIR

RUN = Path(__file__).resolve().parents[1] / 'runs/cpuc_sunrise_centraleast_500-230kV_figB-31'
L1, R1, R2 = 't_iv', 't_sc2', 't_sc1'

def point(arg):
    i, x = arg
    W = S._W
    p = S.probabilities(W["links"], W["tables"], W["scenario"], float(x), W["leaves"])
    rng = np.random.default_rng([W["seed"], i])
    counts = np.zeros(8, dtype=np.int64); done = 0
    while done < W["n_mc"]:
        m = min(W["chunk"], W["n_mc"] - done)
        failed = {nid: rng.random(m) < pv for nid, pv in p.items() if pv > 0}
        lab = S.terminal_labels(W["core"], W["groups"], failed, m)
        c = lambda a, b: (lab[a] >= 0) & (lab[a] == lab[b])
        f = 4 * c(L1, R1) + 2 * c(L1, R2) + c(R1, R2)      # bit order: L1-R1, L1-R2, R1-R2 (1 = connected)
        counts += np.bincount(f.astype(np.int64), minlength=8)
        done += m
    return i, counts.tolist()

if __name__ == '__main__':
    net = json.loads((RUN / 'network.json').read_text()); links = json.loads((RUN / 'links.json').read_text())
    xs = S.grid('s4', 1, 100)
    t0 = time.time()
    args = (net, links, str(CASE_DIR), 's4', S.N_MC, S.SEED, S.CHUNK, True, False)
    out = {}
    with ProcessPoolExecutor(max_workers=50, initializer=S._init_connectivity_worker, initargs=args) as pool:
        for i, c in pool.map(point, list(enumerate(xs))):
            out[i] = c
    doc = {'run': RUN.name, 'scenario': 's4', 'deadends': True, 'im': 'wind_mph', 'n_mc': S.N_MC, 'seed': S.SEED,
           'terminals': {'L1': L1, 'R1': R1, 'R2': R2},
           'state_bits': 'f = 4*C(L1,R1) + 2*C(L1,R2) + C(R1,R2), C = 1 connected, 0 disconnected',
           'grid': [float(v) for v in xs], 'counts': [out[i] for i in range(len(xs))], 'seconds': round(time.time() - t0, 1)}
    (Path(__file__).resolve().parent / 'data' / 'joint_case2_s4_p100.json').write_text(json.dumps(doc))
    print('done', doc['seconds'])
