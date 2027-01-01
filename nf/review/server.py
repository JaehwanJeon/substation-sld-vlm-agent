"""The canvas server: the page's one door to the pipeline.

The page draws; this server only translates. Each request is handed to the module that
owns the work -- the run folder (nf.runs), the review record (nf.review.record), the
launcher (nf.extract.launch), the linking (nf.link.link), the sweep (nf.compute.sweep)
-- and its answer is passed back, so a run reviewed here and one driven from the command
line go through the same code. What stays here is what only a long-lived process can
do: run a launched extraction and keep its job table, and stream the graph to the page.

The drawing and the network travel as two layers that are never composited: the
browser gets the base render (the crop coordinate system itself) as an image and the
network as JSON, and draws the glyphs itself at fixed screen size, so zooming magnifies
the drawing and never the labels. The harness keeps writing network.json after every
mutation; this server watches that file's mtime and pushes the fresh graph to every open
page over SSE, so a run appears element by element, live -- the same stream replay.py
renders after the fact.

No build step: the whole front end is static files (vendored Leaflet + our app.js)
served by this one process.

Run, from the repo root inside the container:  python -m nf.review.server
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from nf import ROOT
from nf.compute import sweep
from nf.extract import launch as launcher, models as model_list
from nf.link import link as linker
from nf.link.tables import CASE_DIR, Tables
from nf.review import live, record, revision as revisions
from nf.runs import (Invalid, Refused, base_image, condition as run_condition, display as run_display,
                     meta as run_meta, names, read_run)
from nf.scenarios import SCENARIOS

HERE = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="network canvas")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.exception_handler(Refused)
async def refused(request, exc):
    """What the run's state does not allow: the page shows the reason as it is."""
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(Invalid)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(Exception)
async def unexpected(request, exc):
    """Anything no module anticipated: the page gets a reference to quote, and the
    server log (runs/canvas_server.log) gets the reference with what happened."""
    ref = uuid.uuid4().hex[:8]
    logger.error("reference %s: %s %s raised %r", ref, request.method, request.url.path, exc)
    return JSONResponse({"detail": f"something went wrong on the server (reference {ref})"},
                        status_code=500)


