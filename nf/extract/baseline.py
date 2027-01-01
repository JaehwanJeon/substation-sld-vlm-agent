#!/usr/bin/env python3
"""The comparison condition: the same models, the drawing and a prompt, and no tools.

One request, one answer. The model is given the system prompt and the whole drawing as
a single image, the same overview the tool condition opens with but without its grid,
and it replies with the network written out as JSON. Nothing of the tool condition is
used: no crop, no grid, no picture of its own work, no placement or wiring tools, no
graph check and no nudges. This module imports only the shared settings (config: model
defaults, output caps, image cap), the shared image preparation (imaging: PDF render,
PNG encoding) and the run record (nf.runs), so the two conditions see the same pixels
through the same models and differ in the tools alone.

A reply cut off by the output cap is continued, as the tool condition's drivers do, and
the parts are joined before the JSON is read, so the per-turn output cap is not what the
comparison ends up measuring.

Written to --out:
  run.json           what this run was (nf.runs): condition, drawing, provider, model
                     asked for and served, prompt, what was sent, settings, commit, times
  prompt_used.md     the instructions exactly as the model read them
  overview.png       the image the model was sent
  render/full-1.png  the base render, the drawing's own pixels
  network.json       the network as the model wrote it: nodes (id, kind, label,
                     voltage_kv) and edges (a, b). No positions: none were asked for.
                     Written empty at the start, so the canvas can list the run.
  model_output.txt   every text block of the reply, in order
  parse_report.json  whether the JSON was read, and every problem found in it
  REPORT.md          the model's own report from the JSON
  usage.json         token totals, calls, seconds
  trace.md           the reply, turn by turn

Usage:
  python -m nf.extract.baseline --provider anthropic --model claude-opus-5 \\
      --image <SLD.pdf | SLD.png> --prompt <prompt file> --out runs/<slug>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image

from nf.runs import begin, note, now, repo_path, sha256
from . import promptfile
from .config import (ANTHROPIC_MAX_TOKENS, CONTINUE_MSG, DEFAULT_MODELS, KEY_ENV,
                     OPENAI_MAX_TOKENS, OPENAI_REASONING_EFFORT, OVERVIEW_MAX_SIDE, snapshot)
from .imaging import render_if_pdf, to_b64_png

CONDITION = "no_tools"
# The element vocabulary of the tool condition (graph.KINDS), restated rather than
# imported so this file uses no tool-condition code; a test keeps the two in step.
KINDS = ("terminal", "bus", "breaker", "disconnect", "transformer", "junction")
KICKOFF = "Below is the whole SLD. Write out its network as the instructions describe."
MAX_CONTINUES = 79         # 1 initial + 79 truncation continuations = 80 API calls max
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens",
              "cache_read_input_tokens", "prompt_tokens", "completion_tokens")


# ─────────────────────────── the record ───────────────────────────
class Record:
    """Token totals and the turn-by-turn trace, in the same keys as the tool condition."""

    def __init__(self, out_dir: Path) -> None:
        self.trace = (out_dir / "trace.md").open("w", encoding="utf-8")
        self.usage: dict = {}
        self.served: list[str] = []     # the models the API says answered
        self.t0 = time.monotonic()

    def serve(self, resp) -> None:
        m = getattr(resp, "model", None)
        if isinstance(m, str) and m not in self.served:
            self.served.append(m)

    def add(self, usage) -> None:
        if usage is None:             # fake clients in the tests carry none
            return
        for k in USAGE_KEYS:
            v = getattr(usage, k, None)
            if isinstance(v, int):
                self.usage[k] = self.usage.get(k, 0) + v
        self.usage["calls"] = self.usage.get("calls", 0) + 1

    def add_responses(self, u) -> None:
        """Responses usage counts the cached prefix inside input_tokens; split it out."""
        if u is None:
            return
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        self.add(type("U", (), {"input_tokens": (getattr(u, "input_tokens", 0) or 0) - cached,
                                "output_tokens": getattr(u, "output_tokens", 0) or 0,
                                "cache_read_input_tokens": cached})())

    def write(self, turn: int, what: str, text: str) -> None:
        self.trace.write(f"\n## turn {turn} · {what}\n\n{text}\n")
        self.trace.flush()

    def close(self, out_dir: Path) -> None:
        self.usage["seconds_total"] = round(time.monotonic() - self.t0, 1)
        (out_dir / "usage.json").write_text(json.dumps(self.usage, indent=2), encoding="utf-8")
        self.trace.write(f"\n## token usage\n```\n{json.dumps(self.usage, indent=2)}\n```\n")
        self.trace.close()


# ─────────────────────────── the image ───────────────────────────
def prepare_image(image: Path, out_dir: Path) -> tuple[Image.Image, tuple[int, int]]:
    """The overview exactly as the tool condition builds it, minus the grid it draws on."""
    render_dir = out_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    full_png = render_if_pdf(image, render_dir)
    full = Image.open(full_png).convert("RGB")
    if full_png.parent != render_dir:
        full.save(render_dir / "full-1.png")
    overview = full.copy()
    r = OVERVIEW_MAX_SIDE / max(overview.size)
    if r < 1:
        overview = overview.resize((round(overview.width * r), round(overview.height * r)))
    overview.save(out_dir / "overview.png")
    return overview, full.size


# ─────────────────────────── one request per provider ───────────────────────────
def ask_anthropic(client, model: str, system: str, overview: Image.Image, rec: Record):
    messages: list = [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": to_b64_png(overview)}},
        {"type": "text", "text": KICKOFF}]}]
    texts: list[str] = []
    stop = None
    for turn in range(1, MAX_CONTINUES + 2):
        resp = client.messages.create(model=model, max_tokens=ANTHROPIC_MAX_TOKENS, timeout=3600.0,
                                      thinking={"type": "adaptive", "display": "summarized"},
                                      system=system, messages=messages)
        rec.serve(resp)
        rec.add(getattr(resp, "usage", None))
        for b in resp.content:
            if b.type == "thinking" and getattr(b, "thinking", ""):
                rec.write(turn, "reasoning summary", b.thinking)
            elif b.type == "text" and b.text:
                texts.append(b.text)
                rec.write(turn, "text", b.text)
        stop = resp.stop_reason
        if stop != "max_tokens":
            break
        rec.write(turn, "cut off", "the output cap was reached -> asked to continue")
        messages.append({"role": "assistant", "content": resp.content})
        messages.append({"role": "user", "content": CONTINUE_MSG})
    return texts, stop


def ask_openai_responses(client, model: str, system: str, overview: Image.Image, rec: Record):
    items: list = [
        {"role": "system", "content": system},
        {"role": "user", "content": [
            {"type": "input_text", "text": KICKOFF},
            {"type": "input_image", "detail": "high",
             "image_url": f"data:image/png;base64,{to_b64_png(overview)}"}]}]
    texts: list[str] = []
    status = None
    for turn in range(1, MAX_CONTINUES + 2):
        resp = client.responses.create(model=model, input=items, store=False,
                                       include=["reasoning.encrypted_content"],
                                       max_output_tokens=OPENAI_MAX_TOKENS,
                                       reasoning={"effort": OPENAI_REASONING_EFFORT})
        rec.serve(resp)
        rec.add_responses(getattr(resp, "usage", None))
        for o in resp.output:
            if getattr(o, "type", "") == "message":
                said = "".join(c.text for c in o.content if getattr(c, "type", "") == "output_text")
                if said:
                    texts.append(said)
                    rec.write(turn, "text", said)
        status = resp.status
        if status != "incomplete":
            break
        rec.write(turn, "cut off", "the output cap was reached -> asked to continue")
        items += [o.model_dump(exclude_none=True) for o in resp.output]
        items.append({"role": "user", "content": [{"type": "input_text", "text": CONTINUE_MSG}]})
    return texts, status


def ask(provider: str, client, model: str, system: str, overview: Image.Image, rec: Record):
    if provider == "anthropic":
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        return ask_anthropic(client, model, system, overview, rec)
    if provider == "openai-responses":
        if client is None:
            import openai
            client = openai.OpenAI()
        return ask_openai_responses(client, model, system, overview, rec)
    raise ValueError(f"unknown provider {provider!r}")


# ─────────────────────────── reading the reply ───────────────────────────
FENCE = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.S)


def extract_json(text: str) -> tuple[object, str]:
    """The JSON object in a reply: the last fenced block that parses, else the outermost
    pair of braces. Raises ValueError when neither holds one."""
    for block in reversed(FENCE.findall(text)):
        try:
            return json.loads(block), "fenced block"
        except json.JSONDecodeError:
            pass
    a, b = text.find("{"), text.rfind("}")
    if a != -1 and b > a:
        try:
            return json.loads(text[a:b + 1]), "outermost braces"
        except json.JSONDecodeError as e:
            raise ValueError(f"the reply holds no JSON object that parses: {e}") from e
    raise ValueError("the reply holds no JSON object")


def normalise(obj) -> tuple[dict, list[str], str]:
    """The network as written, in network.json's shape, with every problem named.

    Nothing is repaired or dropped: a duplicate id, an unknown kind or an edge to an id
    that is not a node stays in, and is listed, because what the model wrote is what the
    comparison scores."""
    problems: list[str] = []
    if not isinstance(obj, dict):
        return {"nodes": [], "edges": []}, ["the JSON is not an object"], ""
    nodes_in, edges_in = obj.get("nodes"), obj.get("edges")
    if not isinstance(nodes_in, list):
        problems.append("there is no `nodes` list")
        nodes_in = []
    if not isinstance(edges_in, list):
        problems.append("there is no `edges` list")
        edges_in = []

    nodes, ids = [], set()
    for k, n in enumerate(nodes_in):
        if not isinstance(n, dict) or n.get("id") in (None, ""):
            problems.append(f"node #{k} has no id: {json.dumps(n, ensure_ascii=False)[:80]}")
            continue
        nid = str(n["id"])
        if nid in ids:
            problems.append(f"node id {nid!r} is used more than once")
        ids.add(nid)
        kind = n.get("kind")
        if kind not in KINDS:
            problems.append(f"node {nid!r} has kind {kind!r}, which is not one of {', '.join(KINDS)}")
        v = n.get("voltage_kv")
        if v is not None and not isinstance(v, (int, float)):
            try:
                v = float(v)
            except (TypeError, ValueError):
                problems.append(f"node {nid!r} gives voltage_kv {v!r}, which is not a number")
                v = None
        nodes.append({"id": nid, "kind": kind, "label": str(n.get("label") or ""),
                      "voltage_kv": v, "by": "model"})

    edges, pairs = [], set()
    for k, e in enumerate(edges_in):
        if isinstance(e, dict):
            a, b = e.get("a"), e.get("b")
        elif isinstance(e, (list, tuple)) and len(e) == 2:
            a, b = e
        else:
            a = b = None
        if a in (None, "") or b in (None, ""):
            problems.append(f"edge #{k} does not name two ids: {json.dumps(e, ensure_ascii=False)[:80]}")
            continue
        a, b = str(a), str(b)
        for end in (a, b):
            if end not in ids:
                problems.append(f"edge {a} - {b} names {end!r}, which is not a node")
        if a == b:
            problems.append(f"edge {a} - {b} joins an element to itself")
        if frozenset((a, b)) in pairs:
            problems.append(f"edge {a} - {b} is listed more than once")
        pairs.add(frozenset((a, b)))
        edges.append({"a": a, "b": b, "by": "model"})

    report = obj.get("report")
    return {"nodes": nodes, "edges": edges}, problems, report if isinstance(report, str) else ""


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ─────────────────────────── the run ───────────────────────────
def run(provider: str, image: Path, prompt_file: Path, out_dir: Path, model: str,
        client=None) -> bool:
    out_dir.mkdir(parents=True, exist_ok=True)
    overview, full_size = prepare_image(image, out_dir)
    system = promptfile.body(prompt_file.read_text(encoding="utf-8"))
    (out_dir / "prompt_used.md").write_text(system, encoding="utf-8")
    begin(out_dir,
          dict(launched_from="command line", condition=CONDITION, drawing=repo_path(image),
               provider=provider, model=model, prompt=repo_path(prompt_file), scope=""),
          drawing_sha256=sha256(image.read_bytes()), drawing_px=list(full_size),
          prompt_sha256=sha256(system.encode("utf-8")), kickoff=KICKOFF,
          sent_image="overview.png", sent_image_px=list(overview.size), tools=[], grid=False,
          max_calls=MAX_CONTINUES + 1, max_continues=MAX_CONTINUES, config=snapshot())
    # only now, with run.json saying it is a comparison run, can the canvas list it
    _write_json(out_dir / "network.json", {"nodes": [], "edges": []})

    rec = Record(out_dir)
    texts: list[str] = []
    stop = None
    report = {"ok": False}
    try:
        texts, stop = ask(provider, client, model, system, overview, rec)
    except BaseException as exc:   # noqa: BLE001 — recorded, then raised as before
        note(out_dir, outcome=f"the run stopped on {type(exc).__name__}: {exc}")
        raise
    finally:
        reply = "".join(texts)
        (out_dir / "model_output.txt").write_text(reply, encoding="utf-8")
        rec.close(out_dir)
        note(out_dir, finished_at=now(), model_served=rec.served)
    report["stop"] = stop
    try:
        obj, where = extract_json(reply)
    except ValueError as e:
        report["error"] = str(e)
        _write_json(out_dir / "parse_report.json", report)
        note(out_dir, outcome=f"no network read from the reply: {e}")
        print(f"⚠ no network read from the reply: {e}. Raw reply: {out_dir / 'model_output.txt'}")
        return False
    net, problems, model_report = normalise(obj)
    _write_json(out_dir / "network.json", net)
    (out_dir / "REPORT.md").write_text(model_report + "\n", encoding="utf-8")
    report.update(ok=True, found_in=where, nodes=len(net["nodes"]), edges=len(net["edges"]),
                  problems=problems)
    _write_json(out_dir / "parse_report.json", report)
    note(out_dir, outcome="network read")
    print(f"✅ done: {out_dir / 'network.json'}  (nodes={len(net['nodes'])} "
          f"edges={len(net['edges'])}, {len(problems)} problem(s) listed in parse_report.json)")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", choices=tuple(KEY_ENV), default="anthropic")
    ap.add_argument("--model", default=None, help=f"defaults: {DEFAULT_MODELS}")
    ap.add_argument("--image", required=True, type=Path, help="SLD PDF or PNG/JPG")
    ap.add_argument("--prompt", required=True, type=Path, help="comparison-condition prompt")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    a = ap.parse_args()
    key_env = KEY_ENV[a.provider]
    if key_env and not os.environ.get(key_env):
        sys.exit(f"{key_env} is not set. Run: export {key_env}=... and retry.")
    model = a.model or DEFAULT_MODELS[a.provider]
    return 0 if run(a.provider, a.image, a.prompt, a.out, model) else 1


if __name__ == "__main__":
    raise SystemExit(main())
