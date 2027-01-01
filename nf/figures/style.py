"""The manuscript's figure style, and the glyphs the graphs are drawn with.

The figure scripts take their sizes, fonts and symbols from here, so each is set in one
place. Two rc sets: RC_PLOTS for the figures with axes of their own (the curves, the
tree), RC_ON_DRAWING for the figures drawn over a one-line diagram (topology, paths).

The glyph language is the canvas's (nf.extract.overlay): bar = bus, filled square =
breaker, open square with a diagonal = disconnect, two interlocking circles =
transformer, diamond = terminal, small dot = junction. Fill colours are
overlay.KIND_COLOR; outlines are the approved colour unless a figure asks for another.
"""
from __future__ import annotations

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Polygon, Rectangle
from PIL import Image

from nf.extract import overlay

TEXT_WIDTH = 390 / 72              # the manuscript's text width, in inches
BODY_PT = 8.5
PANEL_LETTER_PT = 10
RC_PLOTS = {
    "text.usetex": False,
    "font.family": "serif",
    "font.serif": ["DejaVu Serif"],
    "font.size": BODY_PT,
    "axes.titlesize": BODY_PT,
    "axes.labelsize": BODY_PT,
    "xtick.labelsize": BODY_PT,
    "ytick.labelsize": BODY_PT,
    "legend.fontsize": BODY_PT,
    "axes.grid": False,
    "lines.linewidth": 1.5,
    "svg.fonttype": "none",
}
RC_ON_DRAWING = {"text.usetex": False, "font.family": "serif", "font.size": BODY_PT,
                 "svg.fonttype": "none"}
ICE_XTICKS = [1, 2, 3, 4]
PROB_YTICKS = [0.0, 0.25, 0.5, 0.75, 1.0]

BG_STRENGTH = 0.50                 # grey-scale drawing behind a graph: 0 = white, 1 = full
OUTLINE = overlay.APPROVED_OUTLINE
EDGE = overlay.EDGE_APPROVED
# The canvas no longer colours the retired directed kinds; the archived v5 runs drawn
# here still carry them, in the colours the canvas gave them.
RETIRED_KIND_COLOR = {"source": "#16a34a", "sink": "#9333ea"}


def panel_heading(ax, letter: str, title: str) -> None:
    ax.text(0, 1.03, letter, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=PANEL_LETTER_PT, fontweight="bold")
    ax.annotate(title, xy=(0, 1.03), xycoords="axes fraction", xytext=(20, 0),
                textcoords="offset points", ha="left", va="bottom", fontsize=BODY_PT)


def glyph(ax, kind: str, cx: float, cy: float, r: float, lw: float, gid: str,
          outline: str = OUTLINE) -> None:
    """overlay._glyph in vector form. Data coordinates = base-render pixels."""
    fill = overlay.KIND_COLOR.get(kind) or RETIRED_KIND_COLOR.get(kind, "#6b7280")
    common = dict(gid=gid, zorder=3, linewidth=lw)
    if kind == "bus":
        ax.add_patch(Rectangle((cx - r * 1.8, cy - r * 0.45), r * 3.6, r * 0.9,
                               facecolor=fill, edgecolor=outline, **common))
    elif kind == "breaker":
        ax.add_patch(Rectangle((cx - r, cy - r), 2 * r, 2 * r,
                               facecolor=fill, edgecolor=outline, **common))
    elif kind == "disconnect":
        ax.add_patch(Rectangle((cx - r, cy - r), 2 * r, 2 * r,
                               facecolor="white", edgecolor=outline, **common))
        ax.add_line(Line2D([cx - r, cx + r], [cy + r, cy - r], color=fill,
                           linewidth=lw, gid=gid + "_blade", zorder=3.1))
    elif kind == "transformer":
        ax.add_patch(Circle((cx - r * 0.2, cy), r * 0.8, facecolor="none",
                            edgecolor=fill, linewidth=lw * 1.4, gid=gid, zorder=3))
        ax.add_patch(Circle((cx + r * 0.2, cy), r * 0.8, facecolor="none",
                            edgecolor=outline, linewidth=lw, gid=gid + "_2", zorder=3.1))
    elif kind == "terminal":
        ax.add_patch(Polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                             closed=True, facecolor=fill, edgecolor=outline, **common))
    elif kind == "source":                       # retired, still drawn for archived runs
        ax.add_patch(Polygon([(cx, cy - r), (cx + r, cy + r), (cx - r, cy + r)], closed=True,
                             facecolor=fill, edgecolor=outline, **common))
    elif kind == "sink":
        ax.add_patch(Polygon([(cx, cy + r), (cx + r, cy - r), (cx - r, cy - r)], closed=True,
                             facecolor=fill, edgecolor=outline, **common))
    elif kind == "junction":
        ax.add_patch(Circle((cx, cy), r * 0.5, facecolor=fill, edgecolor=outline, **common))
    else:
        ax.add_patch(Circle((cx, cy), r, facecolor=fill, edgecolor=outline, **common))


def faded(img_rgb: np.ndarray) -> np.ndarray:
    """The drawing in grey, pulled BG_STRENGTH of the way from white toward the ink."""
    grey = np.asarray(Image.fromarray(img_rgb).convert("L"), dtype=float)
    return 255.0 - (255.0 - grey) * BG_STRENGTH
