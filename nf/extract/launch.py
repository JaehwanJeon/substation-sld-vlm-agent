"""Start a run the way the canvas does: a drawing, a condition, and the prompt it was given.

A run started here is the same experiment as one started by hand: what runs it is
exactly the command line a terminal run would use (python -m nf.extract, or
nf.extract.baseline for the comparison condition). run.json records what the canvas
launched, and the extraction adds to it what only it can know (nf.runs). The canvas
runs that command and watches it (nf/review/server.py).

The engineer's analysis scope, when one is typed, joins the prompt through
promptfile.compose(), identically for both conditions. The text a run was actually
given is written into it as prompt_used.md, and that file is what the run reads.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from PIL import Image

from nf import ROOT
from nf.runs import (CONDITIONS, Invalid, Refused, code_version, note, now, repo_path,
                     sha256)
from . import config, promptfile
from .graph import NetworkGraph
from .imaging import render_if_pdf

logger = logging.getLogger("uvicorn.error")   # the canvas's own log, when it is the caller

PROMPTS = ROOT / "prompts"
PROMPT = PROMPTS / "extract_topology_v6_canvas.md"              # the tool condition
BASELINE_PROMPT = PROMPTS / "extract_topology_v6_baseline.md"   # the comparison condition
DRAWING_TYPES = (".png", ".pdf", ".jpg", ".jpeg")
RUN_NAME = re.compile(r"[A-Za-z0-9_\-]{1,64}")

# What a run costs is not knowable before the drawing is read; what past runs cost is.
# Shown in the launch dialog so the button that spends money says roughly how much.
COST_NOTE = {
    "anthropic": "Opus 5: measured $0.31 (15-element sheet) to $4.13 (181 elements)",
}


def providers() -> dict:
    """Each provider with its default model, and what its runs have cost."""
    return {p: {"default_model": m, "cost_note": COST_NOTE.get(p, "")}
            for p, m in config.DEFAULT_MODELS.items()}


def start_empty(src: Path, run: Path) -> tuple[int, int]:
    """The drawing in the same base render a model run gets, and an empty graph on it.
    Returns the drawing's size in pixels."""
    render_dir = run / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    try:
        full_png = render_if_pdf(src, render_dir)
    except (SystemExit, subprocess.CalledProcessError) as e:   # render_if_pdf exits on failure
        ref = uuid.uuid4().hex[:8]
        logger.warning("reference %s: rendering %s failed: %s", ref, src.name, e)
        raise Invalid(f"the drawing could not be rendered (reference {ref})") from e
    with Image.open(full_png) as im:
        full = im.convert("RGB")
    if full_png.parent != render_dir:
        full.save(render_dir / "full-1.png")
    overview = full.copy()
    r = config.OVERVIEW_MAX_SIDE / max(overview.size)
    if r < 1:
        overview = overview.resize((round(overview.width * r), round(overview.height * r)))
    overview.save(run / "overview.png")
    NetworkGraph().save(run)
    return full.size


def new_run(runs: Path, uploads: Path, name: str, drawing: str, data: bytes,
            condition: str = "tools", provider: str = "anthropic", model: str = "",
            max_steps: int = 0, scope: str = "") -> list[str] | None:
    """Make the run folder for a drawing (its file name and bytes), and record the launch.

    Returns the command that runs it, or None for an empty graph: nothing runs on it.
    """
    if condition not in CONDITIONS:
        raise Invalid(f"unknown condition {condition!r} — have {', '.join(CONDITIONS)}")
    if not RUN_NAME.fullmatch(name):
        raise Invalid("run name: letters, digits, _ and - only")
    if (runs / name).exists():
        raise Refused(f"run {name!r} already exists — pick another name")
    ext = Path(drawing or "").suffix.lower()
    if ext not in DRAWING_TYPES:
        raise Invalid(f"unsupported drawing type {ext!r} (png/pdf/jpg)")
    uploads.mkdir(exist_ok=True)
    src = uploads / f"{name}{ext}"
    src.write_bytes(data)
    run = runs / name
    run.mkdir(parents=True)
    info = {"launched_from": "canvas", "condition": condition, "drawing": drawing}

    if condition == "empty":
        try:
            size = start_empty(src, run)
        except Invalid:            # nothing was made of it: free the name for another try
            shutil.rmtree(run, ignore_errors=True)
            src.unlink(missing_ok=True)
            raise
        note(run, **info, drawing_sha256=sha256(data), drawing_px=list(size),
             started_at=now(), code=code_version())
        return None

    base = PROMPT if condition == "tools" else BASELINE_PROMPT
    used = run / "prompt_used.md"
    used.write_text(promptfile.compose(base, scope), encoding="utf-8")
    info.update(provider=provider, model=model or config.DEFAULT_MODELS.get(provider),
                prompt=repo_path(base), scope=scope.strip())
    module = "nf.extract" if condition == "tools" else "nf.extract.baseline"
    cmd = [sys.executable, "-m", module, "--provider", provider,
           "--image", str(src), "--prompt", str(used), "--out", str(run)]
    if model:
        cmd += ["--model", model]
    if condition == "tools":
        if max_steps:
            cmd += ["--max-steps", str(max_steps)]
        info["max_steps"] = max_steps or config.MAX_STEPS
    note(run, **info)
    return cmd
