"""Substation fragility from an expert-reviewed single-line graph.

curve() evaluates direction-independent topological limit states. Each Monte Carlo
sample is reduced to the partition of the external lines into the pieces that still
connect them (terminal_labels), and every limit state is a reading of that partition
(line_states), so all of them come from the same samples:
  - per line: a line is lost when it is connected to none of the other lines of its
    intact group; at least one line lost; at least half of the lines lost; all lines
    lost; lines still connected;
  - p_failure: any pair of lines connected in the intact graph is separated;
  - with pairwise=True, the same samples also give, for every pair of lines connected
    in the intact graph, P(that pair is separated) (nf.compute.pairwise).
External lines are the `terminal` nodes. Boundary tower attributes are included when
deadends=True.
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor
from collections import deque

import networkx as nx
import numpy as np

from nf.link.link import probabilities
from nf.link.tables import Tables
from nf.scenarios import SCENARIOS

from . import pairwise as pw

N_MC = 1_000_000          # samples per intensity point
CHUNK = 100_000           # how many are held in memory at once
SEED = 0


def graph_of(net: dict) -> tuple[nx.Graph, list[str], list[str]]:
    """The VLM's network.json as a graph, with its terminals and junctions named.

    Roles come from `kind`, which is also what the tables are keyed on, so the two
    layers cannot drift apart: a junction is transparent here and non-failable there
    because it is the same word in both places.
    """
    g = nx.Graph()
    for n in net["nodes"]:
        g.add_node(n["id"], kind=n["kind"], label=n.get("label", ""),
                   voltage_kv=n.get("voltage_kv"))
    for e in net["edges"]:
        g.add_edge(e["a"], e["b"])
    terminals = [n for n, a in g.nodes(data=True) if a["kind"] == "terminal"]
    junctions = [n for n, a in g.nodes(data=True) if a["kind"] == "junction"]
    return g, terminals, junctions


# The intensity points are independent, so they are one process each: the batch
# reachability search is Python-level work that the GIL serializes. Each worker builds
# the pruned graph once.
_W: dict = {}


def terminal_model(net: dict, deadends: bool = True):
    """Return the intact terminal partition and components relevant to its loss.

    Prune non-terminal dangling branches, which cannot join two external lines.
    An intact component containing only one terminal contributes no terminal pair.
    """
    g, terminal_ids, _ = graph_of(net)
    terminals = set(terminal_ids)
    if len(terminals) < 2:
        raise ValueError("at least two external line terminals are required")

    core = g.copy()
    pending = deque(n for n in core if n not in terminals and core.degree(n) <= 1)
    while pending:
        n = pending.popleft()
        if n not in core or n in terminals or core.degree(n) > 1:
            continue
        neighbors = list(core.neighbors(n))
        core.remove_node(n)
        pending.extend(neighbors)

    components = list(nx.connected_components(core))
    groups = sorted((tuple(sorted(terminals & comp)) for comp in components
                     if terminals & comp), key=lambda group: group[0])
    paired = [group for group in groups if len(group) >= 2]
    if not paired:
        raise ValueError("the intact drawing contains no connected pair of external lines")

    relevant = set().union(*(comp for comp in components if len(comp & terminals) >= 2))
    core = core.subgraph(relevant).copy()
    leaves = sorted(n for n, a in core.nodes(data=True)
                    if a["kind"] != "junction" and (deadends or n not in terminals))
    return core, groups, leaves


def paired_lines(groups: list[tuple[str, ...]]) -> list[str]:
    """The external lines whose loss is defined: those with another line to lose."""
    return [t for group in groups if len(group) >= 2 for t in group]


def _reach(adjacency: dict, root: str, start: np.ndarray,
           failed: dict[str, np.ndarray], n: int) -> dict[str, np.ndarray]:
    """Where `root` still reaches each node, for the samples marked in `start`.

    Reachability is propagated for the whole batch at once: a node is reached in a
    sample when a reached neighbour leads to it and the node itself is up."""
    reached = {node: np.zeros(n, dtype=bool) for node in adjacency}
    reached[root] = start.copy()
    queue = deque([root]) if start.any() else deque()
    queued = set(queue)
    while queue:
        u = queue.popleft()
        queued.remove(u)
        for v in adjacency[u]:
            candidate = reached[u] if v not in failed else reached[u] & ~failed[v]
            new = candidate & ~reached[v]
            if new.any():
                reached[v] |= new
                if v not in queued:
                    queue.append(v)
                    queued.add(v)
    return reached


def terminal_labels(core: nx.Graph, groups: list[tuple[str, ...]],
                    failed: dict[str, np.ndarray], n: int) -> dict[str, np.ndarray]:
    """Which surviving piece of the network each external line is on, per sample.

    Two lines carry the same label in a sample exactly when they are still connected
    there; -1 marks a line whose own node (its dead-end tower) is down. Lines are
    visited in order and each searches only the samples where no earlier line of its
    group has reached it, so a sample with nothing broken costs one search, not one
    per line. Lines alone in their intact group are not in `core` and get no label.
    """
    adjacency = {node: tuple(core.neighbors(node)) for node in core}
    labels = {}
    label = 0
    for group in groups:
        if len(group) < 2:
            continue
        for terminal in group:
            labels[terminal] = np.full(n, -1, dtype=np.int32)
        for terminal in group:
            up = ~failed[terminal] if terminal in failed else np.ones(n, dtype=bool)
            start = up & (labels[terminal] < 0)
            if start.any():
                reached = _reach(adjacency, terminal, start, failed, n)
                for other in group:
                    labels[other][reached[other] & (labels[other] < 0)] = label
            label += 1
    return labels


def line_states(groups: list[tuple[str, ...]], labels: dict[str, np.ndarray],
                n: int) -> dict:
    """Every limit state of curve(), read off one partition (terminal_labels).

    lost[t]  line t is connected to none of the other lines of its intact group
    split    some pair of lines connected in the intact graph is separated
    """
    lost = {}
    split = np.zeros(n, dtype=bool)
    for group in groups:
        if len(group) < 2:
            continue
        for terminal in group:
            together = np.zeros(n, dtype=bool)
            for other in group:
                if other != terminal:
                    together |= labels[other] == labels[terminal]
            lost[terminal] = (labels[terminal] < 0) | ~together
        ref = labels[group[0]]
        split |= ref < 0
        for other in group[1:]:
            split |= labels[other] != ref
    return {"lost": lost, "split": split}


def terminal_disconnect(core: nx.Graph, groups: list[tuple[str, ...]],
                        failed: dict[str, np.ndarray], n: int) -> np.ndarray:
    """True for realizations that split any intact external-line group."""
    return line_states(groups, terminal_labels(core, groups, failed, n), n)["split"]


def _init_connectivity_worker(net, links, case_dir, scenario, n_mc, seed, chunk, deadends,
                              pairwise=False):
    core, groups, leaves = terminal_model(net, deadends)
    _W.update(core=core, groups=groups, leaves=leaves, lines=paired_lines(groups),
              links=links, tables=Tables(case_dir), scenario=scenario, n_mc=n_mc,
              seed=seed, chunk=chunk, pairwise=pairwise)


def _connectivity_point(arg):
    """One intensity: sample, partition, tally every limit state off the same samples."""
    i, x = arg
    p = probabilities(_W["links"], _W["tables"], _W["scenario"], float(x), _W["leaves"])
    rng = np.random.default_rng([_W["seed"], i])
    lines, n_mc = _W["lines"], _W["n_mc"]
    hits = {t: 0 for t in lines}
    together = dict.fromkeys(pw.pairs(_W["groups"]), 0) if _W["pairwise"] else None
    n_split = n_any = n_half = n_all = n_lost = done = 0
    while done < n_mc:
        m = min(_W["chunk"], n_mc - done)
        failed = {nid: rng.random(m) < pv for nid, pv in p.items() if pv > 0}
        labels = terminal_labels(_W["core"], _W["groups"], failed, m)
        states = line_states(_W["groups"], labels, m)
        if together is not None:            # the same samples, read pair by pair
            for k, c in pw.connected_counts(_W["groups"], labels).items():
                together[k] += c
        down = np.vstack([states["lost"][t] for t in lines])
        for j, t in enumerate(lines):
            hits[t] += int(down[j].sum())
        n_split += int(states["split"].sum())
        n_any += int(down.any(axis=0).sum())
        # at least half of the lines whose loss is defined: 9 of 18, 2 of 3
        n_half += int((2 * down.sum(axis=0) >= len(lines)).sum())
        n_all += int(down.all(axis=0).sum())
        n_lost += int(down.sum())
        done += m
    return i, {"split": n_split / n_mc, "lost": {t: hits[t] / n_mc for t in lines},
               "any": n_any / n_mc, "half": n_half / n_mc, "all": n_all / n_mc,
               "connected": len(lines) - n_lost / n_mc, "together": together}


def grid(scenario: str, refine: int = 1, points: int | None = None) -> np.ndarray:
    """The intensity points a sweep evaluates, over the scenario's own span.

    points=None: the scenario's grid (31 points, scenarios.py), each interval split into
    `refine` (1..8). points=N: N evenly spaced points from the scenario's first to its
    last, both included -- the canvas sweeps 100. The two are different grids, so they
    are not combined."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r} — have {sorted(SCENARIOS)}")
    base = SCENARIOS[scenario]["grid"]
    if points is not None:
        if int(refine) != 1:
            raise ValueError("give a number of points or a refine factor, not both")
        if not 2 <= int(points) <= 1000:
            raise ValueError(f"points must be 2..1000, got {points!r}")
        g = np.round(np.linspace(float(base[0]), float(base[-1]), int(points)), 6)
        if len(set(g.tolist())) != len(g):
            raise ValueError(f"{points} points do not stay distinct over {scenario}'s span")
        return g
    if not 1 <= int(refine) <= 8:
        raise ValueError(f"refine must be 1..8, got {refine!r}")
    if int(refine) == 1:
        return base
    return np.round(np.linspace(base[0], base[-1], (len(base) - 1) * int(refine) + 1), 3)


