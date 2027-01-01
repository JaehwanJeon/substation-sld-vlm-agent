"""The review record: what the expert did to a run, and what they signed off.

How much the expert had to do is counted in actions, not minutes: edit_log.jsonl gets
one line per action, in the order they were taken, with failed attempts kept and
marked ok=false. The first change to a run also keeps the graph as it stood before
it, because every edit rewrites network.json and the model's own output would
otherwise be gone once the review is done. A comparison run (no tools) is scored as
the model wrote it, so before its first edit its network and the records of how it was
read are kept whole, byte for byte, in initial_extraction/ -- or the edit is not made.

The page sends INTENTS; every change to the graph goes through NetworkGraph with
by="expert", so the provenance ledger (who placed, who corrected, what is approved) is
kept by the same code the harness uses. The linking is the tables' (nf.link.link);
what is recorded here is the one thing only a person can do with it -- overrule it.

Submitting stamps what was reviewed: the graph and its linking, together. Any change
afterwards, to either, unstamps it, and nothing is computed from a run whose stamp no
longer holds (signed(), which nf.compute.sweep asks before every sweep).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

from PIL import Image

from nf.extract.graph import NetworkGraph
from nf.link import link as linker
from nf.link.link import LINKS_NAME
from nf.link.tables import Tables
from nf.runs import Invalid, Refused, base_image, condition, writable

EDIT_LOG = "edit_log.jsonl"
BEFORE_REVIEW = "network_before_review.json"
INITIAL = "initial_extraction"
INITIAL_FILES = ("network.json", "network.graphml", "run.json", "parse_report.json")
REVIEW = "review.json"
EDIT_OPS = ("place", "move", "update", "connect", "disconnect", "remove", "split")
UNDO_MAX = 200

# Kept by the process that serves the page: the undo history starts empty whenever the
# canvas does, and the drawing size is read once per run.
_undo: dict[str, list[str]] = {}         # run folder -> previous network.json texts
_sizes: dict[str, tuple[int, int]] = {}


def log(run: Path, entry: dict) -> None:
    with (run / EDIT_LOG).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _keep_before(run: Path, before: str) -> None:
    f = run / BEFORE_REVIEW
    if not f.exists():
        f.write_text(before, encoding="utf-8")


def _keep_initial(run: Path) -> None:
    """Before the first edit of a comparison run: copy its network and the records of how
    it was read into initial_extraction/, with their sha256 in kept.json -- whole, by one
    rename, and never again. Refused (and so the edit is not made) when that fails, or
    when an element has no position: saving would put it at 0, 0."""
    if condition(run) != "no_tools" or (run / INITIAL).is_dir():
        return
    net = json.loads((run / "network.json").read_text(encoding="utf-8"))
    loose = [n for n in net.get("nodes", [])
             if not all(isinstance(n.get(k), (int, float)) for k in ("x", "y"))]
    if loose:
        raise Refused(f"{len(loose)} element(s) of this run were written without a position "
                      "on the drawing; an edit would put them at 0, 0, so it is not made")
    tmp = run / f".{INITIAL}.tmp"
    try:
        shutil.rmtree(tmp, ignore_errors=True)    # half a copy, from an edit that never finished
        tmp.mkdir()
        kept = {}
        for name in INITIAL_FILES:
            if (run / name).is_file():
                data = (run / name).read_bytes()
                (tmp / name).write_bytes(data)
                kept[name] = hashlib.sha256(data).hexdigest()
                if hashlib.sha256((tmp / name).read_bytes()).hexdigest() != kept[name]:
                    raise OSError(f"{name} was not copied whole")
        (tmp / "kept.json").write_text(json.dumps({
            "what": "the run as its extraction left it, kept before the engineer's first edit",
            "kept_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": kept}, indent=2) + "\n",
            encoding="utf-8")
        tmp.rename(run / INITIAL)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise Refused(f"the extraction could not be kept before editing ({type(e).__name__}), "
                      "so the edit was not made")


def _drawing_size(run: Path) -> tuple[int, int]:
    if str(run) not in _sizes:
        with Image.open(base_image(run)) as im:
            _sizes[str(run)] = im.size
    return _sizes[str(run)]


def edit(run: Path, op: dict) -> dict:
    """One expert edit. op["op"] names it (one of EDIT_OPS) and the rest are its fields.

    A wrong click is ordinary use, not an error: it is answered ok=False, and logged.
    A request that cannot be an edit at all (no position to place at, an unknown op)
    is Invalid, and is not."""
    writable(run, by_hand=True)
    f = run / "network.json"
    before = f.read_text(encoding="utf-8") if f.exists() else '{"nodes": [], "edges": []}'
    g = NetworkGraph.load(run)
    w, h = _drawing_size(run)
    name, nid, a, b, kind = op["op"], op.get("id"), op.get("a"), op.get("b"), op.get("kind")
    x, y = op.get("x"), op.get("y")
    cx = None if x is None else max(0, min(int(x), w - 1))   # keep it on the drawing
    cy = None if y is None else max(0, min(int(y), h - 1))
    if name in ("place", "move", "split") and (cx is None or cy is None):
        raise Invalid(f"{name} needs x and y")
    if name not in EDIT_OPS:
        raise Invalid(f"unknown op {name!r}")
    try:
        if name == "place":
            n = g.place(kind or "breaker", cx, cy, label=op.get("label") or "",
                        voltage_kv=op.get("voltage_kv"), by="expert")
            msg = f"placed {n.id} ({n.kind})"
        elif name == "move":
            g.update(nid, x=cx, y=cy, by="expert")
            msg = f"moved {nid}"
        elif name == "update":
            g.update(nid, label=op.get("label"), kind=kind,
                     voltage_kv=op.get("voltage_kv"), by="expert")
            msg = f"updated {nid}"
        elif name == "connect":
            g.connect(a, b, by="expert")
            msg = f"connected {a} — {b}"
        elif name == "disconnect":
            g.disconnect(a, b)
            msg = f"disconnected {a} — {b}"
        elif name == "remove":
            dropped = g.remove(nid)
            msg = f"removed {nid} and {dropped} edge(s)"
        else:
            n = g.split(a, b, kind or "junction", cx, cy, by="expert")
            msg = f"inserted {n.id} ({n.kind}) between {a} and {b}"
    except ValueError as e:
        log(run, {"action": "edit", **op, "ok": False, "msg": str(e)})
        return {"ok": False, "msg": str(e)}
    _keep_initial(run)
    _keep_before(run, before)
    stack = _undo.setdefault(str(run), [])
    stack.append(before)
    del stack[:-UNDO_MAX]
    g.save(run)                  # network.json + graphml; the page's live stream shows it
    log(run, {"action": "edit", **op, "ok": True, "msg": msg})
    return {"ok": True, "msg": msg}


def undo(run: Path) -> dict:
    """Put the graph back as it stood before the last edit."""
    writable(run, by_hand=True)
    stack = _undo.get(str(run)) or []
    if not stack:
        log(run, {"action": "undo", "ok": False, "msg": "nothing to undo"})
        return {"ok": False, "msg": "nothing to undo"}
    (run / "network.json").write_text(stack.pop(), encoding="utf-8")
    NetworkGraph.load(run).save(run)         # regenerate the graphml twin too
    msg = f"undone ({len(stack)} left)"
    log(run, {"action": "undo", "ok": True, "msg": msg})
    return {"ok": True, "msg": msg}


def link(run: Path, case_dir: Path) -> dict:
    """Link the run against the tables (nf.link.link), and keep it as links.json."""
    writable(run)
    try:
        out = linker.link(run / "network.json", case_dir)
    except Exception as e:        # the details go to the server log, not the run's record
        log(run, {"action": "link", "ok": False, "msg": f"failed: {type(e).__name__}"})
        raise
    linker.write(run / LINKS_NAME, out)
    log(run, {"action": "link", "ok": True})
    return out


def set_class(run: Path, case_dir: Path, op: dict, revert: bool = False) -> dict:
    """The expert overrules one (kind, voltage) combination, or puts the tables' answer back.

    op carries kind and voltage_kv and, to overrule, class_key (absent = leave it blank).
    A wrong pick is ordinary use: it is answered ok=False, and logged."""
    writable(run)
    links = linker.read(run / LINKS_NAME)
    if links is None:
        raise Refused("this run has not been linked yet")
    tables = Tables(case_dir)
    action = {"action": "class_revert" if revert else "class_set", **op}
    try:
        if revert:
            rec = linker.revert(links, tables, op["kind"], op.get("voltage_kv"))
        else:
            rec = linker.set_class(links, tables, op["kind"], op.get("voltage_kv"),
                                   op.get("class_key"))
    except (KeyError, ValueError) as e:
        log(run, {**action, "ok": False, "msg": str(e)})
        return {"ok": False, "msg": str(e)}
    linker.write(run / LINKS_NAME, links)
    v = rec["voltage_kv"]
    what = f"{rec['kind']} {'' if v is None else str(v) + 'kV'}".strip()
    verb = "reverted to the tables' answer" if revert else f"set to {rec['class_key'] or '(blank)'}"
    msg = f"{what} {verb} ({rec['n_nodes']} element(s))"
    log(run, {**action, "ok": True, "msg": msg})
    return {"ok": True, "msg": msg, "links": links}


def stamp(run: Path) -> str:
    """What the expert actually signed off: the graph and its linking, together."""
    h = hashlib.sha256()
    for f in ("network.json", LINKS_NAME):
        p = run / f
        h.update(p.read_bytes() if p.exists() else b"")
    return h.hexdigest()[:16]


def review(run: Path) -> dict:
    f = run / REVIEW
    if not f.exists():
        return {"submitted": False, "stale": False}
    r = json.loads(f.read_text(encoding="utf-8"))
    if "revoked" in r:          # withdrawn (revoke): not a sign-off until submitted again
        return {"submitted": False, "stale": False, "revoked": r["revoked"]}
    r["stale"] = r.get("stamp") != stamp(run)
    r["submitted"] = True
    return r


def revoke(run: Path, why: dict) -> None:
    """Withdraw the sign-off: the model changed hands (a revision applied or restored).

    The stamp alone would not do it -- a revision that changes nothing leaves the stamp
    holding, and the model's own submit_network is not the engineer's approval. What was
    signed before is kept beside the reason, and only submit() signs again."""
    f = run / REVIEW
    prev = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if prev and "revoked" in prev:
        prev = prev.get("previous")
    tmp = run / f".{REVIEW}.tmp"
    tmp.write_text(json.dumps({"revoked": {**why, "at": time.strftime("%Y-%m-%d %H:%M:%S")},
                               "previous": prev}, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)
    log(run, {"action": "review_revoked", "ok": True, **why})


def clear_undo(run: Path) -> None:
    """Forget the undo history: it holds states from before the model changed hands, and
    undoing into them would silently cross a revision."""
    _undo.pop(str(run), None)


def submit(run: Path) -> dict:
    writable(run)
    if not (run / LINKS_NAME).exists():
        log(run, {"action": "submit", "ok": False, "msg": "not linked yet"})
        return {"ok": False, "msg": "link the drawing before submitting it"}
    r = {"stamp": stamp(run), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    (run / REVIEW).write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    log(run, {"action": "submit", "ok": True})
    return {"ok": True, "msg": f"reviewed and submitted at {r['at']}", **review(run)}


def signed(run: Path) -> str:
    """The stamp a sweep may run under; Refused when there is none that still holds."""
    if not (Path(run) / "links.json").exists():
        raise Refused("links.json is missing: link the network to the component tables "
                      "first (python -m nf.link.link <network.json> --case <tables folder>)")
    r = review(run)
    if not r["submitted"]:
        raise Refused("submit the reviewed drawing first")
    if r["stale"]:
        raise Refused("the drawing or its linking changed after it was "
                      "submitted — review it and submit again")
    return r["stamp"]
