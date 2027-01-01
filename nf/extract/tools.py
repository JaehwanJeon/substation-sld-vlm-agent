"""Tool schemas and execution — the model's hands.

The model does not write a topology; it *draws* one. Placement and connection go
through graph.NetworkGraph, so structurally impossible statements (an edge to a node
that was never placed, an unknown element kind, a duplicate id) are refused at the
tool boundary and never reach the expert.

Coordinates follow one rule everywhere: **drawing pixels**, origin top-left, the same
numbers at every magnification. Every image the model is shown carries a grid labelled
in those coordinates (overlay.ruler), so a position is read off the picture rather than
estimated against it, and there is nothing to convert.

Two layers of machine checking sit here, before the expert is ever disturbed:
  * per-call validation (kinds, ids, endpoints, bounds) — errors bounce back to the
    model for self-correction, since expert attention is the scarce resource;
  * the submission gate — the inventory closed, and graph.check() passing.
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from . import feedback, overlay
from .config import RULER_LINES
from .graph import KINDS, check
from .imaging import do_crop

_KIND_LIST = ", ".join(f"{k} ({v['desc']})" for k, v in KINDS.items())

# ───────────────────────── tool definitions (neutral schema) ─────────────────────────
TOOLS = [
    {
        "name": "crop",
        "description": (
            "Crop and magnify a rectangular region of the source drawing, in drawing pixels "
            "(origin top-left). If the source is a vector PDF the region is re-rendered at the "
            "requested scale, so zooming genuinely adds detail; for a raster source it is "
            "magnification only and adds no detail. The crop carries a grid labelled in the "
            "same drawing pixels, so a position read here is the position you place with."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "x0": {"type": "integer"}, "y0": {"type": "integer"},
                "x1": {"type": "integer"}, "y1": {"type": "integer"},
                "scale": {"type": "number", "description": "magnification (default 2.0)"},
                "why": {"type": "string", "description": "why you are viewing this region (for the log)"},
            },
            "required": ["x0", "y0", "x1", "y1"],
        },
    },
    {
        "name": "place_node",
        "description": (
            "Place one element where you see it in the drawing. x and y are drawing pixels — "
            "READ THEM OFF THE GRID drawn on every image you are shown. The grid is labelled "
            "in these same coordinates at every magnification, so a position read from a "
            "magnified crop and the same position read from the whole sheet are the same two "
            "numbers. Do not estimate and do not convert. Allowed kinds: " + _KIND_LIST
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(KINDS)},
                "x": {"type": "number", "description": "drawing pixel, read off the grid"},
                "y": {"type": "number", "description": "drawing pixel, read off the grid"},
                "label": {"type": "string", "description": "the label printed on the drawing, e.g. '52-212'"},
                "id": {"type": "string", "description": "optional id; auto-assigned (n1, n2, ...) if omitted"},
                # A device carries no printed voltage of its own — the drawing labels the
                # AREA (500 kV switchyard, 230 kV yard, 27.6 kV area) and every device inside
                # inherits it. Asking only for what is printed beside the element left every
                # breaker and disconnect blank, which is the pair (kind, voltage) the fragility
                # tables are keyed on. A transformer is the one element that belongs to no
                # single area, so it stays blank rather than being forced to pick a side.
                "voltage_kv": {"type": "number", "description":
                    "the voltage level of the area this element stands in. The drawing labels "
                    "each area with its level; use that level for every element inside the area, "
                    "whether or not the level is printed next to the element itself. An element "
                    "that joins two areas — a transformer — belongs to neither, so leave it blank."},
            },
            "required": ["kind", "x", "y"],
        },
    },
    {
        "name": "connect",
        "description": (
            "Connect two elements that are joined by a conductor in the drawing. Both must "
            "already be placed — an edge to an id that does not exist is rejected. Connect only "
            "what you can trace on the drawing, not what you assume from the configuration. "
            "Available in the wiring phase, after the inventory is complete."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a", "b"],
        },
    },
    {
        "name": "start_wiring",
        "description": (
            "Declare the inventory complete and move to the wiring phase, after which you may "
            "connect elements but no longer place them. Call this only once you have swept the "
            "whole drawing and placed every element you can see; you cannot go back."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "note": {"type": "string",
                         "description": "what you placed, and anything you suspect you may have missed"},
            },
            "required": ["note"],
        },
    },
    {
        "name": "edit_network",
        "description": (
            "Correct what you have drawn — after seeing your own work drawn back to you. "
            "op: 'update' (change label/kind/voltage of a node), "
            "'move' (put a node where it actually belongs — give x/y in drawing pixels read "
            "off the grid, exactly like place_node; this is how you fix a glyph that is not "
            "sitting on its symbol, and it keeps the element's id and its connections), "
            "'remove_node' (delete a node and its edges), 'disconnect' (delete one edge)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["update", "move", "remove_node", "disconnect"]},
                "id": {"type": "string", "description": "target node id (update / move / remove_node)"},
                "a": {"type": "string", "description": "endpoint (disconnect)"},
                "b": {"type": "string", "description": "endpoint (disconnect)"},
                "x": {"type": "number", "description": "move: drawing pixel, read off the grid"},
                "y": {"type": "number", "description": "move: drawing pixel, read off the grid"},
                "label": {"type": "string"},
                "kind": {"type": "string", "enum": list(KINDS)},
                "voltage_kv": {"type": "number"},
            },
            "required": ["op"],
        },
    },
    {
        "name": "view_network",
        "description": (
            "See what you have drawn, over the drawing itself: your elements are drawn on "
            "the region you name, so you can check each glyph against the symbol underneath "
            "it and move any that missed. Give the region as [x0,y0,x1,y1] in drawing pixels; "
            "omit it to see the last region you worked in. Ask for a tight region — a view of "
            "the whole sheet shows every symbol too small to judge, which is the same reason "
            "you crop before placing. Read-only: it changes nothing."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "array", "items": {"type": "integer"},
                           "description": "[x0,y0,x1,y1] in drawing pixels"},
            },
        },
    },
    {
        "name": "review_network",
        "description": (
            "Read back everything you have drawn so far, as a list: every element with its "
            "label, position and how many connections it has, then every connection. Use it "
            "before you close the inventory and before you submit — a picture only ever shows "
            "you one region, so after a few dozen elements this is the only way to see what "
            "you already have and what is still half-wired. It also reports the graph check, "
            "so you can find and fix problems yourself instead of discovering them at "
            "submission. Read-only: it changes nothing."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "submit_network",
        "description": (
            "Finish: hand over the network you have drawn. The harness runs the graph check "
            "(isolated elements, terminal counts, external line terminals) and on failure "
            "returns the reason — fix with edit_network/connect and submit again. report = a "
            "candid account of what you were unsure about and where you would want a second look."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"report": {"type": "string", "description": "full contents of REPORT.md"}},
            "required": ["report"],
        },
    },
]


_REQUIRED = {t["name"]: t["input_schema"].get("required", []) for t in TOOLS}


def tools_anthropic() -> list[dict]:
    return TOOLS


@dataclass
class ToolOutcome:
    note: str
    image: Image.Image | None = None
    is_error: bool = False
    submitted: bool = False


def to_base_px(ctx, x: float, y: float) -> tuple[int, int]:
    """A position is a drawing pixel. There is nothing to convert.

    This replaces a system of named frames and fractions, and the replacement is mostly
    a deletion. Under frames a position meant nothing without knowing which image it
    belonged to, and both of the worst failures were failures of that binding rather
    than of perception: fractions sent with the wrong frame's id put an entire network
    in the wrong third of a drawing, and fractions judged against a frame twice as tall
    as the bay it had been named after put five breakers a bay below where they belong.
    With a grid drawn on every image in these same coordinates, a position is read off
    the picture instead of estimated against it, and neither failure can be expressed.
    """
    W, H = ctx.src.full.size
    if not (0 <= x <= W and 0 <= y <= H):
        raise ValueError(f"({x},{y}) is outside the drawing, which is {W}x{H} pixels. "
                         f"Coordinates are drawing pixels — read them off the grid on the "
                         f"image, they are not fractions.")
    return round(x), round(y)


def to_box(ctx, region) -> list[int] | None:
    """A region is four drawing pixels, clamped to the drawing. Nonsense is refused here.

    The crop tool clamps what it is given; view_network takes a box the model types by
    hand, and feedback.view crops (clamping internally) and then draws the network using
    the box AS GIVEN — so an unclamped region reaching past the edge of the sheet would
    squeeze every glyph toward one corner and mislabel the grid.
    """
    if region is None:
        return None
    try:
        x0, y0, x1, y1 = (int(v) for v in region)
    except (TypeError, ValueError):
        raise ValueError(f"region must be four numbers [x0,y0,x1,y1] in drawing pixels, "
                         f"not {region!r}")
    W, H = ctx.src.full.size
    x0, x1 = max(0, min(x0, W)), max(0, min(x1, W))
    y0, y1 = max(0, min(y0, H)), max(0, min(y1, H))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"region {list(region)} is empty once clamped to the drawing, which is "
                         f"{W}x{H} pixels. Give [x0,y0,x1,y1] with x1>x0 and y1>y0, read off "
                         f"the grid.")
    return [x0, y0, x1, y1]


def _phase_error(ctx, name: str) -> ToolOutcome | None:
    """Inventory before wiring. The model sweeps the drawing placing every element
    first, and only then may it connect anything.

    This is not tidiness. Drawing region by region cannot express a connection whose
    other end lives in a region not yet visited — a transformer's far winding, a busbar
    spanning two crops — so the model is pushed either to invent a placeholder or to
    quietly drop the link. With every element placed first, every connection is
    expressible when it is read.
    """
    if ctx.phase == "inventory" and name == "connect":
        return ToolOutcome(note=(
            "Not yet: this is the inventory phase, so place every element you can see first. "
            "Connections come after — that way a link whose other end is in a region you have "
            "not read yet is still expressible when you get there. Call start_wiring when the "
            "whole drawing has been swept."), is_error=True)
    # Placing during wiring is NOT refused. In the first canvas run the model realised
    # mid-wiring that it had never marked the incoming supplies and tried to add them;
    # the lock refused, so the network ended with no terminals and could never pass the
    # gate. Refusing a correct realisation is worse than allowing a marked exception —
    # the addition is flagged late for the expert instead.
    return None


def execute_tool(ctx, name: str, args: dict, step: int) -> ToolOutcome:
    """Shared tool execution. Errors never kill the loop — they are returned to the
    model. The phase order and the submission gate are enforced here."""
    g = ctx.graph
    # Models occasionally emit a tool name with stray invisible characters (gemma4 sent
    # "\u00a0connect" twice in one run, burning a step each time). Punishing that teaches
    # nothing — normalise and move on.
    name = name.strip().strip("\u00a0\u200b\ufeff").strip()
    try:
        wrong_phase = _phase_error(ctx, name)
        if wrong_phase:
            return wrong_phase

        if name == "crop":
            c, note = do_crop(ctx.src, args)
            W, H = ctx.src.full.size
            box = [max(0, int(args["x0"])), max(0, int(args["y0"])),
                   min(W, int(args["x1"])), min(H, int(args["y1"]))]
            overlay.ruler(c, box, RULER_LINES)
            p = ctx.crops_dir / f"s{step}_{box[0]}_{box[1]}.png"
            c.save(p)
            ctx.last_crop = str(p.resolve())
            ctx.last_crop_region = box
            return ToolOutcome(note=f"{note} — the grid on it is labelled in drawing pixels, "
                                    f"the same coordinates you place with.", image=c)

        if name == "place_node":
            bx, by = to_base_px(ctx, float(args["x"]), float(args["y"]))
            late = ctx.phase == "wiring"
            n = g.place(kind=args["kind"], x=bx, y=by, label=args.get("label", ""),
                        node_id=args.get("id"), voltage_kv=args.get("voltage_kv"),
                        step=step, region=ctx.last_crop_region, late=late)
            g.save(ctx.out_dir)
            flag = (" Flagged as a late addition for the expert, since the inventory was already "
                    "closed — say why in your report." if late else "")
            return ToolOutcome(note=f"placed {n.id} ({n.kind}"
                                    f"{', ' + n.label if n.label else ''}) at ({bx},{by}). "
                                    f"{g.summary()}{flag}")

        if name == "connect":
            e = g.connect(str(args["a"]), str(args["b"]), step=step, region=ctx.last_crop_region)
            g.save(ctx.out_dir)
            return ToolOutcome(note=f"connected {e.a} — {e.b}. {g.summary()}")

        if name == "edit_network":
            op = args["op"]
            if op == "remove_node":
                dropped = g.remove(str(args["id"]))
                note = f"removed {args['id']} and {dropped} edge(s). {g.summary()}"
            elif op == "disconnect":
                g.disconnect(str(args["a"]), str(args["b"]))
                note = f"disconnected {args['a']} — {args['b']}. {g.summary()}"
            elif op == "move":
                if args.get("x") is None or args.get("y") is None:
                    return ToolOutcome(note="move needs x and y: the drawing pixels where the "
                                            "element belongs, read off the grid.", is_error=True)
                bx, by = to_base_px(ctx, float(args["x"]), float(args["y"]))
                n = g.nodes.get(str(args["id"]))
                if n is None:
                    raise ValueError(f"no such node {args['id']!r}. Existing ids: {g.id_hint()}")
                was = (n.x, n.y)
                g.update(n.id, x=bx, y=by)
                n.region = ctx.last_crop_region or n.region
                note = f"moved {n.id} from base pixel ({was[0]},{was[1]}) to ({bx},{by})."
            else:
                nid = str(args["id"])
                if nid not in g.nodes:
                    raise ValueError(f"no such node {nid!r}. Existing ids: {g.id_hint()}")
                n = g.update(nid, label=args.get("label"), kind=args.get("kind"),
                             voltage_kv=args.get("voltage_kv"))
                note = (f"updated {n.id}: kind={n.kind} label={n.label!r} "
                        f"voltage_kv={n.voltage_kv}")
            g.save(ctx.out_dir)
            return ToolOutcome(note=note)

        if name == "view_network":
            # The picture the harness used to push after every change. For a model that
            # checks its own work that was the most expensive image in the run, sent
            # whether or not it was wanted, so it is asked for instead.
            box = to_box(ctx, args.get("region") or ctx.last_crop_region)
            if box is None:
                return ToolOutcome(note="No region to show: give one as [x0,y0,x1,y1], or "
                                        "crop somewhere first.", is_error=True)
            if not g.nodes:
                return ToolOutcome(note="Nothing has been drawn yet.", is_error=True)
            return ToolOutcome(note=f"What you have drawn, over drawing pixels {box}. "
                                    f"{feedback.LEGEND} Check each glyph against the symbol "
                                    f"underneath it; fix any that missed with "
                                    f"edit_network(op='move', id=..., x=..., y=...).",
                               image=feedback.view(ctx, box))

        if name == "review_network":
            # Read-only, so it sits outside the phase lock — checking your own work is
            # never the thing to refuse. The verdict rides along because running the
            # check whenever you want, rather than only at the gate, is what let the
            # clean-room subagent arrive at submission already knowing it would pass.
            _, verdict = check(g)
            return ToolOutcome(note=f"{g.listing()}\n\n{verdict}")

        if name == "start_wiring":
            if ctx.phase != "inventory":
                return ToolOutcome(note="Already wiring.", is_error=True)
            if not g.nodes:
                return ToolOutcome(note="Nothing has been placed — there is no inventory to close.",
                                   is_error=True)
            ctx.phase = "wiring"
            return ToolOutcome(note=f"Inventory closed with {len(g.nodes)} element(s). Now connect "
                                    f"them: sweep the same regions again and trace the conductors.")

        if name == "submit_network":
            if ctx.phase != "wiring":
                return ToolOutcome(note="The network has no connections yet — close the inventory "
                                        "with start_wiring, then connect what you placed.",
                                   is_error=True)
            ok, verdict = check(g)
            if ok:
                g.save(ctx.out_dir)
                (ctx.out_dir / "REPORT.md").write_text(args.get("report", ""), encoding="utf-8")
            return ToolOutcome(note=verdict, is_error=not ok, submitted=ok)

        return ToolOutcome(note=f"unknown tool {name}", is_error=True)
    except ValueError as e:           # deliberate, model-actionable rejections
        return ToolOutcome(note=str(e), is_error=True)
    except KeyError as e:
        # A required field left out of the call used to come back as bare "KeyError: 'op'",
        # which tells the model nothing it can act on — gemma4:26b made the same omission
        # at step 4 and again at step 19 of the same run, because the first refusal taught
        # it nothing. Every other rejection here is written to be acted on; this one was
        # the only hole, and it is the one a weaker model falls into.
        field = e.args[0] if e.args else "?"
        req = ", ".join(_REQUIRED.get(name, [])) or "(none)"
        return ToolOutcome(note=(f"{name} was called without the required field {field!r}. "
                                 f"{name} requires: {req}. Call it again, including {field!r}."),
                           is_error=True)
    except Exception as e:
        return ToolOutcome(note=f"{type(e).__name__}: {e}", is_error=True)