def grid_rule(scenario: str, refine: int = 1, points: int | None = None) -> dict:
    """How a curve's grid was made, written with it so a reader can tell the two apart."""
    g = grid(scenario, refine, points)
    if points is not None:
        return {"kind": "fixed_points", "points": len(g), "from": float(g[0]), "to": float(g[-1]),
                "spacing": "linear, both ends included"}
    return {"kind": "scenario_grid", "refine": int(refine), "points": len(g)}


def curve(net: dict, links: dict, case_dir, scenario: str,
          n_mc: int = N_MC, seed: int = SEED, chunk: int = CHUNK,
          workers: int | None = None, progress=None, deadends: bool = True,
          refine: int = 1, points: int | None = None, pairwise: bool = False) -> dict:
    """Loss of connectivity between external lines, per line and for the substation.

    The intact graph defines the reference partition. Each MC sample removes failed
    components, including both boundary tower attributes when deadends=True.
    No direction or electrical power-flow assumption enters these topological events.

    p_failure is P(any intact-connected pair of lines becomes disconnected).
    line_isolation holds the per-line readings of the same samples: P(line lost) for
    each line, P(at least one lost), P(at least half lost), P(all lost) and the
    expected number of lines still connected, where a line is lost when it reaches
    none of the other lines of its intact group. "Half" counts every line whose loss
    is defined, so 9 of 18 lines, or 2 of 3, already reach it.

    pairwise=True adds "pairwise": the tensor of nf.compute.pairwise, counted on the
    same samples; the other outputs are the same with or without it.
    """
    xs = grid(scenario, refine, points)      # refuses an unknown scenario, refine or count
    sc = {**SCENARIOS[scenario], "grid": xs}
    if n_mc < 1 or chunk < 1:
        raise ValueError("n_mc and chunk must be positive")

    _, groups, leaves = terminal_model(net, deadends)
    # every hole among the components the sweep needs, named before it starts
    probabilities(links, Tables(case_dir), scenario, float(sc["grid"][0]), leaves)
    t0 = time.time()
    at = list(enumerate(sc["grid"]))
    workers = workers or min(len(at), 4, (os.cpu_count() or 4))
    args = (net, links, str(case_dir), scenario, n_mc, seed, chunk, deadends, pairwise)
    results = {}
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_connectivity_worker,
                             initargs=args) as pool:
        for done, out in enumerate(pool.map(_connectivity_point, at), start=1):
            results[out[0]] = out[1]
            if progress:
                progress(done, len(at))

    pts = [results[i] for i in range(len(at))]
    nodes = {n["id"]: n for n in net["nodes"]}
    lines = paired_lines(groups)
    return {
        "limit_state": "loss_of_intact_terminal_connectivity",
        "scenario": scenario, "deadends": deadends, "im": sc["im"],
        "label": sc["label"], "condition": sc["condition"],
        "grid": [float(v) for v in sc["grid"]],
        **({"grid_rule": grid_rule(scenario, refine, points)} if points is not None else {}),
        "n_mc": n_mc, "seed": seed,
        "n_terminals": sum(map(len, groups)),
        "n_baseline_pairs": sum(len(group) * (len(group) - 1) // 2 for group in groups),
        "baseline_terminal_groups": [list(group) for group in groups],
        "p_failure": [pt["split"] for pt in pts],
        "line_isolation": {
            "definition": "a line is lost when it is connected to none of the other "
                          "lines of its intact group",
            "lines": [{"id": t, "label": nodes[t].get("label", ""),
                       "voltage_kv": nodes[t].get("voltage_kv")} for t in lines],
            "p_lost": {t: [pt["lost"][t] for pt in pts] for t in lines},
            "p_any_lost": [pt["any"] for pt in pts],
            "half_definition": f"at least half of the {len(lines)} lines are lost "
                               f"(lost lines x 2 >= {len(lines)})",
            "p_half_lost": [pt["half"] for pt in pts],
            "p_all_lost": [pt["all"] for pt in pts],
            "expected_connected": [pt["connected"] for pt in pts],
        },
        "seconds": round(time.time() - t0, 1),
        **({"pairwise": pw.matrix(groups, nodes, [pt["together"] for pt in pts], n_mc)}
           if pairwise else {}),
    }
