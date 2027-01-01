"""Draw the model's own work back to it.

The harness could already draw the network over the source drawing, but only ever for
the expert (console) and for the reader (the artifact saved once the run is over). The
model itself worked blind: after placing an element the only thing it got back was a
sentence — `placed n1 (bus, Bus II) in f1 -> base pixel (320,25)` — which merely echoes
arithmetic the harness had just done. Nothing in that string can tell it whether the
point landed on the symbol it meant.

What that costs is visible in benchmark1_gemma_hitl_canvas: thirteen breakers placed on
a 3x4 lattice (x in {0.25,0.35,0.45,0.55}, y in {0.15,0.5,0.85}) — a model laying out a
schematic from memory rather than reading one off the drawing — and the run continued to
the end without anything contradicting it. A human reviewer sees the same mistake in a
second, because a drawing is taken in at once and a coordinate list is read serially.

So the model can ask for the same kind of picture the expert reviews (view_network): its
glyphs drawn over the region it names. The picture carries the same drawing-pixel grid
as every other image, so what the model sees it can also address — reading a position
off the feedback image and passing those two numbers straight to
edit_network(op='move') closes the loop that was open.
"""
from __future__ import annotations

from PIL import Image

from . import overlay
from .config import (FEEDBACK_MAX_SIDE, FEEDBACK_MAX_TOKENS, FEEDBACK_SCALE, RULER_LINES,
                     TOKENS_PER_IMAGE_PIXEL)
from .imaging import do_crop


def view(ctx, box: list[int], highlight: set | None = None,
         scale: float = FEEDBACK_SCALE) -> Image.Image:
    """The network drawn over one region of the source, at a size worth sending.

    Drawn on the crop rather than on the overview on purpose: in the overview a glyph is
    ~12px across, so a placement off by a hundred pixels disappears inside its own
    symbol. Magnified, the same error is unmissable.

    But `scale` is a magnification, not a size, and the region is not always small — a
    region spanning the sheet, magnified, produced the largest and least useful image in
    the run. So the
    requested scale is a ceiling, lowered to whichever of the two config limits binds
    first: cost (area) and the API's long-edge limit constrain different shapes, and a
    flat region can sit inside the token budget while being four times over the pixel
    limit. Tight regions still magnify; wide or flat ones do not.

    The grid goes on last, in drawing pixels, so the picture that shows the model its
    mistake also carries the numbers it needs to correct it.
    """
    w, h = max(1, box[2] - box[0]), max(1, box[3] - box[1])
    # tokens ~= (w*s)*(h*s)/750 = area*s^2/750  ->  s = sqrt(budget / (area/750))
    by_cost = (FEEDBACK_MAX_TOKENS / (w * h * TOKENS_PER_IMAGE_PIXEL)) ** 0.5
    by_edge = FEEDBACK_MAX_SIDE / max(w, h)
    scale = min(scale, by_cost, by_edge)
    im, _ = do_crop(ctx.src, {"x0": box[0], "y0": box[1], "x1": box[2], "y1": box[3],
                              "scale": scale})
    im = overlay.draw(im, ctx.graph.to_dict(), ctx.src.full.size,
                      view=box, highlight=highlight)
    return overlay.ruler(im, box, RULER_LINES)


LEGEND = ("Shape = element kind (bar=bus, square=breaker, crossed square=disconnect, "
          "interlocking circles=transformer, diamond=terminal, small circle=junction). "
          "Outline: red = not reviewed yet, dark green = expert-approved.")
