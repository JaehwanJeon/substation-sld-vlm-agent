"""What the model looks at: base render, overview downscale, and the crop tool.

For vector PDFs a crop is re-rendered from the source at higher dpi (real added
detail); for raster sources it is PIL interpolation. Both paths report which one
ran, so a trace reader can tell whether a zoom actually gained information.
"""
from __future__ import annotations

import base64
import io
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .config import BASE_DPI, CROP_MAX_SIDE

Image.MAX_IMAGE_PIXELS = None  # allow large SLD renders (300dpi NKW52 = 156MP)


@dataclass
class Source:
    """What the crop tool operates on. `full` is the BASE_DPI render (= coordinate system)."""
    full: Image.Image
    pdf: Path | None    # source PDF path if any (for region re-render); None for raster input
    work: Path          # scratch dir for re-renders


def render_if_pdf(path: Path, work: Path, dpi: int = BASE_DPI) -> Path:
    """Render page 1 of a PDF to PNG via pdftoppm (rotation auto-applied). Raster passes through."""
    if path.suffix.lower() != ".pdf":
        return path
    work.mkdir(parents=True, exist_ok=True)
    stem = work / "full"
    subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", "1", "-l", "1",
                    str(path), str(stem)], check=True)
    pngs = sorted(work.glob("full-*.png"))
    if not pngs:
        sys.exit("pdftoppm produced no PNG.")
    return pngs[0]


def to_b64_png(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return base64.standard_b64encode(buf.getvalue()).decode()


def do_crop(src: Source, a: dict) -> tuple[Image.Image, str]:
    """Crop a region. For PDF sources, re-render just that region at high dpi (real
    added detail); for raster sources, PIL interpolation (as in the original runs)."""
    W, H = src.full.size
    x0, y0 = max(0, int(a["x0"])), max(0, int(a["y0"]))
    x1, y1 = min(W, int(a["x1"])), min(H, int(a["y1"]))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"empty crop region: ({x0},{y0},{x1},{y1}) — coordinates are within 0..{W} x 0..{H}")
    w, h = x1 - x0, y1 - y0
    s_req = float(a.get("scale", 2.0))
    s_eff = min(s_req, CROP_MAX_SIDE / max(w, h))  # keep the long edge under the cap

    if src.pdf is not None:
        dpi = max(1, int(BASE_DPI * s_eff))  # floor: rounding up could exceed the cap
        s_eff = dpi / BASE_DPI  # re-anchor the scale to the integer dpi
        px = lambda v: int(v * s_eff)
        out = src.work / "region"
        subprocess.run(["pdftoppm", "-png", "-f", "1", "-l", "1", "-singlefile",
                        "-r", str(dpi),
                        "-x", str(px(x0)), "-y", str(px(y0)),
                        "-W", str(max(1, px(x1) - px(x0))), "-H", str(max(1, px(y1) - px(y0))),
                        str(src.pdf), str(out)], check=True)
        c = Image.open(out.with_suffix(".png")).convert("RGB")
        how = f"PDF re-render at {dpi}dpi"
    else:
        c = src.full.crop((x0, y0, x1, y1))
        if s_eff != 1.0:
            c = c.resize((max(1, round(w * s_eff)), max(1, round(h * s_eff))))
        how = "raster interpolation"

    note = (f"crop ({x0},{y0},{x1},{y1}) @ scale {s_eff:.2f} -> {c.width}x{c.height} px ({how})"
            + (f" [requested scale {s_req:g} reduced to fit the {CROP_MAX_SIDE}px cap]" if s_eff < s_req else ""))
    return c, note
