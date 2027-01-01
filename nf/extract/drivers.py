"""Run state and the two provider drivers.

Shared core = prepare/trace + the tool layer; each driver owns only its provider's
message format. Unavoidable provider differences (stated in the paper's methods):
  * Anthropic returns crop images inside tool_result blocks. OpenAI function-call
    outputs are text-only -> images are attached in the next user turn.
  * OpenAI's server-side image pipeline further downscales large images, so the
    effective resolution GPT sees for the same crop can be lower; GPT can compensate
    by requesting tighter crops more often.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from nf.runs import begin, note, now, repo_path, sha256
from . import overlay, promptfile
from .config import (ANTHROPIC_MAX_TOKENS, CONTINUE_MSG, KEEP_IMAGES, MAX_NUDGES, MAX_STEPS,
                     NUDGE_MSG, OPENAI_MAX_TOKENS, OPENAI_REASONING_EFFORT,
                     OVERVIEW_MAX_SIDE, RULER_LINES, snapshot)
from .graph import NetworkGraph
from .imaging import Source, render_if_pdf, to_b64_png
from .tools import execute_tool, tools_anthropic


@dataclass
class RunContext:
    """Shared driver state: source, overview, prompt, output dirs, trace, the network
    being drawn."""
    src: Source
    overview: Image.Image
    system: str
    kickoff: str
    out_dir: Path
    crops_dir: Path
    trace: object  # open file handle
    graph: NetworkGraph = field(default_factory=NetworkGraph)
    last_crop: str | None = None            # path of the most recent crop
    last_crop_region: list[int] | None = None  # its box in drawing pixels
    overview_path: str | None = None
    usage: dict = field(default_factory=dict)    # token totals, written to usage.json by finish()
    step_started: list = field(default_factory=list)  # monotonic clock at the top of each turn
    phase: str = "inventory"        # "inventory" -> "wiring" (tools._phase_error)
    served: list = field(default_factory=list)   # the models the API says answered (served())


def prepare(image: Path, prompt_file: Path, out_dir: Path) -> RunContext:
    out_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = out_dir / "crops"; crops_dir.mkdir(exist_ok=True)
    render_dir = out_dir / "render"; render_dir.mkdir(exist_ok=True)
    trace = (out_dir / "trace.md").open("w", encoding="utf-8")

    full_png = render_if_pdf(image, render_dir)
    full = Image.open(full_png).convert("RGB")
    if full_png.parent != render_dir:
        # A raster source passes through render_if_pdf untouched, so render/ stayed empty
        # and the run had no copy of the coordinate system it was drawn in. The console
        # then fell back to overview.png — which is capped at OVERVIEW_MAX_SIDE — and
        # read that as the base, so on any drawing wider than the cap every glyph and
        # every click landed short by the downscale factor. Keep the base with the run.
        full.save(render_dir / "full-1.png")
    src = Source(full=full,
                 pdf=image if image.suffix.lower() == ".pdf" else None,
                 work=render_dir)
    W, H = full.size
    overview = full.copy()
    r = OVERVIEW_MAX_SIDE / max(overview.size)
    if r < 1:
        overview = overview.resize((round(overview.width * r), round(overview.height * r)))

    overview_path = out_dir / "overview.png"
    overview.save(overview_path)  # clean copy for the review console / audit
    overview = overlay.ruler(overview.convert("RGB"), [0, 0, W, H], RULER_LINES)

    # the prompt's lineage header stays with us; the model gets what is below it
    system = promptfile.body(prompt_file.read_text(encoding="utf-8"))
    kickoff = (
        f"Below is the whole SLD. The drawing is {W}x{H} pixels, and the blue grid on it is "
        f"labelled in those pixels.\n"
        f"Every coordinate you ever give — crop boxes, place_node, move — is in these drawing "
        f"pixels, and every image you are shown carries the same grid, so a position read from "
        f"a magnified crop is the same pair of numbers as on the whole sheet. Read positions "
        f"off the grid; never estimate them and never convert.\n"
        f"You do not write out a topology: you DRAW the network onto the drawing. place_node "
        f"each element where you see it and connect what is joined by a conductor. Call "
        f"view_network to see your own work drawn over the drawing — check each glyph against "
        f"the symbol under it, and fix any that missed with edit_network(op='move').\n"
        f"Crop when something is too small to read; when the whole drawing is covered, hand it "
        f"over with submit_network."
    )
    return RunContext(src, overview, system, kickoff, out_dir, crops_dir, trace,
                      overview_path=str(overview_path.resolve()))


def seed(ctx: RunContext, revise: dict | None) -> None:
    """A revision (nf.extract.revise) starts from a network that already exists, not from
    an empty one: the graph as it stands (ids, positions and provenance kept), the
    inventory already closed, and a kickoff that hands the model that network and the
    engineer's request. The drawing must render to the coordinate frame the network is
    in, or every position in it would land somewhere else; that is checked here, before
    the run is recorded and before any request is made."""
    if not revise:
        return
    want = tuple(revise["expect_size"])
    if tuple(ctx.src.full.size) != want:
        raise RuntimeError(f"the drawing renders at {ctx.src.full.size[0]}x{ctx.src.full.size[1]} "
                           f"but the network is in a {want[0]}x{want[1]} coordinate frame")
    ctx.graph = revise["seed"]
    ctx.phase = "wiring"
    ctx.kickoff = revise["kickoff"]
    ctx.graph.save(ctx.out_dir)            # the working copy starts as the network it revises


def record_start(ctx: RunContext, image: Path, prompt_file: Path, provider: str, model: str,
                 max_steps: int, max_nudges: int) -> None:
    """run.json at the start: what this extraction was given -- where the canvas launched
    the run, its own record of that stands -- and what only the run itself can see.
    The instructions exactly as the model reads them are kept as prompt_used.md."""
    (ctx.out_dir / "prompt_used.md").write_text(ctx.system, encoding="utf-8")
    begin(ctx.out_dir,
          dict(launched_from="command line", condition="tools", drawing=repo_path(image),
               provider=provider, model=model, prompt=repo_path(prompt_file), scope="",
               max_steps=max_steps, max_nudges=max_nudges),
          drawing_sha256=sha256(image.read_bytes()), drawing_px=list(ctx.src.full.size),
          prompt_sha256=sha256(ctx.system.encode("utf-8")), kickoff=ctx.kickoff,
          tools=[t["name"] for t in tools_anthropic()], grid=True, config=snapshot())


def served(ctx: RunContext, resp) -> None:
    """Note the model the API says answered: an alias asked for can be served by a dated
    snapshot, and the record should name what actually ran."""
    m = getattr(resp, "model", None)
    if isinstance(m, str) and m not in ctx.served:
        ctx.served.append(m)


def _image_slots(messages: list) -> list[tuple[list, int]]:
    """Every model-visible image, oldest first, as (containing list, index).

    Only the user turns the harness builds itself are touched — assistant content is
    passed back verbatim because the providers require it.
    """
    out = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") != "user" or not isinstance(m.get("content"), list):
            continue
        for i, b in enumerate(m["content"]):
            if not isinstance(b, dict):
                continue
            if b.get("type") in ("image", "image_url", "input_image"):
                out.append((m["content"], i))
            elif b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                out += [(b["content"], j) for j, bb in enumerate(b["content"])
                        if isinstance(bb, dict) and bb.get("type") == "image"]
    return out


def prune_images(messages: list, keep: int) -> int:
    """Replace all but the newest `keep` images with a one-line placeholder.

    Running out of context loses the system prompt first, hence a cap. But dropping an
    image is NOT free (config.KEEP_IMAGES): a crop the model can still see is a crop it
    can compare against a later one, and comparing two regions read many steps apart is
    where the harder readings come from.
    """
    slots = _image_slots(messages)
    stale = slots[:-keep] if keep else slots
    dropped = 0
    for container, idx in stale:
        block = container[idx]
        if isinstance(block, dict) and block.get("type") not in ("text", "input_text"):
            # the placeholder has to speak the same dialect as the block it replaces:
            # a Responses user turn takes input_text and rejects a bare "text" block.
            kind = "input_text" if block.get("type") == "input_image" else "text"
            container[idx] = {"type": kind,
                              "text": "[an earlier image was dropped to save context — "
                                      "crop that region again if you need to look]"}
            dropped += 1
    return dropped


def mark_cache(messages: list, max_marks: int = 3) -> None:
    """Pin explicit prompt-cache breakpoints on the newest turns (Anthropic only).

    The top-level cache_control parameter puts ONE marker on the last block of the
    request, and the cache lookup walks back at most 20 blocks from a marker to find
    the previous entry. A turn that batches a dozen tool calls appends ~26 blocks
    (call + result each), so the previous turn's entry sat just outside the window and
    the whole history was re-bought at write price every turn — benchmark1_opus5_v2
    paid $8.3 of its $10.53 for exactly this. A marker pinned on the last block of
    each recent turn is found at its own position, whatever the turn size.

    The API allows 4 markers per request: one lives on the system prompt (set in
    run_anthropic), the other three rotate here over the newest user turns. Only
    plain-dict blocks are marked — assistant content comes back as SDK objects and
    is left alone, which suits: every request ends on a user turn anyway.
    """
    slots = [m["content"][-1] for m in messages
             if isinstance(m.get("content"), list) and m["content"]
             and isinstance(m["content"][-1], dict)]
    for b in slots:
        b.pop("cache_control", None)
    for b in slots[-max_marks:]:
        b["cache_control"] = {"type": "ephemeral"}


def account(ctx: RunContext, step: int, usage) -> None:
    """Add one response's token usage to the run total, and note it in the trace.

    Without this a run tells you what it drew and nothing about what it cost, so the
    two questions a paid run exists to answer — what does this cost, and is the resent
    image history actually being served from cache — could not be answered afterwards.
    """
    if usage is None:      # fake clients in the tests carry none
        return
    u = ctx.usage
    for k in ("input_tokens", "output_tokens",
              "cache_creation_input_tokens", "cache_read_input_tokens",
              "prompt_tokens", "completion_tokens", "cached_tokens"):
        v = getattr(usage, k, None)
        if isinstance(v, int):
            u[k] = u.get(k, 0) + v
    u["calls"] = u.get("calls", 0) + 1
    read, made = u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0)
    hit = f" cache {100 * read / (read + made + u.get('input_tokens', 0)):.0f}%" if read or made else ""
    twrite(ctx, step, "💰", f"in {getattr(usage, 'input_tokens', '?')} "
                            f"out {getattr(usage, 'output_tokens', '?')}"
                            f"{hit} | run total out {u.get('output_tokens', 0)}")


def twrite(ctx: RunContext, step: int, icon: str, text: str) -> None:
    ctx.trace.write(f"\n**[{step}] {icon}** {text[:350]}\n")
    ctx.trace.flush()


def finish(ctx: RunContext, submitted_ok: bool, why: str = "") -> None:
    """`why` says how the loop actually ended. It used to always claim the step budget
    had run out, which sent a reader looking for a run that went the distance when in
    fact it had stopped less than halfway through on empty turns."""
    t = ctx.step_started
    if t:
        # wall clock per turn. Tokens said what a run cost and nothing said how
        # long it took, which is the axis a local model actually differs on.
        ctx.usage["seconds_per_step"] = [round(b - a, 1) for a, b in zip(t, t[1:])]
        ctx.usage["seconds_total"] = round(t[-1] - t[0], 1)
    if ctx.usage:
        (ctx.out_dir / "usage.json").write_text(
            json.dumps(ctx.usage, indent=2), encoding="utf-8")
        ctx.trace.write(f"\n\n## token usage\n```\n{json.dumps(ctx.usage, indent=2)}\n```\n")
    ctx.trace.close()
    ctx.graph.save(ctx.out_dir)  # keep the partial network even when the run does not finish
    note(ctx.out_dir, finished_at=now(), outcome=why or ("submitted" if submitted_ok else "loop ended"),
         model_served=ctx.served)
    if ctx.graph.nodes and ctx.overview_path:
        # annotated picture of what was extracted — the artifact a reader (and the
        # coordinate-accuracy measurement) actually looks at
        overlay.save(ctx.out_dir, ctx.graph.to_dict(), ctx.overview_path, ctx.src.full.size)
    if submitted_ok:
        print(f"✅ done: {ctx.out_dir/'network.json'}  ({ctx.graph.summary()}; "
              f"trace: {ctx.out_dir/'trace.md'})")
    else:
        print(f"⚠ no validated submission — {why or 'loop ended'}. Partial network kept "
              f"({ctx.graph.summary()}). See trace: {ctx.out_dir/'trace.md'}")


# ─────────────────── driver 1: Anthropic (Claude) ───────────────────
def run_anthropic(image: Path, prompt_file: Path, out_dir: Path,
                  model: str, client=None, max_steps: int = MAX_STEPS,
                  max_nudges: int = MAX_NUDGES, revise: dict | None = None) -> bool:
    """Direct Claude driver. thinking=adaptive -> the same deep-thinking behavior as
    Claude Code. With tool use, the response content (thinking blocks included) must be
    passed back verbatim on the next turn — handled in the loop below."""
    import anthropic
    client = client or anthropic.Anthropic()
    ctx = prepare(image, prompt_file, out_dir)
    seed(ctx, revise)
    record_start(ctx, image, prompt_file, "anthropic", model, max_steps, max_nudges)

    def image_block(im: Image.Image) -> dict:
        return {"type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": to_b64_png(im)}}

    messages: list = [{"role": "user", "content": [image_block(ctx.overview),
                                                   {"type": "text", "text": ctx.kickoff}]}]
    submitted_ok = False
    nudges = 0
    step = 0
    why = f"the {max_steps}-step budget ran out"

    try:
        for step in range(1, max_steps + 1):
            ctx.step_started.append(time.monotonic())
            gone = prune_images(messages, KEEP_IMAGES)
            if gone:
                twrite(ctx, step, "✂", f"dropped {gone} superseded image(s) from the context")
            mark_cache(messages)  # after prune, so markers land on what is actually sent
            resp = client.messages.create(
                model=model, max_tokens=ANTHROPIC_MAX_TOKENS, timeout=3600.0,
                thinking={"type": "adaptive", "display": "summarized"},
                # 4th breakpoint: tools + system are the stable prefix of every request
                system=[{"type": "text", "text": ctx.system,
                         "cache_control": {"type": "ephemeral"}}],
                tools=tools_anthropic(), messages=messages,
            )
            served(ctx, resp)
            account(ctx, step, getattr(resp, "usage", None))
            messages.append({"role": "assistant", "content": resp.content})  # verbatim, thinking included

            for b in resp.content:
                if b.type == "thinking" and b.thinking:
                    twrite(ctx, step, "🧠", b.thinking)
                elif b.type == "text" and b.text:
                    twrite(ctx, step, "💬", b.text)
                elif b.type == "tool_use":
                    twrite(ctx, step, f"🔧 {b.name}", json.dumps(b.input, ensure_ascii=False)[:300])

            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                if resp.stop_reason == "end_turn":
                    # clean stop without submitting -> nudge up to MAX_NUDGES (cost protection)
                    if nudges >= max_nudges:
                        why = (f"the model stopped without calling a tool {max_nudges + 1} "
                               f"times, at step {step} of {max_steps}")
                        break
                    nudges += 1
                    twrite(ctx, step, "⏩", f"stopped without submitting -> nudge {nudges}/{max_nudges}")
                    messages.append({"role": "user", "content": NUDGE_MSG})
                    continue
                # output-cap truncation: a conversation ending on an assistant turn is rejected
                # (400) by the Claude API, so insert a user turn and continue.
                twrite(ctx, step, "✂", f"response cut off ({resp.stop_reason}) -> asked to continue")
                messages.append({"role": "user", "content": CONTINUE_MSG})
                continue

            results = []
            for tu in tool_uses:
                o = execute_tool(ctx, tu.name, tu.input, step)
                submitted_ok = submitted_ok or o.submitted
                twrite(ctx, step, "⛔" if o.is_error else "↩️", o.note)  # tool results into the trace
                content = ([image_block(o.image), {"type": "text", "text": o.note}]
                           if o.image is not None else o.note)
                results.append({"type": "tool_result", "tool_use_id": tu.id,
                                "content": content, "is_error": o.is_error})
            messages.append({"role": "user", "content": results})

            if submitted_ok:
                twrite(ctx, step, "✅", f"graph check passed -> network saved ({ctx.graph.summary()})")
                why = "submitted"
                break
    except BaseException as exc:   # noqa: BLE001 — see finish(): the partial run is the point
        why = f"the run stopped at step {step} on {type(exc).__name__}: {exc}"
        raise
    finally:
        # A provider error used to lose the whole run: finish() never ran, so the partial
        # network was never written and the annotated picture never drawn. The v3
        # clean-room run hit two 529s before it completed — an exception here is an
        # ordinary event, not an impossible one.
        finish(ctx, submitted_ok, why)
    return submitted_ok


# ─────────────────── driver 2: OpenAI, Responses API ───────────────────
def _responses_usage(u):
    """Responses usage -> the flat attribute names account() already reads.

    input_tokens there INCLUDES the cached prefix, while account() (written against
    Anthropic) expects input_tokens to be the uncached remainder — so the cached count
    is subtracted out, and the cache-hit line in the trace means the same thing on both
    providers instead of quietly reading 0%.
    """
    if u is None:
        return None
    cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
    return SimpleNamespace(input_tokens=(getattr(u, "input_tokens", 0) or 0) - cached,
                           output_tokens=getattr(u, "output_tokens", 0) or 0,
                           cache_read_input_tokens=cached)


def run_openai_responses(image: Path, prompt_file: Path, out_dir: Path,
                         model: str, client=None, max_steps: int = MAX_STEPS,
                         max_nudges: int = MAX_NUDGES, revise: dict | None = None) -> bool:
    """GPT driver for the Responses API — the only door the 5.6 models will take tool
    calls through. `chat/completions` rejects tools together with reasoning on them:
    "use /v1/responses or set reasoning_effort to 'none'", and dropping reasoning is
    what the comparison against Opus 5 exists to keep.

    The tools, the graph, the trace and the accounting are run_anthropic's; the
    envelope differs:

      request      input=[...], with the system prompt as the first item
      reply        resp.output, a LIST of items
      tool call    item type "function_call"
      tool result  {"type": "function_call_output", ...}, text only — an image rides
                   the next user turn
      reasoning    comes back as its own item and must be echoed back, or the model
                   re-derives its plan from scratch every step

    store=False keeps the conversation ours rather than the server's — the harness
    resends a pruned history on purpose (prune_images), which is also what makes the
    cache-hit number comparable to the Anthropic run.
    """
    import openai
    client = client or openai.OpenAI()
    gen_kwargs = {"max_output_tokens": OPENAI_MAX_TOKENS,
                  "reasoning": {"effort": OPENAI_REASONING_EFFORT}}
    ctx = prepare(image, prompt_file, out_dir)
    seed(ctx, revise)
    record_start(ctx, image, prompt_file, "openai-responses", model, max_steps, max_nudges)

    def image_part(im: Image.Image) -> dict:
        return {"type": "input_image", "detail": "high",
                "image_url": f"data:image/png;base64,{to_b64_png(im)}"}

    tools = [{"type": "function", "name": t["name"], "description": t["description"],
              "parameters": t["input_schema"]} for t in tools_anthropic()]

    items: list = [
        {"role": "system", "content": ctx.system},
        {"role": "user", "content": [{"type": "input_text", "text": ctx.kickoff},
                                     image_part(ctx.overview)]},
    ]
    submitted_ok = False
    nudges = 0
    step = 0
    why = f"the {max_steps}-step budget ran out"

    try:
        for step in range(1, max_steps + 1):
            ctx.step_started.append(time.monotonic())
            gone = prune_images(items, KEEP_IMAGES)
            if gone:
                twrite(ctx, step, "✂", f"dropped {gone} superseded image(s) from the context")
            resp = client.responses.create(
                model=model, input=items, tools=tools, store=False,
                include=["reasoning.encrypted_content"],   # store=False: else it is not returned
                **gen_kwargs,
            )
            served(ctx, resp)
            account(ctx, step, _responses_usage(getattr(resp, "usage", None)))
            # every item back verbatim — reasoning included, or the plan restarts each step
            items += [o.model_dump(exclude_none=True) for o in resp.output]

            calls = [o for o in resp.output if getattr(o, "type", "") == "function_call"]
            for o in resp.output:
                if getattr(o, "type", "") == "message":
                    said = " ".join(c.text for c in o.content if getattr(c, "type", "") == "output_text")
                    if said:
                        twrite(ctx, step, "💬", said)
            for tc in calls:
                twrite(ctx, step, f"🔧 {tc.name}", tc.arguments[:300])

            if not calls:
                if resp.status == "incomplete":
                    # output cap hit mid-turn; reasoning shares that cap, so this is ordinary
                    twrite(ctx, step, "✂", "response cut off -> asked to continue")
                    items.append({"role": "user", "content": [{"type": "input_text", "text": CONTINUE_MSG}]})
                elif nudges >= max_nudges:
                    why = (f"the model stopped without calling a tool {max_nudges + 1} "
                           f"times, at step {step} of {max_steps}")
                    break
                else:
                    nudges += 1
                    twrite(ctx, step, "⏩", f"stopped without submitting -> nudge {nudges}/{max_nudges}")
                    items.append({"role": "user", "content": [{"type": "input_text", "text": NUDGE_MSG}]})
                continue

            pending_images: list[tuple[str, Image.Image]] = []
            for tc in calls:
                try:
                    args = json.loads(tc.arguments)
                except json.JSONDecodeError as e:
                    items.append({"type": "function_call_output", "call_id": tc.call_id,
                                  "output": f"failed to parse arguments JSON: {e}. Call again."})
                    continue
                o = execute_tool(ctx, tc.name, args, step)
                submitted_ok = submitted_ok or o.submitted
                twrite(ctx, step, "⛔" if o.is_error else "↩️", o.note)
                text = o.note + ("" if o.image is None else " (image attached in the next user message)")
                items.append({"type": "function_call_output", "call_id": tc.call_id, "output": text})
                if o.image is not None:
                    pending_images.append((o.note, o.image))

            if pending_images:   # a tool result carries text only -> images ride a user turn
                content: list = []
                for note, im in pending_images:
                    content.append({"type": "input_text", "text": note})
                    content.append(image_part(im))
                items.append({"role": "user", "content": content})

            if submitted_ok:
                twrite(ctx, step, "✅", f"graph check passed -> network saved ({ctx.graph.summary()})")
                why = "submitted"
                break
    except BaseException as exc:   # noqa: BLE001 — see finish(): the partial run is the point
        why = f"the run stopped at step {step} on {type(exc).__name__}: {exc}"
        raise
    finally:
        finish(ctx, submitted_ok, why)
    return submitted_ok


DRIVERS = {"anthropic": run_anthropic, "openai-responses": run_openai_responses}
