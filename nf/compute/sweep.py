"""A run's curves: swept from its signed network and linking, and kept beside it.

The canvas's Compute button and `python -m nf.compute` both come here, so a curve is
computed under the same conditions and saved under the same name either way.

A curve computed from an unreviewed drawing looks exactly like one computed from a
reviewed one, so the review is a precondition rather than a suggestion: the run must
have been submitted (nf.review.record), and be unchanged since. The curve keeps the
stamp it was swept under (review_stamp), so a curve that outlived a later change to
the network or its linking says so when it is read back (stale).

Two grids, two files. The canvas sweeps a fixed number of intensity points (POINTS)
over each scenario's span, into curve_<scenario>_connectivity_p<N>[_bare].json; the
scenario's own grid (scenarios.py, refined or not) keeps the file it always had,
curve_<scenario>_connectivity[_bare].json -- the one the figure scripts read. Neither
overwrites the other, so a curve swept before the canvas moved to 100 points stays as
it was.

The canvas's sweep also keeps the pairwise tensor (nf.compute.pairwise) of the same
samples, in a companion file named from its curve's:
pairwise_<scenario>_connectivity_p<N>[_bare].json. It names its curve and carries the
same review stamp, seed, sample count and grid. A curve swept before the tensor was
kept has no companion, and none is made up for it: the page says there is none until
Compute is run again. Both files are written only once the sweep is complete and the
tensor has passed its checks, each whole or not at all.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from nf.review import record
from nf.runs import writable
from nf.scenarios import SCENARIOS

from . import pairwise as pw, substation

POINTS = 100        # the canvas's intensity points per scenario, ends included


def curve_path(run: Path, scenario: str, deadends: bool = True,
               points: int | None = None) -> Path:
    """curve_<scenario>_connectivity[_p<points>].json, or ..._bare.json when the boundary
    towers are read as never failing (deadends=False)."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r} — have {sorted(SCENARIOS)}")
    return run / (f"curve_{scenario}_connectivity{f'_p{int(points)}' if points else ''}"
                  f"{'' if deadends else '_bare'}.json")


def pairwise_path(run: Path, scenario: str, deadends: bool = True, points: int = POINTS) -> Path:
    """The tensor beside curve_path(run, scenario, deadends, points)."""
    return run / ("pairwise_" + curve_path(run, scenario, deadends, points).name[len("curve_"):])


def _write(f: Path, data: dict) -> None:
    """Whole or not at all: a reader never sees half a file."""
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def sweep(run: Path, case_dir: Path, scenario: str = "s4", n_mc: int | None = None,
          deadends: bool = True, refine: int = 1, progress=None,
          points: int | None = None) -> dict:
    """substation.curve() on the run's signed network and linking, written to curve_path()
    with the stamp it was swept under."""
    writable(run)
    substation.grid(scenario, refine, points)      # an unusable grid is refused before anything
    stamp = record.signed(run)
    net = json.loads((run / "network.json").read_text(encoding="utf-8"))
    links = json.loads((run / "links.json").read_text(encoding="utf-8"))
    out = substation.curve(net, links, case_dir, scenario, n_mc=n_mc or substation.N_MC,
                           deadends=deadends, refine=refine, progress=progress, points=points,
                           pairwise=points is not None)
    out["review_stamp"] = stamp
    f = curve_path(run, scenario, deadends, points)
    tensor = out.pop("pairwise", None)
    if tensor is not None:
        companion = pairwise_path(run, scenario, deadends, points)
        doc = pw.artifact(out, tensor, f.name)
        pw.validate(doc)                      # raises: nothing is written
        out["pairwise_file"] = companion.name
        _write(companion, doc)
    _write(f, out)
    if tensor is not None:       # each pair's lognormal fit; a failure is recorded, not raised
        from . import pairfit
        out = {**out, "pairfit": pairfit.after_compute(run, companion)}
    return out


