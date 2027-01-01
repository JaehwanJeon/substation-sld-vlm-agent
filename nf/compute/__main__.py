"""Sweep a reviewed run's curves from the command line: the canvas's Compute, without the canvas.

    python -m nf.compute runs/<run> --scenario s2 s3 s4 s5 [--towers out] [--points 100 | --refine 4]

The run must have been linked and submitted on the canvas, and be unchanged since; a
comparison run (no tools) is refused, as it is there. Each curve is written beside the
run as curve_<scenario>_connectivity.json (..._bare.json with --towers out): the file the
figure scripts read. --points 100 sweeps what the canvas's Compute sweeps instead: 100
evenly spaced points over the scenario's span, into ..._connectivity_p100[_bare].json,
the file the canvas shows (nf.compute.sweep).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from nf.link.tables import CASE_DIR
from nf.runs import Refused
from nf.scenarios import SCENARIOS

from .substation import N_MC
from .sweep import curve_path, sweep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nf.compute",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("run", type=Path, help="the run folder, e.g. runs/<run>")
    ap.add_argument("--scenario", nargs="+", default=["s4"], choices=sorted(SCENARIOS),
                    help="one or more scenarios (default: s4)")
    ap.add_argument("--towers", choices=("in", "out"), default="in",
                    help="out: the boundary dead-end towers are read as never failing")
    ap.add_argument("--refine", type=int, default=1,
                    help="grid density over the same span, 1..8 (default: 1)")
    ap.add_argument("--points", type=int, default=None,
                    help="sweep N evenly spaced points over the scenario's span instead of its "
                         "grid, as the canvas does with 100 (not with --refine)")
    ap.add_argument("--n-mc", type=int, default=N_MC,
                    help=f"samples per intensity point (default: {N_MC:,})")
    ap.add_argument("--case", type=Path, default=CASE_DIR,
                    help="the folder holding the two tables (default: data/component_fragility)")
    args = ap.parse_args(argv)
    if args.points is not None and args.refine != 1:
        ap.error("--points and --refine are two different grids: give one")
    if not (args.run / "network.json").is_file():
        ap.error(f"{args.run} is not a run folder: it has no network.json")

    deadends = args.towers == "in"
    for scenario in args.scenario:
        def progress(done, total, scenario=scenario):
            print(f"\r{scenario}: {done}/{total} points", end="", flush=True)
        try:
            out = sweep(args.run, args.case, scenario, n_mc=args.n_mc, deadends=deadends,
                        refine=args.refine, progress=progress, points=args.points)
        except (Refused, ValueError) as e:
            print(f"\n{scenario}: {e}", file=sys.stderr)
            return 1
        print(f"\r{scenario}: {len(out['grid'])} points x {out['n_mc']:,} samples in "
              f"{out['seconds']}s -> {curve_path(args.run, scenario, deadends, args.points)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
