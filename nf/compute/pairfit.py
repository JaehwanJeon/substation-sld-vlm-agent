"""A lognormal fragility function for each pair of the connectivity-loss tensor.

    P_loss(IM) = Phi(ln(IM / lambda) / beta)        (nf.scenarios.fragility_model)

lambda: the median, in the scenario's IM unit; beta: the logarithmic standard deviation.
Fitted by nonlinear least squares (scipy curve_fit, two parameters, lambda > 0, beta > 0,
no floor or ceiling parameter) to the Monte Carlo points of each unordered pair, as
they are -- nothing is smoothed -- and mirrored. The diagonal and pairs the intact
model does not connect are null, as in the tensor.

The solver's outcome and the fit's quality are kept apart. A fit is ACCEPTED for display
as a fragility function only when the points carry a transition and one lognormal follows
them; otherwise its numbers are kept with the reason, and the page shows the points
alone. These are conservative display rules, not statistical tests:

  invalid                 the grid or the points cannot be fitted: not 1-D and the same
                          length, an IM that is not finite and positive, a P_loss that
                          is NaN or outside [0, 1]
  degenerate              all points equal (all 0, all 1, or constant): nothing to fit
  insufficient_variation  max - min < FLAT_RANGE within the sampled IM range: too little
                          variation there for this display threshold. Not a claim that
                          P_loss does not depend on the hazard, or that it is noise; the
                          range is kept.
  failed                  the solver did not converge from any start
  sharp_transition        beta < BETA_MIN: a transition sharper than the display accepts
                          (a conservative flag, not an established ill-conditioning test)
  poor                    RMSE > RMSE_MAX or max |error| > MAXERR_MAX
  accepted                otherwise, flagged
    limited_range         the points do not span COVER_LO..COVER_HI: the tails are not observed
    median_outside_range  lambda lies outside the grid: an extrapolation

The fits are kept beside the tensor as pairfit_<scenario>_connectivity_p<N>[_bare].json,
naming the tensor and curve they were fitted to by sha256, so a fit is never read
against other numbers than its own. Compute fits right after the tensor is written; a
fit that fails is recorded as such and costs the sweep nothing. Saved tensors are fitted
once, without any Monte Carlo, by `backfill` (the command below).

    python -m nf.compute.pairfit runs/<run> [--scenario s2 ...] [--towers in|out] [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.optimize import curve_fit

from nf.scenarios import fragility_model

SCHEMA = "nf.pairwise_fit/1"
FLAT_RANGE = 0.05
RMSE_MAX = 0.03
MAXERR_MAX = 0.10
BETA_MIN = 0.005
COVER_LO, COVER_HI = 0.10, 0.90
MODEL = "P_loss(IM) = Phi(ln(IM / lambda) / beta)"


def _empty(y_min=None, y_max=None, status="invalid", solver=None):
    return {"lambda": None, "beta": None, "rmse": None, "max_abs_err": None, "y_min": y_min,
            "y_max": y_max, "dynamic_range": None if y_min is None else y_max - y_min,
            "status": status, "accepted": False, "flags": [], "solver": solver}


def fit_pair(x, y) -> dict:
    """The fit of one pair's points (x: the grid, y: its P_loss at each point)."""
    try:
        x = np.asarray(x, dtype=float)
        y = np.asarray([np.nan if v is None else v for v in y], dtype=float)
    except (TypeError, ValueError):
        return _empty()
    if (x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or len(x) < 3
            or not np.all(np.isfinite(x)) or np.any(x <= 0)          # ln(IM / lambda) needs IM > 0
            or not np.all(np.isfinite(y)) or np.any((y < 0) | (y > 1))):
        return _empty()
    lo, hi = float(y.min()), float(y.max())
    if np.allclose(y, y[0]) or hi <= 1e-9 or lo >= 1 - 1e-9:
        return _empty(lo, hi, "degenerate")
    if hi - lo < FLAT_RANGE:
        return _empty(lo, hi, "insufficient_variation")
    order = np.argsort(x)
    xs, ys = x[order], y[order]
    cross = np.nonzero(np.diff(np.sign(ys - 0.5)))[0]
    lam0 = [float(xs[cross[0]])] if len(cross) else []
    lam0 += [float(xs[np.argmin(np.abs(ys - 0.5))]), float(np.median(xs))]
    best = None
    for lam in lam0:
        for beta in (0.05, 0.2, 0.5):
            try:
                p, _ = curve_fit(fragility_model, x, y, p0=[lam, beta],
                                 bounds=([1e-8, 1e-8], [np.inf, np.inf]), maxfev=20000)
            except Exception:
                continue
            sse = float(np.sum((fragility_model(x, *p) - y) ** 2))
            if best is None or sse < best[0]:
                best = (sse, p)
    if best is None:
        return _empty(lo, hi, "failed", "failed")
    lam, beta = float(best[1][0]), float(best[1][1])
    err = fragility_model(x, lam, beta) - y
    out = {**_empty(lo, hi, "accepted", "converged"), "lambda": lam, "beta": beta,
           "rmse": float(np.sqrt(np.mean(err ** 2))), "max_abs_err": float(np.max(np.abs(err)))}
    if lo > COVER_LO or hi < COVER_HI:
        out["flags"].append("limited_range")
    if not x.min() <= lam <= x.max():
        out["flags"].append("median_outside_range")
    if beta < BETA_MIN:
        out["status"] = "sharp_transition"
    elif out["rmse"] > RMSE_MAX or out["max_abs_err"] > MAXERR_MAX:
        out["status"] = "poor"
    out["accepted"] = out["status"] == "accepted"
    return out