def legacy(run: Path, scenario: str, deadends: bool = True) -> dict | None:
    """The curve on the scenario's own grid, named and sized but not read as the canvas's:
    {file, points}, or None."""
    if scenario not in SCENARIOS:
        return None
    f = curve_path(run, scenario, deadends)
    if not f.exists():
        return None
    try:
        n = len(json.loads(f.read_text(encoding="utf-8")).get("grid", []))
    except (json.JSONDecodeError, AttributeError):
        n = None
    return {"file": f.name, "points": n}


def describe(net: dict, found: list[dict]) -> list[dict]:
    """link.blockers() entries with the element as drawn: label, kind, voltage, position."""
    nodes = {n["id"]: n for n in net.get("nodes", [])}
    return [{**b, **{k: (nodes.get(b["id"]) or {}).get(k) for k in ("label", "kind", "voltage_kv", "x", "y")}}
            for b in found]


def assessment(run: Path, case_dir: Path, deadends: bool = True) -> dict:
    """What would stop a sweep of this run now, for this reading (towers in or out), read
    only. The elements are exactly the ones the sweep evaluates (substation.terminal_model)
    that have no usable row (link.blockers), so the list is the one Compute refuses with.

    state: ready           nothing blocks it (count 0)
           blocked         `blockers` lists what does
           not_linked      the run has no linking yet (count None, not 0)
           topology_error  the drawing gives the sweep nothing to evaluate (count None)
           no_network      no network.json (count None)
    """
    from nf.link import link as linker
    from nf.link.tables import Tables
    base = {"deadends": deadends, "count": None, "required": None, "blockers": []}
    f = run / "network.json"
    if not f.is_file():
        return {**base, "state": "no_network", "detail": "this run has no network yet"}
    net = json.loads(f.read_text(encoding="utf-8"))
    links = linker.read(run / linker.LINKS_NAME)
    if links is None:
        return {**base, "state": "not_linked", "detail": "this run has not been linked yet — run Link"}
    try:
        _, _, leaves = substation.terminal_model(net, deadends)
    except ValueError as e:
        return {**base, "state": "topology_error", "detail": str(e)}
    found = describe(net, linker.blockers(links, Tables(case_dir), leaves))
    return {**base, "state": "blocked" if found else "ready", "count": len(found),
            "required": len(leaves), "blockers": found}


def load(run: Path, scenario: str = "s4", deadends: bool = True,
         points: int | None = None) -> dict | None:
    """The curve last swept for this scenario, reading and grid, or None.

    stale: the network or its linking is no longer what the curve was swept from (a
    curve with no stamp is from before stamps were kept, and cannot be vouched for), or
    the review it was swept under has been withdrawn (record.revoke)."""
    if scenario not in SCENARIOS:
        return None
    f = curve_path(run, scenario, deadends, points)
    if not f.exists():
        return None
    out = json.loads(f.read_text(encoding="utf-8"))
    out["stale"] = (out.get("review_stamp") != record.stamp(run)
                    or not record.review(run)["submitted"])    # withdrawn: not vouched for
    return out


def load_pairwise(run: Path, scenario: str = "s4", deadends: bool = True,
                  points: int = POINTS) -> dict | None:
    """The tensor last swept for this scenario and reading, or None.

    stale: as for the curve. matches_curve: the curve beside it is the one it was swept
    with (same file named, stamp, seed, samples and grid)."""
    if scenario not in SCENARIOS:
        return None
    f = pairwise_path(run, scenario, deadends, points)
    if not f.exists():
        return None
    out = json.loads(f.read_text(encoding="utf-8"))
    cf = run / out.get("curve_file", "")
    curve = json.loads(cf.read_text(encoding="utf-8")) if cf.is_file() else {}
    out["stale"] = (out.get("review_stamp") != record.stamp(run)
                    or not record.review(run)["submitted"])    # withdrawn: not vouched for
    out["matches_curve"] = all(curve.get(k) == out.get(k)
                               for k in ("review_stamp", "seed", "n_mc", "grid"))
    return out
