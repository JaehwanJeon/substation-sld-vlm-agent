"""What a run is doing while it runs, for the canvas: its state, and where it is looking.

Read from what the run already writes -- run.json (nf.runs) and the harness's own lines
in trace.md (nf.extract.drivers.twrite) -- so nothing new is recorded, and a run from
before this reads the same as one from after. Of the trace only the harness's own
lines are read: the name of each tool called, which result line answers it, and for a
crop the box it actually cut, clamped to the sheet, in drawing pixels. The model's own
words in the trace -- its reasoning, its replies, the "why" it gives a crop, the text of
a tool's result -- are never sent to the page, and neither is the text of how a run
ended, which can carry a provider's error message.

The crop is what replay.py draws over the drawing frame by frame: the region the model
was looking at when it acted. The canvas draws the same box, live, on the same drawing,
for as long as the last tool to COMPLETE is that crop. Any other tool completing --
placing, connecting, wiring, editing, viewing, reviewing, submitting, or a crop that
was refused -- means the model has moved on, and the box goes.

Completed, not called: a turn that asks for several tools has all its calls written
first and then one result line per call, in the order they ran, so "[3] 🔧 crop,
[3] 🔧 place_node, [3] ↩️ crop ..., [3] ↩️ placed ..." is a crop and then a placement.
The step number alone cannot order them. Each result line is matched to the oldest
call of its step not yet answered; a crop result is told by its own wording, and a
successful non-crop result skips any crop call left unanswered (the Responses driver
writes no result for a call whose arguments would not parse).
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

from nf.runs import base_image, condition, read_run

STEP = re.compile(r"^\*\*\[(\d+)\] ")
CALL = re.compile(r"^\*\*\[(\d+)\] 🔧 ([a-z_]{1,40})\*\*")
RESULT = re.compile(r"^\*\*\[(\d+)\] (↩️|⛔)\*\*")
CROP_DONE = re.compile(r"^\*\*\[(\d+)\] ↩️\*\* crop \((\d+),(\d+),(\d+),(\d+)\) @ ")
SHOW_CROP = ("starting", "running", "unfinished")   # a finished run shows its network alone

_seen: dict[Path, tuple] = {}    # trace.md -> (file key, parsed); runs are re-read every tick


def _trace(run: Path) -> tuple[int | None, list[dict], dict | None]:
    """(last step, every crop cut, the last tool to complete: {step, tool, ok, box})."""
    f = run / "trace.md"
    try:
        st = f.stat()
    except FileNotFoundError:
        return None, [], None
    key = (st.st_ino, st.st_mtime_ns, st.st_size)
    if f in _seen and _seen[f][0] == key:
        return _seen[f][1]
    step, crops, last = None, [], None
    asked: dict[int, list[str]] = {}            # step -> its calls not yet answered
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        m = STEP.match(line)
        if not m:
            continue
        n = int(m.group(1))
        step = max(step or 0, n)
        if m := CALL.match(line):
            asked.setdefault(n, []).append(m.group(2))
            continue
        if not (m := RESULT.match(line)):
            continue
        q, good = asked.setdefault(n, []), m.group(2) == "↩️"
        if c := CROP_DONE.match(line):
            if "crop" in q:
                q.remove("crop")
            box = [int(v) for v in c.groups()[1:]]
            crops.append({"step": n, "box": box})
            last = {"step": n, "tool": "crop", "ok": True, "box": box}
            continue
        if good:                                # not a crop: skip crops never answered
            while q and q[0] == "crop":
                q.pop(0)
        tool = q.pop(0) if q else "tool"
        last = {"step": n, "tool": tool, "ok": good and tool != "crop", "box": None}
    _seen[f] = (key, (step, crops, last))
    return step, crops, last


def crops(run: Path) -> list[dict]:
    """Every crop the harness cut, in order: {step, box: [x0, y0, x1, y1]}."""
    return _trace(run)[1]


def _size(run: Path, rec: dict) -> list[int] | None:
    if rec.get("drawing_px"):
        return list(rec["drawing_px"])
    f = base_image(run)
    if not f.exists():
        return None
    with Image.open(f) as im:            # reads the header only
        return list(im.size)


def progress(run: Path, job: dict | None, trace_dir: Path | None = None) -> dict:
    """The run's state, as the page shows it, and the region last cropped.

    state: starting    launched, the drawing or the model's first turn not there yet
           running     launched by this server, still going
           unfinished  started and not finished, and not launched by this server: it
                       may be running from the command line, or it may have died
           finished    ended; `submitted` says whether with a validated network
           error       launched by this server and exited non-zero (`returncode`)
           none        an empty graph for drawing by hand: nothing runs on it
    A run from before run.json was kept reads as finished.
    crop is the box of the last tool to complete when that tool is a crop, else None;
    activity names that tool, its step and whether it succeeded.
    trace_dir: read the trace there instead (a revision's folder, nf.review.revision).
    """
    rec = read_run(run)
    step, cut, last = _trace(trace_dir or run)   # a revision's own trace while it runs
    rc = job["proc"].poll() if job else None
    if condition(run) == "empty":
        state = "none"
    elif job:
        state = "running" if rc is None else ("finished" if rc == 0 else "error")
    elif rec.get("finished_at"):
        state = "finished"
    elif rec and (not rec.get("started_at") or not base_image(run).exists()):
        state = "starting"
    elif rec.get("started_at"):
        state = "unfinished"
    else:
        state = "finished"
    if state == "running" and not base_image(run).exists():
        state = "starting"
    return {"state": state,
            "submitted": rec.get("outcome") == "submitted" if rec.get("finished_at") else None,
            "returncode": rc,
            "step": step,
            "crop": ({"step": last["step"], "box": last["box"]}
                     if last and last["box"] and state in SHOW_CROP else None),
            "crops": len(cut),
            "activity": {k: last[k] for k in ("step", "tool", "ok")} if last else None,
            "drawing_px": _size(run, rec)}
