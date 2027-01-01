#!/usr/bin/env python3
"""SLD -> topology extraction harness — command-line entry point.

A thin loop owned directly, with no agent framework, so a reviewer can read the
method end to end:

    view the overview
      -> crop/magnify a region -> reason -> next crop ...   (repeated dozens of times)
      -> submit the deliverables -> machine validation

Design principles (agreed in project discussion):
  * Own a thin loop directly  -> a transparent method a reviewer can read end to end.
  * Dedicated crop/submit tools instead of general bash -> safety (no arbitrary shell)
    + reproducibility (every cropped box is logged).
  * The clean room is structural: there are no file-system tools, so the model has
    no way to read any ground-truth file.

The expert reviews the submitted network afterwards, on the canvas.

Module map (split out of the original single file, 2026-07-30):
    config.py    constants
    imaging.py   base render, overview downscale, crop tool
    graph.py     the network being drawn + the machine gate
    overlay.py   the network drawn over the drawing, and the coordinate grid
    feedback.py  the model's own work drawn back to it (view_network)
    tools.py     tool schemas, tool execution, gates
    drivers.py   RunContext + the two provider drivers
    ../review/   the browser canvas (launch runs, expert review, link, compute) — run separately
    this file    argument parsing and dispatch

Usage (from the repo root, inside the container):
  python -m nf.extract \
      --provider openai-responses  (default: anthropic) \
      --image  <SLD.pdf | SLD.png> \
      --prompt prompts/extract_topology_v6_canvas.md \
      --out    runs/<slug>

Environment: ANTHROPIC_API_KEY or OPENAI_API_KEY.
Dependencies: anthropic or openai, pillow, networkx (+ fastapi and uvicorn for the
canvas). (pdftoppm from poppler for PDF input.)
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .config import DEFAULT_MODELS, KEY_ENV, MAX_NUDGES, MAX_STEPS
from .drivers import DRIVERS


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m nf.extract", description=__doc__)
    ap.add_argument("--provider", choices=tuple(DRIVERS), default="anthropic")
    ap.add_argument("--model", default=None, help=f"defaults: {DEFAULT_MODELS}")
    ap.add_argument("--image", required=True, type=Path, help="SLD PDF or PNG/JPG")
    ap.add_argument("--prompt", required=True, type=Path, help="extraction prompt (e.g. extract_topology_v6_canvas.md)")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    ap.add_argument("--max-steps", type=int, default=MAX_STEPS,
                    help=f"turn budget (default {MAX_STEPS}). A ceiling on turns, not tool "
                         f"calls — set it from the size of the drawing: a large sheet needs "
                         f"one place_node per element and one connect per conductor")
    ap.add_argument("--max-nudges", type=int, default=MAX_NUDGES,
                    help=f"empty turns tolerated before the run ends (default {MAX_NUDGES}). "
                         f"Cost protection on a paid provider")
    a = ap.parse_args()

    key_env = KEY_ENV[a.provider]
    if not os.environ.get(key_env):
        sys.exit(f"{key_env} is not set. Run: export {key_env}=... and retry.")
    model = a.model or DEFAULT_MODELS[a.provider]
    ok = DRIVERS[a.provider](a.image, a.prompt, a.out, model,
                             max_steps=a.max_steps, max_nudges=a.max_nudges)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