@app.middleware("http")
async def no_cache_the_front_end(request, call_next):
    """The page and its two static files are edited constantly and served with no
    version in their URLs, so a browser that caches them shows yesterday's canvas and
    the change looks broken rather than stale — which is exactly what happened. The
    run images and graph JSON are unaffected; only the front end is forced fresh."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
    return response


def _run_dir(name: str) -> Path:
    """Resolve a run name defensively: the name comes from the URL."""
    p = (RUNS / name).resolve()
    if not p.is_dir() or p.parent != RUNS.resolve():
        raise HTTPException(404, f"no such run: {name}")
    return p


@app.get("/")
def index():
    """The page, with its own two files stamped by mtime: /static/app.js?v=<mtime>.

    A no-store header only helps a browser that ASKS. Ours did not: after a front-end
    change it re-fetched the page and served app.js from disk cache without a request
    reaching the server at all, so an edit that was live looked broken. A changed URL
    is not the same resource, so there is nothing to serve from cache — the version is
    the file's own mtime, so it changes exactly when the file does and never otherwise.
    """
    html = (HERE / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "app.css"):
        v = int((HERE / "static" / name).stat().st_mtime)
        html = html.replace(f"/static/{name}", f"/static/{name}?v={v}")
    return HTMLResponse(html)


@app.get("/api/runs")
def run_list():
    return names(RUNS)


@app.get("/api/runs/display")
def run_menu():
    """The run menu's titles and the runs it hides until asked (nf.runs.display): display
    only. /api/runs still lists every run, hidden or not, by its ID."""
    return run_display(RUNS, names(RUNS))


@app.get("/api/runs/{name}/image")
def image(name: str):
    f = base_image(_run_dir(name))
    if not f.exists():           # a run just launched: listed once this exists
        raise HTTPException(404, f"the drawing of {name} is not rendered yet")
    return FileResponse(f)


@app.get("/api/runs/{name}/graph")
def graph(name: str):
    f = _run_dir(name) / "network.json"
    return json.loads(f.read_text(encoding="utf-8"))


@app.get("/api/runs/{name}/meta")
def meta(name: str):
    return run_meta(_run_dir(name))


@app.get("/api/runs/{name}/report")
def report(name: str):
    """REPORT.md as the run's own extraction left it: the model's account of what it was
    unsure of, handed over with its network (submit_network, or the no-tools reply). Read
    only, and only that one file of the run's own folder. A revision writes its report in
    its own folder, never here, so the page is also told how many revisions the model has
    had applied since -- this report does not describe them."""
    run = _run_dir(name)
    rec = read_run(run)
    out = {"run": {"condition": run_condition(run), "provider": rec.get("provider"),
                   "model": rec.get("model")},
           "revisions_applied": sum(m.get("status") == "applied" for m in revisions.revisions(run))}
    f = run / "REPORT.md"
    if not f.is_file() or f.resolve().parent != run:     # not one leading out of the run
        return {"exists": False, **out}
    text = f.read_text(encoding="utf-8", errors="replace")
    return {"exists": True, "empty": not text.strip(), "text": text, **out}


# ── editing ───────────────────────────────────────────────────────────────
# The canvas never writes network.json itself: the page sends an intent, and the
# review record (nf.review.record) applies it and logs it.

class EditOp(BaseModel):
    op: str                      # place | move | update | connect | disconnect | remove | split
    id: str | None = None
    a: str | None = None
    b: str | None = None
    x: float | None = None
    y: float | None = None
    kind: str | None = None
    label: str | None = None
    voltage_kv: float | None = None


# ── who owns a run ────────────────────────────────────────────────────────
# A revision or a sweep owns its run while it lasts, and so does the run's own extraction
# while it is still writing: nothing else may change that run's model, linking or review,
# or start a revision or sweep on it. Other runs, and runs with no live job, are not
# affected. A short change (an edit, a link, a submit) is made while holding the lock, so
# the check and the change cannot be split by a revision claiming the run between them.

_owner: dict[str, dict] = {}            # run name -> {"kind": revision|compute|restore, ...}
_owner_lock = threading.Lock()


def _busy(name: str) -> None:
    cur = _owner.get(name)
    if cur:
        raise Refused(f"{name} is busy: {cur['what']} — this change waits until it is done")
    j = _jobs.get(name)          # its own extraction, still writing network.json
    if j and j["proc"].poll() is None:
        raise Refused(f"{name} is busy: its extraction is still running — this change waits "
                      f"until it has ended (or stop it)")


def _claim(name: str, kind: str, what: str) -> None:
    with _owner_lock:
        _busy(name)
        _owner[name] = {"kind": kind, "what": what}


def _release(name: str, kind: str) -> None:
    with _owner_lock:
        if _owner.get(name, {}).get("kind") == kind:
            del _owner[name]


def _guarded(name: str, change):
    """Make a short change to a run that nothing owns."""
    run = _run_dir(name)
    with _owner_lock:
        _busy(name)
        return change(run)


@app.post("/api/runs/{name}/edit")
def edit(name: str, op: EditOp):
    return _guarded(name, lambda run: record.edit(run, op.model_dump(exclude_none=True)))


@app.post("/api/runs/{name}/undo")
def undo(name: str):
    return _guarded(name, record.undo)


# ── launching ─────────────────────────────────────────────────────────────
# Upload a drawing, pick a condition and a provider, and run it: nf.extract.launch makes
# the run folder and says which command runs it, and this server runs that command as a
# subprocess, then watches the run through the same SSE stream as any other.

UPLOADS = ROOT / "uploads"
_jobs: dict[str, dict] = {}     # run name -> {proc, started, provider, model, condition}


@app.get("/api/providers")
def providers():
    return launcher.providers()


@app.get("/api/providers/{provider}/models")
async def provider_models(provider: str, refresh: bool = False):
    """Every model the provider's account lists, labelled (nf.extract.models). A list
    request only: no model is run."""
    try:
        return await asyncio.to_thread(model_list.listing, provider, refresh)
    except KeyError:
        raise HTTPException(404, f"no such provider: {provider}")


@app.post("/api/launch")
async def launch(image: UploadFile, name: str = Form(...), provider: str = Form("anthropic"),
                 model: str = Form(""), max_steps: int = Form(0),
                 condition: str = Form("tools"), scope: str = Form("")):
    data = await image.read()
    cmd = await asyncio.to_thread(launcher.new_run, RUNS, UPLOADS, name, image.filename or "",
                                  data, condition, provider, model, max_steps, scope)
    if cmd:
        log = (RUNS / f"{name}.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"})
        _jobs[name] = {"proc": proc, "started": time.time(), "condition": condition,
                       "provider": provider, "model": model or "(default)"}
    # the model the run was started with, exactly: the one chosen, or the default
    chosen = model or (launcher.config.DEFAULT_MODELS.get(provider) if cmd else None)
    return {"ok": True, "name": name, "condition": condition, "model": chosen}


@app.get("/api/runs/{name}/job")
def job(name: str):
    j = _jobs.get(name)
    if not j:
        return {"known": False}
    rc = j["proc"].poll()
    return {"known": True, "running": rc is None, "returncode": rc,
            "seconds": round(time.time() - j["started"]),
            "provider": j["provider"], "model": j["model"]}


@app.post("/api/runs/{name}/stop")
def stop(name: str):
    j = _jobs.get(name)
    if not j or j["proc"].poll() is not None:
        return {"ok": False, "msg": "not running"}
    j["proc"].terminate()        # graceful: the driver's finally-block saves the partial run
    return {"ok": True, "msg": "stop signal sent — the partial network will be kept"}


def _progress(run: Path, name: str) -> tuple[dict, Path]:
    """The run's progress, and the folder whose network is the one to show: while a
    revision owns the run that is the revision's working network and trace, not the
    run's own (which the revision never writes)."""
    r = _revs.get(name)
    if r and r["proc"].poll() is None:
        p = live.progress(run, {"proc": r["proc"]}, trace_dir=r["dir"])
        return {**p, "revision": {"id": r["id"], "active": True}}, r["dir"]
    return {**live.progress(run, _jobs.get(name)), "revision": None}, run


