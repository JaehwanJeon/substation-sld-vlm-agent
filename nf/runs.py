"""A run folder, as every stage reads it.

    run.json              what the run was given and how it went (below)
    prompt_used.md        the instructions exactly as the model read them
    render/full-1.png     the base render: every x/y in network.json is in its pixels
    overview.png          a downscaled copy of it
    network.json          the graph (nf.extract.graph), with network.graphml beside it
    parse_report.json     how a comparison run's reply was read
    links.json            the row of the tables each element carries (nf.link.link)
    edit_log.jsonl, network_before_review.json, review.json
                          the review record (nf.review.record)
    curve_<scenario>_connectivity[_bare].json
                          the swept curves (nf.compute.sweep)

run.json is written the same way however the run was started, on the canvas or from
the command line: the condition, the drawing and its sha256, the provider and the model
asked for, the prompt file, the scope and the sha256 of the text the model read, the
settings (config.py, step budget), the code's commit, when it started and finished, how
it ended, and the model the API says actually answered. The canvas records what it
launched; the extraction adds what only it can know (begin, note).

Conditions:
  tools     the harness: the model draws with the tools, the expert reviews
  no_tools  the comparison condition (nf.extract.baseline): prompt and drawing only.
            Its output is scored as written, so no stage changes it; only the engineer
            may edit it by hand, after its first edit has kept the model's output in
            initial_extraction/ (nf.review.record).
  empty     the drawing with nothing on it, for the engineer to draw by hand
Runs from before run.json said which they were in launch.json or condition.json, and
are still read; runs from before any of these are tools runs.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from nf import ROOT

CONDITIONS = ("tools", "no_tools", "empty")
RUN_FILE = "run.json"
DISPLAY_FILE = "_display.json"   # in runs/ itself, beside the run folders
TITLE_MAX = 120


class Refused(Exception):
    """What the run's state does not allow (the canvas answers 409)."""


class Invalid(Exception):
    """A request malformed in itself (the canvas answers 400)."""


# ── run.json ──────────────────────────────────────────────────────────────

def read_run(run: Path) -> dict:
    """run.json, or {} for a run from before it was kept."""
    f = run / RUN_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _write_run(run: Path, rec: dict) -> None:
    # whole or not at all: the canvas reads the condition from this file, and a
    # half-written one must never read as a run that may be changed
    tmp = run / f".{RUN_FILE}.tmp"
    tmp.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, run / RUN_FILE)


def note(run: Path, **fields) -> None:
    """Add fields to run.json, replacing any already there under the same names."""
    _write_run(run, {**read_run(run), **fields})


