"""Draw the network the model built on top of the source drawing.

This is what makes the expert's job cheap. Verifying a list of node ids means holding
the drawing in your head and mapping ids onto it one by one; verifying a picture drawn
over the drawing is a glance. Text is read serially, a diagram is taken in at once —
and an engineer recognises a bay as a pattern, not as a list of elements.

Shape carries the element kind, outline colour carries review state (pending vs
expert-approved), so a reviewer sees both "what does it think this is" and "what have
I already signed off" in the same look.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

# fill colour per element kind — distinguishable in the small overview render
KIND_COLOR = {
    "terminal":    "#16a34a",   # green — a line crossing the edge of the drawing
    "bus":         "#111827",   # near-black — busbar
    "breaker":     "#e11d48",   # red — the protection devices an engineer checks first
    "disconnect":  "#f59e0b",   # amber
    "transformer": "#2563eb",   # blue
    "junction":    "#6b7280",   # grey — no equipment of its own
    # kinds retired from the model's vocabulary, still coloured (see graph.KINDS)
    "line":        "#0891b2",
    "deadend":     "#78350f",   # brown — a structure, not a device
}
PENDING_OUTLINE = "#ff2d55"     # not yet reviewed — wants the expert's eye
APPROVED_OUTLINE = "#14532d"    # expert-approved
SELECTED_OUTLINE = "#0ea5e9"    # currently selected on the canvas
EDGE_PENDING = "#ff2d55"
EDGE_APPROVED = "#1f2937"
REGION_PALETTE = ["#e11d48", "#2563eb", "#16a34a", "#d97706", "#9333ea", "#0891b2", "#db2777"]


_TTF: str | None = None


def _font(px: int):
    """A font that scales with the image. Pillow's bundled default is a fixed ~11px
    bitmap, which is unreadable once a crop is 2000 wide — and unreadable axis numbers
    would defeat the whole purpose of drawing them."""
    global _TTF
    if _TTF is None:
        try:
            import matplotlib
            from pathlib import Path
            p = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
            _TTF = str(p) if p.exists() else ""
        except Exception:
            _TTF = ""
    if _TTF:
        try:
            return ImageFont.truetype(_TTF, px)
        except Exception:
            pass
    return ImageFont.load_default()


_NICE = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000)


def _step(span: float, lines: int) -> int:
    """A round gridline interval giving roughly `lines` lines across the view."""
    raw = span / max(1, lines)
    return next((s for s in _NICE if s >= raw), _NICE[-1])


def ruler(im: Image.Image, view: list | tuple, lines: int = 8) -> Image.Image:
    """Draw a coordinate grid on `im`, labelled in BASE-RENDER pixels.

    The labels do not change with magnification: a crop carries the same numbers that
    region has on the whole sheet, only spaced further apart. That is the point. It
    turns a position into something the model READS off the picture instead of
    estimating, and it removes the need for any per-image coordinate frame — which is
    where the two worst failures came from. Naming the wrong frame put a whole network
    in the wrong third of a drawing; judging a fraction of a frame twice as tall as the
    bay it was named after put five breakers a bay below where they belong. Neither is
    expressible once a position is just a number you can look up.
    """
    d = ImageDraw.Draw(im, "RGBA")
    vx0, vy0, vx1, vy1 = view
    sx = im.width / float(vx1 - vx0)
    step = _step(vx1 - vx0, lines)
    f = _font(max(11, int(im.width / 90)))
    grid, ink = (37, 99, 235, 70), (30, 64, 175, 255)

    def label(px: float, py: float, text: str) -> None:
        bb = d.textbbox((0, 0), text, font=f)
        d.rectangle([px, py, px + (bb[2] - bb[0]) + 4, py + (bb[3] - bb[1]) + 4],
                    fill=(255, 255, 255, 220))
        d.text((px + 2, py + 2 - bb[1]), text, font=f, fill=ink)

    first = lambda v: int(-(-v // step) * step)          # first multiple of step >= v
    for bx in range(first(vx0), int(vx1) + 1, step):
        px = (bx - vx0) * sx
        d.line([(px, 0), (px, im.height)], fill=grid, width=1)
        label(px + 2, 2, str(bx))
    for by in range(first(vy0), int(vy1) + 1, step):
        py = (by - vy0) * sx
        d.line([(0, py), (im.width, py)], fill=grid, width=1)
        label(2, py + 2, str(by))
    return im


def _glyph(d: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, r: float,
           fill: str, outline: str, w: int) -> None:
    if kind == "bus":                       # busbar: a short thick bar
        d.rectangle([cx - r * 1.8, cy - r * 0.45, cx + r * 1.8, cy + r * 0.45],
                    fill=fill, outline=outline, width=w)
    elif kind in ("breaker", "disconnect"):  # switching devices: square (open for disconnect)
        box = [cx - r, cy - r, cx + r, cy + r]
        d.rectangle(box, fill=(fill if kind == "breaker" else None), outline=outline, width=w)
        if kind == "disconnect":
            d.line([cx - r, cy + r, cx + r, cy - r], fill=fill, width=w)
    elif kind == "transformer":              # two interlocking windings
        d.ellipse([cx - r, cy - r, cx + r * 0.6, cy + r], outline=fill, width=w + 1)
        d.ellipse([cx - r * 0.6, cy - r, cx + r, cy + r], outline=outline, width=w)
    elif kind == "terminal":                 # diamond — deliberately direction-free
        d.polygon([(cx, cy - r), (cx + r, cy),
                   (cx, cy + r), (cx - r, cy)], fill=fill, outline=outline)
    elif kind == "junction":
        d.ellipse([cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5], fill=fill, outline=outline)
    elif kind == "deadend":                  # a tower: two splayed legs under a crossarm
        d.line([cx - r, cy + r, cx, cy - r], fill=outline, width=w)
        d.line([cx + r, cy + r, cx, cy - r], fill=outline, width=w)
        d.line([cx - r * 0.75, cy - r * 0.25, cx + r * 0.75, cy - r * 0.25], fill=fill, width=w)
    else:                                    # line and anything else
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=w)


def draw(im: Image.Image, graph: dict, base_size: tuple[int, int] | list[int],
         regions: list | None = None, labels: bool = True,
         view: list | None = None, highlight: set | None = None) -> Image.Image:
    """Return a copy of `im` with the graph drawn on it.

    `graph` is NetworkGraph.to_dict(); its coordinates are base-render pixels. `im` may
    be the downscaled overview (view=None) or a magnified crop of the drawing, in which
    case `view` is that crop's box in base pixels and coordinates are mapped into it.
    """
    out = im.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    vx0, vy0, vx1, vy1 = view or (0, 0, base_size[0], base_size[1])
    sx = out.width / float(vx1 - vx0)
    to_view = lambda x, y: ((x - vx0) * sx, (y - vy0) * sx)
    r = max(4.0, out.width / 220.0)          # glyph radius, proportional to the view
    w = max(1, int(out.width / 900))

    for i, box in enumerate(regions or []):
        c = REGION_PALETTE[i % len(REGION_PALETTE)]
        x0, y0 = to_view(box[0], box[1])
        x1, y1 = to_view(box[2], box[3])
        d.rectangle([x0, y0, x1, y1], outline=c, width=w * 3)
        tag = max(18, out.width // 60)
        d.rectangle([x0, y0, x0 + tag, y0 + tag], fill=c)
        d.text((x0 + tag * 0.3, y0 + tag * 0.12), str(i + 1), fill="white")

    pos = {n["id"]: to_view(n["x"], n["y"]) for n in graph.get("nodes", [])}

    for e in graph.get("edges", []):         # edges first, so glyphs sit on top
        if e["a"] in pos and e["b"] in pos:
            d.line([pos[e["a"]], pos[e["b"]]],
                   fill=(EDGE_APPROVED if e.get("approved") else EDGE_PENDING),
                   width=w * 2)

    for n in graph.get("nodes", []):
        cx, cy = pos[n["id"]]
        if highlight and n["id"] in highlight:   # selection ring, drawn under the glyph
            d.ellipse([cx - r * 2, cy - r * 2, cx + r * 2, cy + r * 2],
                      outline=SELECTED_OUTLINE, width=max(2, w * 3))
        _glyph(d, n["kind"], cx, cy, r,
               fill=KIND_COLOR.get(n["kind"], "#6b7280"),
               outline=(APPROVED_OUTLINE if n.get("approved") else PENDING_OUTLINE),
               w=w * 2)
        if labels:
            text = n.get("label") or n["id"]
            tx, ty = cx + r * 1.4, cy - r
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):   # white halo, so labels stay
                d.text((tx + dx, ty + dy), text, fill="#ffffff")  # readable over dark linework
            d.text((tx, ty), text, fill="#111827")
    return out


def save(out_dir, graph: dict, overview_path, base_size, name: str = "network_overlay.png"):
    """Write the annotated picture next to the network files — the evidence a reader
    (or a coordinate-accuracy measurement) actually looks at."""
    im = Image.open(overview_path).convert("RGB")
    draw(im, graph, base_size).save(out_dir / name)