@app.get("/api/runs/{name}/progress")
def progress(name: str):
    return _progress(_run_dir(name), name)[0]


async def stream(run: Path, name: str):
    """Two kinds of message: `progress` (nf.review.live) whenever it changes, and the
    whole graph whenever network.json does -- the second only once there is one, so a
    run still cropping towards its first element streams its progress alone. While a
    revision runs, the graph is its working network; when it ends, the run's again."""
    last, shown = None, None
    while True:
        sent = False
        prog, src = _progress(run, name)
        f = src / "network.json"
        p = json.dumps(prog)
        if p != shown:
            shown, sent = p, True
            yield f"event: progress\ndata: {p}\n\n"
        try:
            mt = (str(f), f.stat().st_mtime)
        except FileNotFoundError:
            mt = (str(f), 0.0) if last is None or last[0] != str(f) else last
        if mt != last and mt[1]:
            try:  # parse before sending: a half-written file must not reach the page
                payload = json.dumps(json.loads(f.read_text(encoding="utf-8")))
                last, sent = mt, True
                yield f"data: {payload}\n\n"
            except (FileNotFoundError, json.JSONDecodeError):
                pass                      # mid-write; retry next tick, mtime unclaimed
        if not sent:
            yield ": keepalive\n\n"       # keeps proxies from closing the pipe
        await asyncio.sleep(0.5)


@app.get("/api/runs/{name}/events")
async def events(name: str):
    """SSE: push the whole graph whenever network.json changes, and the run's progress.

    Whole-graph on every change, deliberately: our graphs are hundreds of nodes, not
    millions, so a full resend costs nothing and the client stays a pure function of
    the last message — no diff protocol to get out of sync, reconnects included.
    """
    return StreamingResponse(stream(_run_dir(name), name), media_type="text/event-stream")


# ── revising the current model, in words ───────────────────────────────────
# Send is the only thing that starts one (it is a paid run); reading the page's state
# never does, and nothing is retried. nf.review.revision checks the request and keeps the
# model as it stands; nf.extract.revise runs in its own folder; the watcher below applies
# what it submitted -- or keeps the run as it was -- and releases the run.

_revs: dict[str, dict] = {}     # run name -> {proc, id, dir, stop, started}


class ReviseOp(BaseModel):
    request: str = ""
    provider: str = "anthropic"
    model: str = ""
    max_steps: int | None = None


def _watch(name: str, run: Path) -> None:
    r = _revs[name]
    rc = None
    try:
        rc = r["proc"].wait()
    finally:
        try:
            revisions.finalize(run, r["id"], rc, stopped=r["stop"])
        except Exception as e:      # the record says so; the details go to the server log
            logger.error("revision %s of %s could not be finalised: %r", r["id"], name, e)
        finally:
            _revs.pop(name, None)
            _release(name, "revision")


