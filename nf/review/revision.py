"""A revision of a run's network, asked for in words: its folder, its record, applying it.

    runs/<run>/revisions/<id>/        one folder per revision, never reused
        revision.json                 the record (below), rewritten as the revision moves on
        request.txt                   the engineer's request, as typed
        pre/network.json              the run's network the moment the revision started --
        pre/links.json, pre/review.json   with every manual edit -- and its linking and
                                      review, byte for byte: what restore() puts back
        run.json, prompt_used.md, trace.md, crops/, render/, usage.json, REPORT.md,
        network.json, network.graphml the revision's own extraction record and working
                                      network (nf.extract.revise); the run's are untouched
        revision.log                  the process's output

revision.json: id, created_at, run, request, provider, model (the id actually asked
for), max_steps, drawing (path, sha256, px), parent (sha256 of the run's network.json
and links.json at the start), status, and as it ends: finished_at, applied (hash of the
network applied), diff, reason, stopped, restored_at.

    status  running      the process owns the run (the canvas's lock, server.py)
            applied      submitted by the model, checked by the graph gate, and written
                         onto the run; the review is withdrawn until the engineer submits
            not_applied  stopped, failed, never submitted, or the run's model changed
                         after the start; the run keeps the model it had, exactly
            restored     applied, then put back to pre/ by the engineer

The working network is only ever the revision folder's; the canvas shows it while the
revision runs. A result is written onto the run only when the run's network and linking
still hash to what the revision started from, so an edit that got past the lock is never
overwritten. Applying and restoring both withdraw the review (record.revoke), even when
nothing changed: the model's submit_network is not the engineer's approval.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

import networkx as nx

from nf import ROOT
from nf.extract import config
from nf.extract.graph import NetworkGraph
from nf.link.link import LINKS_NAME
from nf.runs import Invalid, Refused, base_image, read_run, repo_path, writable
from . import record

REVISIONS = "revisions"
RECORD = "revision.json"
REQUEST_MAX = 4000
STEPS_DEFAULT, STEPS_MAX = 40, config.MAX_STEPS
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}")
UPLOADS = ROOT / "uploads"


def _sha(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def head(run: Path) -> dict:
    """What the run's model is now: the hashes a revision starts from and must still find."""
    return {"network": _sha(run / "network.json"), "links": _sha(run / LINKS_NAME)}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(f: Path, data: dict) -> None:
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _check_request(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        raise Invalid("write what the model should change")
    if len(text) > REQUEST_MAX:
        raise Invalid(f"the request is {len(text)} characters; at most {REQUEST_MAX}")
    if any(ord(c) < 32 and c not in "\n\t" for c in text):
        raise Invalid("the request holds control characters")
    return text


def drawing(run: Path) -> Path:
    """The drawing the run was extracted from, in the run's own coordinate frame.

    The source is preferred, so a PDF crop is re-rendered as in the extraction: the
    upload the canvas kept, or the path the command line recorded; it must have the
    sha256 run.json records. Failing that, the run's base render, which IS the frame."""
    rec = read_run(run)
    want = rec.get("drawing_sha256")
    cands = []
    if rec.get("drawing"):
        d = Path(rec["drawing"])
        cands += [UPLOADS / f"{run.name}{d.suffix.lower()}", ROOT / d]
    for c in cands:
        if c.is_file() and (want is None or _sha(c) == want) and c.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg"):
            return c
    return base_image(run)


def _frame(run: Path) -> list[int]:
    from PIL import Image
    f = base_image(run)
    if not f.is_file():
        raise Refused("this run has no drawing to revise against")
    with Image.open(f) as im:
        size = list(im.size)
    rec = read_run(run).get("drawing_px")
    if rec and list(rec) != size:
        raise Refused(f"the drawing ({size[0]}x{size[1]}) is not in the coordinate frame the run "
                      f"records ({rec[0]}x{rec[1]})")
    return size


def revisions(run: Path) -> list[dict]:
    d = run / REVISIONS
    out = []
    for r in sorted(d.iterdir()) if d.is_dir() else []:
        f = r / RECORD
        if f.is_file():
            out.append(json.loads(f.read_text(encoding="utf-8")))
    return sorted(out, key=lambda m: (m.get("created_at", ""), m["id"]))


def _dir(run: Path, rev_id: str) -> Path:
    d = (run / REVISIONS / str(rev_id)).resolve()
    if d.parent != (run / REVISIONS).resolve() or not (d / RECORD).is_file():
        raise Invalid(f"no such revision {rev_id!r}")
    return d


def start(run: Path, request: str, provider: str, model: str, max_steps: int | None) -> dict:
    """Check everything that can be checked before a paid request, keep the run's model as
    it stands, and return the command that runs the revision. Nothing is launched here."""
    writable(run)                                   # a comparison run without tools: refused
    request = _check_request(request)
    if provider not in config.DEFAULT_MODELS:
        raise Invalid(f"unknown provider {provider!r} — have {', '.join(config.DEFAULT_MODELS)}")
    model = (model or "").strip() or config.DEFAULT_MODELS[provider]
    if not MODEL_ID.fullmatch(model):
        raise Invalid("a model id is letters, digits and . _ : / @ - only")
    steps = STEPS_DEFAULT if max_steps is None else int(max_steps)
    if not 1 <= steps <= STEPS_MAX:
        raise Invalid(f"the step budget is 1..{STEPS_MAX}")
    rec = read_run(run)
    if rec.get("started_at") and not rec.get("finished_at") and rec.get("condition") != "empty":
        raise Refused("this run's extraction has not finished")
    if not (run / "network.json").is_file():
        raise Refused("this run has no network to revise")
    if not os.environ.get(config.KEY_ENV[provider]):
        raise Refused(f"no API key for {provider} on the server ({config.KEY_ENV[provider]} is not set)")
    px = _frame(run)
    img = drawing(run)

    parent = head(run)                              # what the revision starts from
    root = run / REVISIONS
    root.mkdir(exist_ok=True)
    n = 1 + max([int(p.name[1:4]) for p in root.iterdir() if re.match(r"r\d{3}-", p.name)] or [0])
    rev_id = f"r{n:03d}-{datetime.now().strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    d = root / rev_id
    d.mkdir()                                       # never an existing folder
    (d / "pre").mkdir()
    for name in ("network.json", LINKS_NAME, record.REVIEW):
        if (run / name).is_file():
            shutil.copy2(run / name, d / "pre" / name)
    (d / "request.txt").write_text(request, encoding="utf-8")
    meta = {"id": rev_id, "created_at": _now(), "run": run.name, "request": request,
            "provider": provider, "model": model, "max_steps": steps,
            "drawing": {"path": repo_path(img), "sha256": _sha(img), "px": px},
            "drawing_px": px, "parent": parent, "status": "running"}
    kept = {"network": _sha(d / "pre" / "network.json"), "links": _sha(d / "pre" / LINKS_NAME)}
    if kept != parent or head(run) != parent:       # the copies ARE the parent, both of them
        shutil.rmtree(d)
        raise Refused("the network or its linking changed while it was being kept — try again")
    _write_json(d / RECORD, meta)
    # the revision's own run record: begin() fills in the rest without relabelling it
    _write_json(d / "run.json", {"launched_from": "canvas revision", "condition": "revision",
                                 "revision_of": run.name, "revision": rev_id,
                                 "provider": provider, "model": model, "max_steps": steps,
                                 "drawing": repo_path(img)})
    cmd = [sys.executable, "-m", "nf.extract.revise", "--run", str(run), "--revision", rev_id,
           "--image", str(img), "--provider", provider, "--model", model, "--max-steps", str(steps)]
    return {"id": rev_id, "dir": d, "cmd": cmd, "model": model}


def _edge_set(g: dict) -> set:
    return {frozenset((e["a"], e["b"])) for e in g.get("edges", [])}


def diff(pre: dict, post: dict) -> dict:
    """What the revision changed, from the two graphs themselves."""
    a = {n["id"]: n for n in pre.get("nodes", [])}
    b = {n["id"]: n for n in post.get("nodes", [])}
    changed = {}
    for i in sorted(a.keys() & b.keys()):
        d = {k: [a[i].get(k), b[i].get(k)] for k in ("kind", "label", "x", "y", "voltage_kv")
             if a[i].get(k) != b[i].get(k)}
        if d:
            changed[i] = d
    ea, eb = _edge_set(pre), _edge_set(post)
    return {"added_nodes": sorted(b.keys() - a.keys()), "removed_nodes": sorted(a.keys() - b.keys()),
            "changed_nodes": changed, "added_edges": sorted(sorted(e) for e in eb - ea),
            "removed_edges": sorted(sorted(e) for e in ea - eb)}


def _keep_extras(pre: dict, post: dict) -> dict:
    """Any field of a kept element that the graph model does not know is carried over."""
    a = {n["id"]: n for n in pre.get("nodes", [])}
    for n in post.get("nodes", []):
        for k, v in a.get(n["id"], {}).items():
            n.setdefault(k, v)
    return post


def _put(run: Path, graph: dict, text: str | None = None) -> None:
    """The run's network, whole or not at all, with its graphml twin. `text` is the file
    as written where it came from, kept byte for byte when it says the same as `graph`."""
    f = run / "network.json"
    if text is not None and json.loads(text) == graph:
        tmp = f.with_name(f".{f.name}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, f)
    else:
        _write_json(f, graph)
    tmp = run / ".network.graphml.tmp"
    nx.write_graphml(NetworkGraph.from_dict(graph).to_networkx(), tmp)
    os.replace(tmp, run / "network.graphml")


def finalize(run: Path, rev_id: str, returncode: int | None, stopped: bool = False) -> dict:
    """The process has ended: apply what it submitted, or keep the run as it was."""
    d = _dir(run, rev_id)
    meta = json.loads((d / RECORD).read_text(encoding="utf-8"))
    if meta["status"] != "running":
        return meta
    own = read_run(d)
    meta.update(finished_at=_now(), returncode=returncode, stopped=bool(stopped),
                outcome=own.get("outcome"))
    # an explicit Stop is final: a submission that raced the termination is not applied
    submitted = (not stopped and returncode == 0 and own.get("outcome") == "submitted"
                 and (d / "network.json").is_file())
    if not submitted:
        meta.update(status="not_applied",
                    reason=("stopped by the engineer" if stopped else
                            "the model did not hand over a network that passed the graph check"
                            if returncode is not None else "the process could not be watched"),
                    kept="the run's model is exactly as it was before the revision; the "
                         "revision's partial work is kept in its folder")
    elif head(run) != meta["parent"]:
        meta.update(status="not_applied",
                    reason="the run's model or linking changed after the revision started; "
                           "the result is kept in the revision folder and was not applied",
                    kept="the run's model as it is now")
    else:
        pre = json.loads((d / "pre" / "network.json").read_text(encoding="utf-8"))
        text = (d / "network.json").read_text(encoding="utf-8")
        post = _keep_extras(pre, json.loads(text))
        _put(run, post, text)
        record.clear_undo(run)
        record.revoke(run, {"by": "revision", "revision": rev_id, "event": "applied"})
        meta.update(status="applied", applied=_sha(run / "network.json"), diff=diff(pre, post),
                    kept="the revised model is the run's model; Submit it after review")
        record.log(run, {"action": "revision", "ok": True, "revision": rev_id, "status": "applied"})
    if meta["status"] != "applied":
        record.log(run, {"action": "revision", "ok": False, "revision": rev_id,
                         "status": meta["status"], "msg": meta["reason"]})
    _write_json(d / RECORD, meta)
    return meta


def restore(run: Path, rev_id: str, confirm: bool) -> dict:
    """Put back the model the latest applied revision started from, if nothing changed since."""
    if not confirm:
        raise Invalid("restoring replaces the run's model: confirm it")
    writable(run)
    d = _dir(run, rev_id)
    meta = json.loads((d / RECORD).read_text(encoding="utf-8"))
    applied = [m for m in revisions(run) if m["status"] == "applied"]
    if meta["status"] != "applied" or not applied or applied[-1]["id"] != rev_id:
        raise Refused("only the latest applied revision can be restored")
    now = head(run)
    if now["network"] != meta["applied"] or now["links"] != meta["parent"]["links"]:
        raise Refused("the model or its linking changed after the revision was applied; "
                      "restoring would undo those changes")
    pre = d / "pre"
    text = (pre / "network.json").read_text(encoding="utf-8")
    _put(run, json.loads(text), text)
    if (pre / LINKS_NAME).is_file():
        shutil.copy2(pre / LINKS_NAME, run / LINKS_NAME)
    record.clear_undo(run)
    record.revoke(run, {"by": "revision", "revision": rev_id, "event": "restored"})
    meta.update(status="restored", restored_at=_now(),
                kept="the pre-revision model is the run's model again; the revised version "
                     "stays in the revision folder")
    _write_json(d / RECORD, meta)
    record.log(run, {"action": "revision_restore", "ok": True, "revision": rev_id})
    return meta