def begin(run: Path, given: dict, **observed) -> None:
    """An extraction starts. What it was given only fills what the canvas did not
    already record when it launched the run; what it observed is always written, with
    the start time and the code's commit. A record left by an earlier extraction into
    the same folder (it has a start time) is replaced, not merged into."""
    rec = read_run(run)
    if "started_at" in rec:
        rec = {}
    for k, v in given.items():
        rec.setdefault(k, v)
    rec.update(started_at=now(), code=code_version(), **observed)
    _write_run(run, rec)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def code_version() -> dict:
    """The commit the code ran from, and whether tracked files differed from it."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    try:
        return {"commit": git("rev-parse", "HEAD"),
                "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}


def repo_path(p: Path) -> str:
    """A path as the record keeps it: relative to the repository when it lies inside."""
    p = Path(p).resolve()
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


# ── what kind of run, and what may be done to it ───────────────────────────

def base_image(run: Path) -> Path:
    """The drawing layer MUST be the base render — the image whose pixels ARE the
    coordinate system every x/y in network.json is quoted in. The overview can be a
    downscaled copy, so it is only a fallback for runs from before the base was kept
    (and for those the two are the same size or the mismatch is the run's own)."""
    base = run / "render" / "full-1.png"
    return base if base.exists() else run / "overview.png"


def names(root: Path) -> list[str]:
    """The runs that can be opened: a drawing, and a network to put on it -- or the
    record of a run that has not placed its first element yet. A model can crop for
    minutes before it places anything, and the run should be watched from its drawing."""
    return [d.name for d in (sorted(root.iterdir()) if root.exists() else [])
            if d.is_dir() and base_image(d).exists()
            and ((d / "network.json").exists() or (d / RUN_FILE).exists())]


def display(root: Path, listed: list[str]) -> dict:
    """How the run menu shows each listed run: a title, and whether it is hidden until
    asked for, from root/_display.json. Display only: no run folder, run ID or provenance
    changes, the menu's value is still the run ID, and a run the file does not name is
    shown by its ID. It is a file, so names() never lists it as a run.

        {"runs": {"<run ID>": {"title": "B1 · Reference", "hidden": false}, ...}}

    Nothing in it is trusted. An entry for a run that is not listed, an entry that is not
    an object, a hidden that is not true or false, and a title that is not one printable
    line of at most TITLE_MAX characters are dropped and counted in `ignored`. A title two
    runs share, or another run's ID used as a title, would name the wrong run, so it is
    dropped too. A file that cannot be read hides nothing."""
    out = {"runs": {}, "ignored": 0, "error": None}
    f = root / DISPLAY_FILE
    if not f.is_file():
        return out
    try:
        entries = json.loads(f.read_text(encoding="utf-8"))["runs"]
        if not isinstance(entries, dict):
            raise TypeError("runs is not an object")
    except (OSError, ValueError, KeyError, TypeError) as e:
        out["error"] = f"{DISPLAY_FILE} could not be read ({type(e).__name__}); every run is shown by its ID"
        return out
    listed = set(listed)
    for name, e in entries.items():
        if name not in listed or not isinstance(e, dict):
            out["ignored"] += 1
            continue
        title, hidden = e.get("title"), e.get("hidden", False)
        if title is not None:
            title = title.strip() if isinstance(title, str) else ""
            if not (0 < len(title) <= TITLE_MAX and title.isprintable()):
                title, out["ignored"] = None, out["ignored"] + 1
        if not isinstance(hidden, bool):
            hidden, out["ignored"] = False, out["ignored"] + 1
        out["runs"][name] = {"title": title, "hidden": hidden}
    shared = Counter(e["title"] for e in out["runs"].values() if e["title"])
    for name, e in out["runs"].items():
        if e["title"] and (shared[e["title"]] > 1 or (e["title"] in listed and e["title"] != name)):
            e["title"], out["ignored"] = None, out["ignored"] + 1
    return out


def condition(run: Path) -> str:
    for name in (RUN_FILE, "launch.json", "condition.json"):
        f = run / name
        if f.exists():
            try:
                c = json.loads(f.read_text(encoding="utf-8")).get("condition")
            except (json.JSONDecodeError, AttributeError):
                continue
            if c:
                return c
    return "tools"


def writable(run: Path, by_hand: bool = False) -> None:
    """Refuse every change to a run of the comparison condition but the engineer's own
    edits and their undo (by_hand): no model revises it, and it is not linked,
    submitted or computed."""
    if condition(run) == "no_tools" and not by_hand:
        raise Refused("this run is the comparison condition without tools: the engineer "
                      "may edit it by hand, but it cannot be revised by a model, linked, "
                      "submitted or computed here")


def meta(run: Path) -> dict:
    """What kind of run this is, and its size, without drawing it."""
    f = run / "network.json"
    g = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    out = {"condition": condition(run), "nodes": len(g.get("nodes", [])),
           "edges": len(g.get("edges", []))}
    p = run / "parse_report.json"
    if p.exists():
        r = json.loads(p.read_text(encoding="utf-8"))
        out["parsed"] = bool(r.get("ok"))
        out["problems"] = len(r.get("problems", []))
    return out