@app.post("/api/runs/{name}/revise")
def revise(name: str, op: ReviseOp):
    run = _run_dir(name)
    _claim(name, "revision", "a revision by the model")   # refused while its extraction runs
    st = None
    try:
        st = revisions.start(run, op.request, op.provider, op.model, op.max_steps)
        with (st["dir"] / "revision.log").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(st["cmd"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                    env={**os.environ, "PYTHONUNBUFFERED": "1"})
    except BaseException:
        if st is not None:                    # kept, and marked as never run
            revisions.finalize(run, st["id"], None)
        _release(name, "revision")
        raise
    _revs[name] = {"proc": proc, "id": st["id"], "dir": st["dir"], "stop": False,
                   "started": time.time()}
    threading.Thread(target=_watch, args=(name, run), daemon=True).start()
    return {"ok": True, "id": st["id"], "provider": op.provider, "model": st["model"]}


@app.get("/api/runs/{name}/revisions")
def revisions_get(name: str):
    run = _run_dir(name)
    r = _revs.get(name)
    active = ({"id": r["id"], "seconds": round(time.time() - r["started"])}
              if r and r["proc"].poll() is None else None)
    out = revisions.revisions(run)
    for m in out:                 # running in a folder no process here is watching
        if m["status"] == "running" and (not active or active["id"] != m["id"]):
            m["interrupted"] = True
    rec = read_run(run)
    return {"revisions": out, "active": active, "busy": _owner.get(name, {}).get("what"),
            "origin": {"provider": rec.get("provider"), "model": rec.get("model")}}


@app.post("/api/runs/{name}/revision/stop")
def revision_stop(name: str):
    r = _revs.get(name)
    if not r or r["proc"].poll() is not None:
        return {"ok": False, "msg": "no revision is running"}
    r["stop"] = True
    r["proc"].terminate()         # graceful: the driver saves its partial work, in its folder
    return {"ok": True, "msg": "stop signal sent — the run keeps the model it had"}


class RestoreOp(BaseModel):
    revision: str
    confirm: bool = False


@app.post("/api/runs/{name}/revision/restore")
def revision_restore(name: str, op: RestoreOp):
    run = _run_dir(name)
    _claim(name, "restore", "a restore")
    try:
        return revisions.restore(run, op.revision, op.confirm)
    finally:
        _release(name, "restore")


# ── linking ───────────────────────────────────────────────────────────────
# A drawing that has been read is not yet a model of anything: every element still has
# to carry a row of the locked reliability tables. nf.link assigns it (the tables
# decide, blanks stay blank); the review record keeps the one thing only a person can
# do with it -- overrule it.

@app.get("/api/tables")
def tables():
    """Both locked tables, in their own shape. The panel on the right renders these."""
    t = Tables(CASE_DIR)
    return {"case": str(CASE_DIR.relative_to(ROOT)), "scenarios": t.scenarios,
            "classes": t.view()}


@app.get("/api/tables/{key}/plot")
def table_plot(key: str, scenario: str | None = None):
    """One row's fitted curves as points, for the panel to draw (Tables.plot)."""
    try:
        return Tables(CASE_DIR).plot(key, scenario)
    except KeyError:
        raise HTTPException(404, f"no such row: {key}")


@app.get("/api/runs/{name}/links")
def links_get(name: str):
    run = _run_dir(name)
    links = linker.read(run / linker.LINKS_NAME)
    if links is None:
        return {"exists": False}
    return {"exists": True, **linker.presence(links, run / "network.json")}


@app.post("/api/runs/{name}/link")
def links_make(name: str):
    def go(run):
        out = record.link(run, CASE_DIR)
        return {"exists": True, **linker.presence(out, run / "network.json")}
    return _guarded(name, go)


class ClassOp(BaseModel):
    kind: str
    voltage_kv: float | None = None
    class_key: str | None = None              # None = leave the combination blank


def _edit_links(name: str, op: ClassOp, revert: bool):
    def go(run):
        out = record.set_class(run, CASE_DIR, op.model_dump(exclude_none=True), revert)
        if out["ok"]:
            out["links"] = linker.presence(out["links"], run / "network.json")
        return out
    return _guarded(name, go)


@app.post("/api/runs/{name}/links/set")
def links_set(name: str, op: ClassOp):
    """The expert overrules one combination. The tables' answer is kept, not erased."""
    return _edit_links(name, op, revert=False)


@app.post("/api/runs/{name}/links/revert")
def links_revert(name: str, op: ClassOp):
    return _edit_links(name, op, revert=True)


# ── the review stamp, and computing ───────────────────────────────────────
# Submit stamps what was reviewed (nf.review.record); a sweep (nf.compute.sweep) runs
# only under a stamp that still holds.

@app.get("/api/runs/{name}/review")
def review_get(name: str):
    return record.review(_run_dir(name))


@app.post("/api/runs/{name}/submit")
def submit(name: str):
    return _guarded(name, record.submit)


class ComputeOp(BaseModel):
    scenario: str = "s4"
    n_mc: int | None = None
    deadends: bool = True     # False = the same drawing with its boundary towers read as perfect
    # no grid here: the canvas always sweeps sweep.POINTS points (a `refine` sent by an
    # older page is ignored, not honoured)


@app.post("/api/runs/{name}/compute")
def compute(name: str, op: ComputeOp):
    """Run the sweep and keep the result beside the run.

    Synchronous: here a sweep is a spinner, not a job queue. One that outgrows that --
    every scenario at once -- is what `python -m nf.compute` is for.
    """
    run = _run_dir(name)
    _claim(name, "compute", "a sweep")
    try:
        return sweep.sweep(run, CASE_DIR, op.scenario, n_mc=op.n_mc,
                           deadends=op.deadends, points=sweep.POINTS)
    except linker.MissingAssignments as e:   # the message as always, and which elements
        net = json.loads((run / "network.json").read_text(encoding="utf-8"))
        return JSONResponse({"detail": str(e), "deadends": op.deadends,
                             "blockers": sweep.describe(net, e.blockers)}, status_code=409)
    except ValueError as e:      # a missing model or unusable terminal partition
        raise HTTPException(409, str(e))
    finally:
        _release(name, "compute")


@app.get("/api/runs/{name}/pairfit")
def pairfit_get(name: str, scenario: str = "s4", deadends: bool = True):
    """The stored lognormal fits of the pair tensor (nf.compute.pairfit). Read only: it
    never fits, computes or launches anything; a tensor without its fit says so."""
    from nf.compute import pairfit
    run = _run_dir(name)
    out = pairfit.load(run, scenario, deadends, sweep.POINTS)
    if out is None:
        return {"exists": False,
                "pairwise_exists": sweep.pairwise_path(run, scenario, deadends, sweep.POINTS).is_file()}
    return {"exists": True, **out}


@app.get("/api/runs/{name}/blockers")
def blockers_get(name: str, deadends: bool = True):
    """What would stop Compute now, for towers in or out (sweep.assessment). Read only:
    allowed while a revision or a sweep owns the run, and it writes nothing."""
    return sweep.assessment(_run_dir(name), CASE_DIR, deadends)


@app.get("/api/runs/{name}/curve")
def curve_get(name: str, scenario: str = "s4", deadends: bool = True):
    run = _run_dir(name)
    out = sweep.load(run, scenario, deadends, points=sweep.POINTS)
    if out is None:     # a curve on the old grid is named, not shown as this one
        old = sweep.legacy(run, scenario, deadends)
        return {"exists": False, **({"legacy": old} if old else {})}
    return {"exists": True, **out}


@app.get("/api/runs/{name}/pairwise")
def pairwise_get(name: str, scenario: str = "s4", deadends: bool = True):
    """The pairwise tensor of the canvas's curve, or that there is none -- and whether
    there is a curve without one (swept before the tensor was kept)."""
    run = _run_dir(name)
    out = sweep.load_pairwise(run, scenario, deadends)
    if out is None:
        return {"exists": False,
                "curve_exists": sweep.load(run, scenario, deadends, points=sweep.POINTS) is not None}
    return {"exists": True, **out}


@app.get("/api/scenarios")
def scenarios():
    return {k: {"im": v["im"], "label": v["label"], "condition": v["condition"],
                "from": float(v["grid"][0]), "to": float(v["grid"][-1])}
            for k, v in SCENARIOS.items()}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8600)
