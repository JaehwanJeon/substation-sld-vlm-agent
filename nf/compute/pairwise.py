"""The pairwise connectivity-loss tensor: one matrix of pair probabilities per intensity.

At each intensity, for every unordered pair of distinct external lines that are
connected in the intact model, P(the two are no longer connected | IM). It is read off
the same Monte Carlo samples, and the same partition of each sample (substation.
terminal_labels), as the aggregate p_failure and the line-isolation curves, so the
three agree sample by sample: a sample splits an intact group exactly when some pair
of it is lost.

A pair (a, b) is lost in a sample when
    label[a] < 0  or  label[b] < 0  or  label[a] != label[b]
-- a line whose own node is down (label -1) is connected to nothing, so two failed
lines are lost, not "connected" by sharing the label -1. This is neither the
probability that a line is isolated from all others nor the aggregate any-pair loss.

Not applicable, and null in the file (never NaN): the diagonal, and every pair the
intact model does not connect (lines on different intact pieces, and a line alone on
its piece). Every external line of the drawing is an axis, so a line with no partner
shows as a row and column of N/A rather than disappearing. The axis order is the intact
grouping (substation.terminal_model: groups by their first id, ids sorted within).

Counting: per batch of samples, each intact group's labels are stacked (k x m) and each
line compared with the lines after it, so memory is O(k x m) per group and never
n_mc x N x N. What is kept per intensity is one integer per applicable pair.
"""
from __future__ import annotations

import numpy as np

SCHEMA = "nf.pairwise_connectivity_loss/1"
DEFINITION = ("for each unordered pair of distinct external lines connected in the intact "
              "model: P(the two are no longer connected after component failures | IM); a "
              "pair is lost when either line's own node is down or the two are on different "
              "surviving pieces. Diagonal and pairs not connected in the intact model: null "
              "(not applicable).")
UNITS = {"ice_in": "in", "wind_mph": "mph"}


def order(groups: list[tuple[str, ...]]) -> list[str]:
    """Every external line, in the intact grouping's order."""
    return [t for group in groups for t in group]


def pairs(groups: list[tuple[str, ...]]) -> list[tuple[str, str]]:
    """The applicable pairs, each once, in axis order."""
    return [(a, b) for group in groups if len(group) >= 2
            for i, a in enumerate(group) for b in group[i + 1:]]


def pair_lost(groups, labels: dict[str, np.ndarray], n: int) -> dict[tuple[str, str], np.ndarray]:
    """Per sample, whether each applicable pair is lost (the definition, spelled out)."""
    return {(a, b): (labels[a] < 0) | (labels[b] < 0) | (labels[a] != labels[b])
            for a, b in pairs(groups)}


def connected_counts(groups, labels: dict[str, np.ndarray]) -> dict[tuple[str, str], int]:
    """How many samples keep each applicable pair connected: same label, and not -1."""
    out = {}
    for group in groups:
        if len(group) < 2:
            continue
        stack = np.vstack([labels[t] for t in group])            # k x m
        for i, a in enumerate(group[:-1]):
            same = (stack[i + 1:] == stack[i]) & (stack[i] >= 0)  # (k-i-1) x m
            for b, c in zip(group[i + 1:], same.sum(axis=1)):
                out[(a, b)] = int(c)
    return out


def matrix(groups, nodes: dict, connected: list[dict], n_mc: int) -> dict:
    """The tensor from the connected counts of each intensity (in grid order)."""
    ids = order(groups)
    group_of = {t: g for g, group in enumerate(groups) for t in group}
    where = {t: i for i, t in enumerate(ids)}
    n = len(ids)
    mask = [[i != j and group_of[a] == group_of[b] for j, b in enumerate(ids)]
            for i, a in enumerate(ids)]
    tensor = []
    for counts in connected:
        m = [[None] * n for _ in range(n)]
        for (a, b), c in counts.items():
            p = (n_mc - c) / n_mc
            m[where[a]][where[b]] = m[where[b]][where[a]] = p
        tensor.append(m)
    return {"terminals": [{"id": t, "label": nodes[t].get("label", ""),
                           "voltage_kv": nodes[t].get("voltage_kv"), "intact_group": group_of[t]}
                          for t in ids],
            "baseline_pair_mask": mask, "shape": [len(connected), n, n], "p_loss": tensor}


def artifact(curve: dict, pw: dict, curve_file: str) -> dict:
    """The file kept beside a curve: the tensor, and what it was swept under."""
    return {"schema": SCHEMA, "definition": DEFINITION,
            "scenario": curve["scenario"], "deadends": curve["deadends"], "im": curve["im"],
            "unit": UNITS.get(curve["im"], ""), "label": curve["label"],
            "condition": curve["condition"], "grid": curve["grid"],
            "grid_rule": curve.get("grid_rule"), "n_mc": curve["n_mc"], "seed": curve["seed"],
            "review_stamp": curve.get("review_stamp"), "curve_file": curve_file, **pw}


def validate(d: dict) -> None:
    """Raise ValueError unless the tensor is what the definition says it is."""
    g, n, n2 = d["shape"]
    mask, t = d["baseline_pair_mask"], d["p_loss"]
    if n != n2 or len(t) != g or len(d["terminals"]) != n or len(mask) != n \
            or ("grid" in d and len(d["grid"]) != g):
        raise ValueError(f"pairwise tensor shape {d['shape']} does not match its axes or grid")
    for i in range(n):
        if mask[i][i] or len(mask[i]) != n:
            raise ValueError("the pair mask has a diagonal entry or a ragged row")
        for j in range(n):
            if mask[i][j] != mask[j][i]:
                raise ValueError("the pair mask is not symmetric")
    for k, m in enumerate(t):
        for i in range(n):
            for j in range(n):
                v = m[i][j]
                if (v is None) == mask[i][j]:
                    raise ValueError(f"point {k}: cell ({i},{j}) disagrees with the pair mask")
                if v is not None and not (0.0 <= v <= 1.0 and v == m[j][i]):
                    raise ValueError(f"point {k}: cell ({i},{j}) is not a symmetric probability")
