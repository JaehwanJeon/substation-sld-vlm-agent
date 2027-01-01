"""The two locked component tables, loaded and matched.

Every number a component carries lives in these CSVs and nowhere else. This module
reads them, exposes one row-class per row of the functional table, and says which
class a graph node's (kind, voltage_kv) falls into -- when the tables themselves
settle it. When they do not, the answer is None and the judgment is the expert's,
declared in the review stage.

Two tables, one shape each:

  functional_reliability/component_unavailability.csv
      (kind, voltage_kv) -> q, or `model=curve` meaning "the number is a curve, look
      in the structural table". The full list of nine kinds; the top-level index.

  structural_fragility/structural_fragility_fits.csv
      (kind, voltage_kv, scenario) -> lam, beta of a lognormal. Only bus and deadend.

`voltage_kv` in the functional table names a CLASS, not a value: CIGRE aggregates
200-300 kV into one column and prints 230 as its representative. The `v_min`/`v_max`
columns carry that band, copied out of the `source` text that always stated it -- which
is why a 222 kV breaker is not a judgment call but a lookup.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nf import ROOT
from nf.scenarios import fragility_model

CASE_DIR = ROOT / "data" / "component_fragility"   # where the two tables are kept
FUNCTIONAL_CSV = "functional_reliability/component_unavailability.csv"
STRUCTURAL_CSV = "structural_fragility/structural_fragility_fits.csv"


def _num(s: str | None) -> float | None:
    s = (s or "").strip()
    return float(s) if s else None


@dataclass(frozen=True)
class Curve:
    """One lognormal fit: the row of the structural table for one scenario."""
    scenario: str
    im: str                  # intensity measure the x axis carries (ice_in / wind_mph)
    condition: str
    lam: float | None        # median IM; blank when the fit is degenerate
    beta: float | None       # log-standard-deviation
    fit_status: str
    n_points: int

    @property
    def usable(self) -> bool:
        return self.lam is not None and self.beta is not None


@dataclass(frozen=True)
class Klass:
    """One row of the functional table -- the unit the linker assigns a node to."""
    kind: str
    voltage_kv: float | None     # None = the class spans voltages (transformer, terminal, ...)
    v_min: float | None
    v_max: float | None          # None with v_min set = open above (CIGRE's "500 <= V")
    failable: bool
    model: str                   # "scalar" | "curve" | "" (no data)
    q: float | None
    lam_per_year: float | None
    mttr_hours: float | None
    curve_dir: str
    source: str
    note: str
    curves: dict[str, Curve] = field(default_factory=dict)   # scenario -> Curve

    @property
    def key(self) -> str:
        """Stable name for the class, e.g. 'breaker@230', 'transformer@'."""
        v = "" if self.voltage_kv is None else f"{self.voltage_kv:g}"
        return f"{self.kind}@{v}"

    @property
    def has_value(self) -> bool:
        """Whether this class can actually hand a probability to the engine."""
        if not self.failable:
            return True                       # terminal/junction: nothing to fail, by design
        if self.model == "scalar":
            return self.q is not None
        if self.model == "curve":
            return any(c.usable for c in self.curves.values())
        return False                          # blank model = the hole is in the source data

    def p(self, scenario: str, x: float) -> float:
        """Probability this component is down, at intensity x of one scenario.

        Functional classes ignore both arguments -- q is a constant the hazard does not
        move, which is exactly why a scenario whose only responding component is absent
        comes out as a flat line. Structural classes evaluate their lognormal.

        Raises rather than returning 0.0 when the class carries no number. A hole that
        answers "zero" is a hole that never reaches the expert.
        """
        if not self.failable:
            return 0.0
        if self.model == "scalar":
            if self.q is None:
                raise ValueError(f"{self.key} has no q -- {self.note or 'no data'}")
            return self.q
        if self.model == "curve":
            c = self.curves.get(scenario)
            if c is None:
                raise ValueError(f"{self.key} has no fit for scenario {scenario!r}")
            if not c.usable:
                return 0.0          # degenerate fit: the data are flat, and flat means P=0
            return float(fragility_model(x, c.lam, c.beta))
        raise ValueError(f"{self.key} carries no failure model -- {self.note or 'no data'}")

    def band_text(self) -> str:
        if self.v_min is None and self.v_max is None:
            return ""
        lo = f"{self.v_min:g}" if self.v_min is not None else ""
        hi = f"{self.v_max:g}" if self.v_max is not None else ""
        return f"{lo} <= V" + (f" < {hi}" if hi else "")

    def covers(self, voltage_kv: float | None) -> bool:
        """Whether the tables THEMSELVES place this voltage in this class.

        Three ways, in order: the class spans voltages (blank voltage_kv), the value
        is the class's own representative, or the value falls in the class's band.
        Anything else is not a lookup, and the caller must not pretend it is.
        """
        if self.voltage_kv is None:
            return True                       # kind alone decides (transformer, terminal, ...)
        if voltage_kv is None:
            return False
        if abs(voltage_kv - self.voltage_kv) < 1e-9:
            return True
        if self.v_min is None:
            return False                      # no band published -> no borrowing here
        if voltage_kv < self.v_min:
            return False
        return self.v_max is None or voltage_kv < self.v_max


class Tables:
    """Both CSVs of one case, with the structural rows hung off their class."""

    def __init__(self, case_dir: str | Path):
        self.case_dir = Path(case_dir)
        self.classes: dict[str, Klass] = {}
        self._load()

    def _load(self) -> None:
        fpath = self.case_dir / FUNCTIONAL_CSV
        spath = self.case_dir / STRUCTURAL_CSV
        missing = [str(p) for p in (spath, fpath) if not p.exists()]
        if missing:
            raise SystemExit(
                "component tables not found: " + ", ".join(missing) + ". The component "
                "fragility and unavailability tables are not included in this repository; "
                "provide both CSV files in the folder given by --case.")

        curves: dict[tuple[str, float | None], dict[str, Curve]] = {}
        for r in csv.DictReader(open(spath)):
            key = (r["kind"], _num(r["voltage_kv"]))
            curves.setdefault(key, {})[r["scenario"]] = Curve(
                scenario=r["scenario"], im=r["im"], condition=r["condition"],
                lam=_num(r["lam"]), beta=_num(r["beta"]),
                fit_status=r["fit_status"], n_points=int(r["n_points"] or 0))

        for r in csv.DictReader(open(fpath)):
            v = _num(r["voltage_kv"])
            k = Klass(kind=r["kind"], voltage_kv=v,
                      v_min=_num(r["v_min"]), v_max=_num(r["v_max"]),
                      failable=r["failable"].strip().upper() == "TRUE",
                      model=r["model"].strip(), q=_num(r["q"]),
                      lam_per_year=_num(r["lambda_per_year"]),
                      mttr_hours=_num(r["mttr_hours"]),
                      curve_dir=r["curve_dir"].strip(), source=r["source"].strip(),
                      note=r["note"].strip(),
                      curves=curves.get((r["kind"], v), {}))
            if k.key in self.classes:
                raise ValueError(f"duplicate class {k.key} in {fpath}")
            self.classes[k.key] = k

        orphans = {f"{kd}@{'' if v is None else f'{v:g}'}" for kd, v in curves} - set(self.classes)
        if orphans:
            raise ValueError(f"structural rows with no functional row: {sorted(orphans)}")

    @property
    def scenarios(self) -> list[str]:
        seen = {s for k in self.classes.values() for s in k.curves}
        return sorted(seen)

    def view(self) -> list[dict]:
        """Both tables as one JSON-able list -- what the canvas renders on the right.

        Deliberately the tables' own shape, not a shape convenient for drawing: the
        expert is checking an assignment against a published row, so the row has to
        arrive with its band, its provenance and its holes intact.
        """
        out = []
        for k in self.classes.values():
            out.append({
                "key": k.key, "kind": k.kind, "voltage_kv": k.voltage_kv,
                "band": k.band_text(), "failable": k.failable, "model": k.model,
                "q": k.q, "lambda_per_year": k.lam_per_year, "mttr_hours": k.mttr_hours,
                "curve_dir": k.curve_dir, "source": k.source, "note": k.note,
                "has_value": k.has_value,
                "curves": [{"scenario": c.scenario, "im": c.im, "condition": c.condition,
                            "lam": c.lam, "beta": c.beta, "fit_status": c.fit_status,
                            "n_points": c.n_points}
                           for c in sorted(k.curves.values(), key=lambda c: c.scenario)],
            })
        return out

    def plot(self, key: str, scenario: str | None = None, n: int = 61) -> list[dict]:
        """One class's fitted curves as points to draw, one group per intensity measure.

        The canvas draws these and computes nothing itself, so the curve the expert
        looks at is the one the sweep evaluates (fragility_model). s2 is measured in
        inches of ice and s3-s5 in mph, so a class's curves are never put on one axis:
        each measure is a group of its own, whose axis runs from 4 beta below its
        lowest median to 4 beta above its highest, so that every curve on it reaches
        0 and 1. A degenerate fit (blank lam, beta) has nothing to draw and is only
        named in `scenarios`.
        """
        k = self.classes[key]
        chosen = [c for s, c in sorted(k.curves.items()) if scenario in (None, s)]
        groups = []
        for im in dict.fromkeys(c.im for c in chosen):
            group = [c for c in chosen if c.im == im]
            live = [c for c in group if c.usable]
            g = {"im": im, "condition": group[0].condition,
                 "scenarios": [c.scenario for c in group], "x": [], "curves": []}
            if live:
                xs = np.linspace(min(c.lam * math.exp(-4 * c.beta) for c in live),
                                 max(c.lam * math.exp(4 * c.beta) for c in live), n)
                g["x"] = xs.tolist()
                g["curves"] = [{"scenario": c.scenario, "lam": c.lam, "beta": c.beta,
                                "p": fragility_model(xs, c.lam, c.beta).tolist()}
                               for c in live]
            groups.append(g)
        return groups

    def candidates(self, kind: str) -> list[Klass]:
        """Every class of this kind -- what a judgment gets to choose between."""
        return [k for k in self.classes.values() if k.kind == kind]

    def match(self, kind: str, voltage_kv: float | None) -> Klass | None:
        """The class the tables settle on, or None when they do not settle it.

        None is not an error. It means the assignment is a judgment, and a judgment
        has to be made and declared somewhere it can be seen -- not here.
        """
        hits = [k for k in self.candidates(kind) if k.covers(voltage_kv)]
        if not hits:
            return None
        if len(hits) > 1:
            # Prefer the class whose own representative value it is, over a band hit.
            exact = [k for k in hits if k.voltage_kv is not None and voltage_kv is not None
                     and abs(voltage_kv - k.voltage_kv) < 1e-9]
            if exact:
                return exact[0]
            banded = [k for k in hits if k.voltage_kv is not None]
            if len(banded) == 1:
                return banded[0]
            raise ValueError(f"{kind} {voltage_kv} falls in {len(hits)} classes: "
                             f"{[k.key for k in hits]} -- the table's bands overlap")
        return hits[0]
