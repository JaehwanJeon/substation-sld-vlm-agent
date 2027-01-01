"""The four loading scenarios (paper Table 2) and the lognormal fragility model.

One definition, read both by the derivation that fits the component curves (stage 0,
nf.components) and by the sweep that evaluates them (stage 4, nf.compute); each of the
two used to carry its own copy.

  im         the intensity measure the scenario's x axis carries
  grid       the sweep (31 points)
  condition  what is held fixed while the intensity grows
  csv        the digitized utilization-ratio file inside each component-class folder
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

SCENARIOS = {
    "s2": {"im": "ice_in", "label": "Ice thickness (in)", "condition": "0 psf wind, 0F",
           "grid": np.round(np.arange(1.0, 4.0001, 0.1), 3), "csv": "Loading 2.csv"},
    "s3": {"im": "wind_mph", "label": "Wind speed (mph)", "condition": "64.4F, no ice",
           "grid": np.round(np.linspace(120.0, 240.0, 31), 3), "csv": "Loading 3.csv"},
    "s4": {"im": "wind_mph", "label": "Wind speed (mph)", "condition": "1.0 in ice, 0C",
           "grid": np.round(np.linspace(60.0, 120.0, 31), 3), "csv": "Loading 4.csv"},
    "s5": {"im": "wind_mph", "label": "Wind speed (mph)", "condition": "1.5 in ice, 0C",
           "grid": np.round(np.linspace(60.0, 120.0, 31), 3), "csv": "Loading 5.csv"},
}


def fragility_model(x, lam, beta):
    """Lognormal CDF as a function of intensity measure x."""
    return norm.cdf((np.log(x) - np.log(lam)) / beta)