def fit_tensor(doc: dict) -> dict:
    """Every applicable pair of a pairwise tensor (nf.compute.pairwise), fitted once."""
    grid = doc["grid"]
    mask, t = doc["baseline_pair_mask"], doc["p_loss"]
    n = len(mask)
    fits = [[None] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if mask[i][j]:
                fits[i][j] = fits[j][i] = fit_pair(grid, [t[k][i][j] for k in range(len(grid))])
    flat = [fits[i][j] for i in range(n) for j in range(i + 1, n) if fits[i][j]]
    by = {}
    for f in flat:
        by[f["status"]] = by.get(f["status"], 0) + 1
    return {"schema": SCHEMA,
            "method": {"model": MODEL + " (nf.scenarios.fragility_model)",
                       "solver": "scipy.optimize.curve_fit, least squares, bounds lambda > 0, beta > 0",
                       "thresholds": {"flat_range": FLAT_RANGE, "rmse_max": RMSE_MAX,
                                      "maxerr_max": MAXERR_MAX, "beta_min": BETA_MIN,
                                      "cover": [COVER_LO, COVER_HI]},
                       "note": "display rules, not statistical confidence"},
            "scenario": doc["scenario"], "deadends": doc["deadends"], "im": doc.get("im"),
            "unit": doc.get("unit", ""), "label": doc.get("label"), "grid": grid,
            "grid_rule": doc.get("grid_rule"), "im_range": [float(min(grid)), float(max(grid))],
            "n_mc": doc.get("n_mc"), "seed": doc.get("seed"),
            "terminals": doc["terminals"], "baseline_pair_mask": mask, "fits": fits,
            "counts": {"pairs": len(flat), "accepted": by.get("accepted", 0), "by_status": by}}


def _sha(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def fit_path(run: Path, scenario: str, deadends: bool = True, points: int = 100) -> Path:
    from . import sweep
    return run / ("pairfit_" + sweep.curve_path(run, scenario, deadends, points).name[len("curve_"):])


def fit_file(run: Path, pairwise_file: Path) -> dict:
    """Fit the tensor in `pairwise_file` and write its companion; a failure is written too."""
    from . import sweep
    src = pairwise_file.read_bytes()
    doc = json.loads(src)
    curve = run / doc.get("curve_file", "")
    source = {"pairwise_file": pairwise_file.name, "pairwise_sha256": hashlib.sha256(src).hexdigest(),
              "curve_file": doc.get("curve_file"), "curve_sha256": _sha(curve)}
    try:
        out = fit_tensor(doc)
    except Exception as e:      # recorded, never raised into the sweep that called it
        out = {"schema": SCHEMA, "scenario": doc.get("scenario"), "deadends": doc.get("deadends"),
               "error": f"the fit failed ({type(e).__name__}: {e})"}
    out.update(run=run.name, source=source, review_stamp=doc.get("review_stamp"),
               fitted_at=datetime.now().astimezone().isoformat(timespec="seconds"))
    target = run / ("pairfit_" + pairwise_file.name[len("pairwise_"):])
    sweep._write(target, out)
    return out


def after_compute(run: Path, pairwise_file: Path) -> dict:
    """What Compute reports of the fit it just made (never raises)."""
    try:
        out = fit_file(run, pairwise_file)
    except Exception as e:
        return {"file": None, "error": f"the fit could not be written ({type(e).__name__})"}
    name = "pairfit_" + pairwise_file.name[len("pairwise_"):]
    if "error" in out:
        return {"file": name, "error": out["error"]}
    return {"file": name, **out["counts"]}


def load(run: Path, scenario: str, deadends: bool = True, points: int = 100) -> dict | None:
    """The stored fit, with stale (as its tensor) and matches_source (the tensor's bytes
    are the ones it was fitted to)."""
    from nf.review import record
    from . import sweep
    f = fit_path(run, scenario, deadends, points)
    if not f.is_file():
        return None
    out = json.loads(f.read_text(encoding="utf-8"))
    pw = sweep.pairwise_path(run, scenario, deadends, points)
    out["matches_source"] = _sha(pw) == out.get("source", {}).get("pairwise_sha256")
    out["stale"] = (out.get("review_stamp") != record.stamp(run)
                    or not record.review(run)["submitted"])
    # the fitted values at the grid, for the page to draw: it has no fragility formula of
    # its own (computed here on reading, from the stored constants; never written)
    grid = np.asarray(out.get("grid") or [], dtype=float)
    for row in out.get("fits") or []:
        for fit in row:
            if fit and fit.get("accepted") and "fitted" not in fit:
                fit["fitted"] = fragility_model(grid, fit["lambda"], fit["beta"]).tolist()
    return out


PAIRWISE = re.compile(r"^pairwise_(s\d+)_connectivity_p(\d+)(_bare)?\.json$")


def backfill(run: Path, scenarios=None, deadends=None, dry_run: bool = False) -> list[dict]:
    """Fit every saved tensor of the run that has no fit, or a fit of other bytes.
    Reads and writes only pairwise and pairfit files; no Monte Carlo."""
    from nf.review import revision
    if any(m["status"] == "running" for m in revision.revisions(run)):
        raise RuntimeError(f"{run.name}: a revision is recorded as running — leave it until it ends")
    out = []
    for pw in sorted(run.glob("pairwise_*_connectivity_p*.json")):
        m = PAIRWISE.match(pw.name)
        if not m:
            continue
        sc, dead = m.group(1), m.group(3) is None
        if (scenarios and sc not in scenarios) or (deadends is not None and dead != deadends):
            continue
        target = run / ("pairfit_" + pw.name[len("pairwise_"):])
        rec = {"file": pw.name, "fit_file": target.name, "scenario": sc, "deadends": dead}
        have = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None
        if have and have.get("source", {}).get("pairwise_sha256") == _sha(pw) and "error" not in have:
            out.append({**rec, "action": "current"})
            continue
        what = "fit" if have is None else "refit (source changed)" if "error" not in have else "refit (last fit failed)"
        if dry_run:
            out.append({**rec, "action": f"would {what}"})
            continue
        done = fit_file(run, pw)
        out.append({**rec, "action": "fitted" if have is None else what.replace("refit", "refitted"),
                    **({"error": done["error"]} if "error" in done else {"counts": done["counts"]})})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nf.compute.pairfit", description=__doc__.splitlines()[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--scenario", nargs="+", default=None)
    ap.add_argument("--towers", choices=("in", "out"), default=None)
    ap.add_argument("--dry-run", action="store_true", help="list what would be fitted; write nothing")
    a = ap.parse_args(argv)
    if not (a.run / "network.json").is_file():
        ap.error(f"{a.run} is not a run folder")
    try:
        rows = backfill(a.run, a.scenario, None if a.towers is None else a.towers == "in", a.dry_run)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    for r in rows:
        extra = r.get("error") or (f"{r['counts']['accepted']} of {r['counts']['pairs']} pairs accepted"
                                   if "counts" in r else "")
        print(f"{r['scenario']} towers {'in' if r['deadends'] else 'out'}: {r['action']:28s} {r['fit_file']}  {extra}")
    if not rows:
        print("no saved pairwise tensor to fit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
