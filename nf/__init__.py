"""Substation topology extraction and ice/wind fragility, one stage per subpackage.

    extract     stage 1  SLD + prompt + model -> runs/<run>/network.json
    review      stage 2  the canvas: an expert corrects and signs the network
    link        stage 3  network.json + the two tables -> links.json
    compute     stage 4  network + links + scenario -> loss-of-connectivity curves
    figures              shared plotting configuration

Stages talk through the files in a run folder (nf/runs.py lists them), not through each
other's internals. The canvas (nf/review/server.py) does no stage's work itself: each
request it takes is handed to the stage that owns it, so a run reviewed and computed on
the canvas and one driven from the command line go through the same code.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # the repository (the package is installed editable)
