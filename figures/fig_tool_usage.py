#!/usr/bin/env python3
"""Tool-usage figures, v3: per model panel, a donut of tool shares above the ordered
tool-call sequence, in the method-framework palette.

start_wiring and submit_network are excluded from the shares and from the sequence
cells (percentages use the retained N); the original start_wiring position is marked
once per strip, at the boundary after the retained calls that preceded it.

Reads the saved v1 record (tool_usage_data.json: ordered calls per run; traces are
not re-read) and writes tool_usage_case{1,2}_v3.svg plus tool_usage_v3_data.json.
With --chrome, PNG previews and PDFs are rendered through a headless Chrome binary.
Existing outputs are never overwritten unless --force is given.
"""
import argparse
import json
import math
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

DEFAULT_DATA = Path(__file__).resolve().parent / "data" / "tool_usage_data.json"
EXPECTED_N = {"case1": [287, 357, 288], "case2": [144, 153, 161]}
EXPECTED_RETAINED = {"case1": [285, 355, 286], "case2": [142, 151, 159]}
MODELS = ["claude-opus-5", "gpt-6.1-sol", "claude-sonnet-5"]  # panels (a), (b), (c)
EXCLUDED = ("start_wiring", "submit_network")
MARKER_TOOL, MARKER_NAME = "start_wiring", "Start wiring"

# Fixed ring/legend order and colours for both figures, from the method-framework
# palette (unchanged from v2): light fills for the dominant tools (dark numbers
# inside), darker accents for rare tools so single calls stay visible in the strip.
TOOLS = [
    ("place_node", "Place node", "#f8cbad"),          # peach
    ("connect", "Connect", "#d7e2de"),                # pale sage
    ("crop", "Crop", "#fac658"),                      # gold
    ("view_network", "View network", "#939aa3"),      # blue-gray
    ("review_network", "Review network", "#bd7150"),  # terracotta
    ("edit_network", "Edit network", "#718d83"),      # sage
]
NAME = {t: n for t, n, _ in TOOLS}
COLOR = {t: c for t, _, c in TOOLS}
INK, INK_2, RULE = "#292b2d", "#67605b", "#a9aeab"

# Geometry in pt (1 user unit = 1 pt); 180 mm wide.
PT_PER_MM = 72 / 25.4
FIG_W = 180 * PT_PER_MM
MARGIN, COL_GAP = 5.0, 10.0
COL_W = (FIG_W - 2 * MARGIN - 2 * COL_GAP) / 3
R_OUT, R_IN = 48.0, 18.0
PANEL_Y = 22.0
CY = PANEL_Y + 10 + R_OUT
STRIP_Y, STRIP_H = CY + R_OUT + 14, 11.0
FIG_H = STRIP_Y + STRIP_H + 26
LABEL_STEP = 10.5
FONT = "Times New Roman, Times, Liberation Serif, serif"
LETTER_FONT = "DejaVu Serif"  # panel letters: bold 10 pt, upper left, as in the manuscript figures

# Times-Roman advance widths (1/1000 em) for layout and overlap checks.
TIMES_W = dict(zip("abcdefghijklmnopqrstuvwxyz",
                   (444, 500, 444, 500, 444, 333, 500, 500, 278, 278, 500, 278, 778,
                    500, 500, 500, 500, 333, 389, 278, 500, 500, 722, 500, 500, 444)))
TIMES_W.update(dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                        (722, 667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889,
                         722, 722, 556, 722, 667, 556, 611, 722, 722, 944, 722, 722, 611))))
TIMES_W.update({**dict.fromkeys("0123456789", 500), " ": 250, ".": 250, "%": 833, "(": 333,
                ")": 333, "=": 564, "-": 333})


def text_w(s, size):
    return sum(TIMES_W.get(c, 500) for c in s) * size / 1000


def f(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def luminance(hex_color):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Canvas:
    """SVG fragments plus estimated text boxes for the overlap checks. Text outside
    the donuts is 'free' and must not touch any donut disc."""

    def __init__(self):
        self.parts, self.boxes, self.discs = [], [], []

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size, anchor="start", fill=INK, free=True):
        w = text_w(s, size)
        x0 = x - {"start": 0, "middle": w / 2, "end": w}[anchor]
        self.boxes.append((x0, y - 0.72 * size, x0 + w, y + 0.22 * size, s, free))
        fill_attr = "" if fill == INK else f' fill="{fill}"'
        self.add(f'<text x="{f(x)}" y="{f(y)}" font-size="{size}"{fill_attr} text-anchor="{anchor}">{s}</text>')

    def letter(self, x, y, s):
        # DejaVu Serif Bold is wider than Times; 0.7 em per character bounds it.
        self.boxes.append((x, y - 0.76 * 10, x + 0.7 * 10 * len(s), y + 0.24 * 10, s, True))
        self.add(f'<text x="{f(x)}" y="{f(y)}" font-family="{LETTER_FONT}" font-weight="bold" '
                 f'font-size="10">{s}</text>')


def derive(run):
    """Retained calls, counts and the start-wiring boundary from the saved ordered calls."""
    calls = run["calls"]
    for tool in EXCLUDED:
        assert calls.count(tool) == 1, (run["run_id"], tool)
    start = calls.index(MARKER_TOOL)
    retained = [t for t in calls if t not in EXCLUDED]
    counts = {t: n for t, n in ((t, retained.count(t)) for t, _, _ in TOOLS) if n}
    assert sum(counts.values()) == len(retained) and set(retained) <= set(COLOR), run["run_id"]
    return {
        "panel": run["panel"],
        "run_id": run["run_id"],
        "model_id": run["model_id"],
        "n_calls_original": run["n_calls"],
        "n_calls_retained": len(retained),
        "excluded_original_ordinals": {t: calls.index(t) + 1 for t in EXCLUDED},
        "start_marker_after_retained_call": sum(t not in EXCLUDED for t in calls[:start]),
        "counts_original": run["counts"],
        "counts_retained": counts,
        "percentages_retained": {t: round(100 * n / len(retained), 6) for t, n in counts.items()},
        "retained": retained,
    }


def load(data_path):
    rec = json.loads(data_path.read_text(encoding="utf-8"))
    cases = {}
    for case, runs in rec["cases"].items():
        assert [r["n_calls"] for r in runs] == EXPECTED_N[case], case
        assert [r["model_id"] for r in runs] == MODELS, case
        for r in runs:
            assert len(r["calls"]) == r["n_calls"] and dict(Counter(r["calls"])) == r["counts"], r["run_id"]
        cases[case] = [derive(r) for r in runs]
        assert [d["n_calls_retained"] for d in cases[case]] == EXPECTED_RETAINED[case], case
    return cases


def fits(cx, cy, a0, span, px, py, w, h, pad=1.0):
    # Box corners and edge midpoints must lie inside the annular sector.
    for dx in (-w / 2, 0, w / 2):
        for dy in (-h / 2, 0, h / 2):
            x, y = px + dx - cx, py + dy - cy
            d = math.hypot(x, y)
            if not R_IN + pad <= d <= R_OUT - pad:
                return False
            rel = (math.atan2(y, x) - a0) % (2 * math.pi)
            if not pad / d <= rel <= span - pad / d:
                return False
    return True


def inside_spot(cx, cy, a0, span, w, h):
    mid, r_mid = a0 + span / 2, (R_IN + R_OUT) / 2
    for k in range(90):
        for th in {mid + math.radians(2 * k), mid - math.radians(2 * k)}:
            if abs(th - mid) > span / 2:
                continue
            for r in (r_mid, r_mid - 1.5, r_mid + 1.5, r_mid - 3, r_mid + 3):
                px, py = cx + r * math.cos(th), cy + r * math.sin(th)
                if fits(cx, cy, a0, span, px, py, w, h):
                    return px, py
    return None


def share_label(count, n):
    return f"{100 * count / n:.1f}%", f"({count})"


def inside_box(count, n):
    pct, cnt = share_label(count, n)
    return max(text_w(pct, 8.5), text_w(cnt, 8)), 16.5


def layout_donut(cx, cy, run):
    """Sectors with in-sector labels where they fit; the remaining (small) sectors form
    one contiguous tail centred at 3 o'clock, labelled outside on the right."""
    n = run["n_calls_retained"]
    items = list(run["counts_retained"].items())
    k = len(items)
    while k > 0 and items[k - 1][1] / n < 0.10:
        k -= 1
    while True:
        tail_start = sum(c for _, c in items[:k]) / n
        a = -math.pi * (tail_start + 1) if k < len(items) else -math.pi / 2
        sectors, failed = [], None
        for i, (tool, count) in enumerate(items):
            span = 2 * math.pi * count / n
            spot = None
            if i < k:
                spot = inside_spot(cx, cy, a, span, *inside_box(count, n))
                if spot is None and failed is None:
                    failed = i
            sectors.append((tool, count, a, span, spot))
            a += span
        if failed is None:
            return sectors
        assert items[failed][1] / n < 0.25, (run["run_id"], items[failed])  # large sectors must label inside
        k = failed


def donut(c, cx, cy, run):
    n = run["n_calls_retained"]
    c.discs.append((cx, cy, R_OUT))
    sectors = layout_donut(cx, cy, run)
    for tool, count, a0, span, _ in sectors:
        title = f"<title>{NAME[tool]}: {count} of {n} ({100 * count / n:.1f}%)</title>"
        if count == n:
            c.add(f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f((R_IN + R_OUT) / 2)}" fill="none" stroke="{COLOR[tool]}" '
                  f'stroke-width="{f(R_OUT - R_IN)}">{title}</circle>')
            continue
        a1 = a0 + span
        large = 1 if span > math.pi else 0
        p = lambda r, t: f"{f(cx + r * math.cos(t))},{f(cy + r * math.sin(t))}"
        c.add(f'<path d="M{p(R_OUT, a0)} A{f(R_OUT)},{f(R_OUT)} 0 {large} 1 {p(R_OUT, a1)} '
              f'L{p(R_IN, a1)} A{f(R_IN)},{f(R_IN)} 0 {large} 0 {p(R_IN, a0)} Z" fill="{COLOR[tool]}" '
              f'data-tool="{tool}" data-count="{count}">{title}</path>')
    c.text(cx, cy + 3.1, f"N = {n}", 9, "middle", free=False)

    outside = []
    for tool, count, a0, span, spot in sectors:
        if spot:
            pct, cnt = share_label(count, n)
            ink = max((INK, "#ffffff"), key=lambda t: contrast(t, COLOR[tool]))
            px, py = spot
            c.text(px, py - 2.13, pct, 8.5, "middle", ink, free=False)
            c.text(px, py + 6.47, cnt, 8, "middle", ink, free=False)
        else:
            outside.append((tool, count, a0 + span / 2))
    if not outside:
        return
    # Numeric callouts stacked in clockwise order around their ideal heights; a small
    # colour chip keys each to its sliver (tool names live only in the legend).
    ideal = [cy + (R_OUT + 3) * math.sin(th) for _, _, th in outside]
    ys = []
    for y in ideal:
        ys.append(max(y, ys[-1] + LABEL_STEP) if ys else y)
    shift = sum(ideal) / len(ideal) - sum(ys) / len(ys)
    ys = [y + shift for y in ys]
    x_elbow, x_chip = cx + R_OUT + 6, cx + R_OUT + 9
    for (tool, count, th), y in zip(outside, ys):
        x0, y0 = cx + (R_OUT + 0.8) * math.cos(th), cy + (R_OUT + 0.8) * math.sin(th)
        c.add(f'<polyline points="{f(x0)},{f(y0)} {f(x_elbow)},{f(y)} {f(x_chip - 1.5)},{f(y)}" fill="none" '
              f'stroke="{INK_2}" stroke-width="0.4"/>')
        c.add(f'<rect x="{f(x_chip)}" y="{f(y - 3)}" width="6" height="6" fill="{COLOR[tool]}" '
              f'stroke="{RULE}" stroke-width="0.3" data-tool="{tool}"/>')
        c.text(x_chip + 9, y + 2.9, " ".join(share_label(count, n)), 8)


def marker(c, x, y_apex):
    c.add(f'<path d="M{f(x)},{f(y_apex)} L{f(x - 2.6)},{f(y_apex - 5)} L{f(x + 2.6)},{f(y_apex - 5)} Z" '
          f'fill="{INK}"/>')


def strip(c, x, y, run, step):
    # Equal-width cells, one per retained call, no per-cell borders. Each cell except
    # the last extends 0.3 pt under its successor (painted later) to hide anti-aliasing
    # seams; every cell keeps exactly width/N visible. The frame sits outside the cells
    # and the start-wiring marker sits above them, so no cell is covered.
    calls, n = run["retained"], run["n_calls_retained"]
    w = COL_W / n
    c.add(f'<rect x="{f(x - 0.35)}" y="{f(y - 0.35)}" width="{f(COL_W + 0.7)}" height="{f(STRIP_H + 0.7)}" '
          f'fill="none" stroke="{RULE}" stroke-width="0.4"/>')
    for i, tool in enumerate(calls):
        cw = w if i == n - 1 else w + 0.3
        c.add(f'<rect x="{f(x + i * w)}" y="{f(y)}" width="{f(cw)}" height="{f(STRIP_H)}" '
              f'fill="{COLOR[tool]}" data-call="{i + 1}"><title>Call {i + 1}: {NAME[tool]}</title></rect>')
    b = run["start_marker_after_retained_call"]
    c.add(f'<g id="start-wiring-{run["panel"]}" data-after-call="{b}"><title>{MARKER_NAME} '
          f'(after retained call {b})</title>')
    marker(c, x + b * w, y - 0.6)
    c.add("</g>")
    ticks = [1] + list(range(step, n, step)) + [n]
    ticks = [t for t in ticks if t in (1, n) or (n - t) * w >= 18]
    ty = y + STRIP_H + 0.35
    for t in ticks:
        tx = x + (t - 0.5) * w
        c.add(f'<line x1="{f(tx)}" y1="{f(ty)}" x2="{f(tx)}" y2="{f(ty + 2.5)}" stroke="{INK_2}" stroke-width="0.4"/>')
        # The N label ends at its tick so it stays clear of the next panel's "1".
        c.text(tx + 1.9 if t == n else tx, ty + 10.0, str(t), 7.5, "end" if t == n else "middle", INK_2)


def figure_svg(case, runs):
    c = Canvas()
    c.add('<rect id="background" x="0" y="0" width="100%" height="100%" fill="#ffffff"/>')
    tools = [t for t, _, _ in TOOLS]  # Shared legend, including tools unused in a case.
    c.add('<g id="legend">')
    item_w = [10 + text_w(NAME[t], 8.5) + 12 for t in tools]
    key_w = 9 + text_w(MARKER_NAME, 8.5)
    lx = (FIG_W - sum(item_w) - 8 - key_w) / 2
    for tool, iw in zip(tools, item_w):
        c.add(f'<rect x="{f(lx)}" y="5.2" width="7" height="7" fill="{COLOR[tool]}" stroke="{RULE}" stroke-width="0.3"/>')
        c.text(lx + 10, 11.8, NAME[tool], 8.5)
        lx += iw
    lx += 8  # the marker key is set apart from the tool categories
    marker(c, lx + 2.6, 11.4)
    c.text(lx + 9, 11.8, MARKER_NAME, 8.5)
    c.add("</g>")

    step = next(s for s in (10, 20, 25, 50, 100, 200, 250, 500) if max(r["n_calls_retained"] for r in runs) / s <= 4)
    for col, run in enumerate(runs):
        x0, letter = MARGIN + col * (COL_W + COL_GAP), run["panel"]
        first = len(c.boxes)
        c.add(f'<g id="panel-{letter}" data-run="{run["run_id"]}" data-model="{run["model_id"]}">')
        c.letter(x0, PANEL_Y + 9, f"({letter})")
        c.add(f'<g id="donut-{letter}">')
        donut(c, x0 + R_OUT + 6, CY, run)
        c.add(f'</g><g id="sequence-{letter}">')
        strip(c, x0, STRIP_Y, run, step)
        c.add("</g></g>")
        assert all(x0 - 6 <= b[0] and b[2] <= x0 + COL_W + 6 for b in c.boxes[first:]), (case, letter)
    c.text(FIG_W / 2, FIG_H - 4.5, "Tool-call sequence", 8.5, "middle", INK_2)

    for i, a in enumerate(c.boxes):
        assert 0 <= a[0] and a[2] <= FIG_W and 0 <= a[1] and a[3] <= FIG_H, (case, a)
        for b in c.boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (case, a, b)
        if a[5]:
            for dx, dy, r in c.discs:
                nx, ny = min(max(dx, a[0]), a[2]), min(max(dy, a[1]), a[3])
                assert math.hypot(nx - dx, ny - dy) > r, (case, a)

    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(FIG_W / PT_PER_MM)}mm" '
            f'height="{f(FIG_H / PT_PER_MM)}mm" viewBox="0 0 {f(FIG_W)} {f(FIG_H)}" '
            f'font-family="{FONT}" fill="{INK}">\n<title>Tool usage by model, {case}</title>\n')
    return head + "\n".join(c.parts) + "\n</svg>\n"


def render(chrome, svg_path):
    svg = svg_path.read_text(encoding="utf-8")
    html = (f"<!doctype html><html><head><meta charset='utf-8'><style>"
            f"@page{{size:{FIG_W / PT_PER_MM:.3f}mm {FIG_H / PT_PER_MM:.3f}mm;margin:0}}"
            f"html,body{{margin:0;background:#fff}}svg{{display:block}}</style></head><body>{svg}</body></html>")
    w_px, h_px = math.ceil(FIG_W * 96 / 72), math.ceil(FIG_H * 96 / 72)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(html, encoding="utf-8")
        common = [chrome, "--headless", "--disable-gpu", "--hide-scrollbars"]
        subprocess.run(common + ["--force-device-scale-factor=4", f"--window-size={w_px},{h_px}",
                                 f"--screenshot={svg_path.with_suffix('.png')}", page.as_uri()],
                       check=True, capture_output=True)
        subprocess.run(common + ["--no-pdf-header-footer", "--print-to-pdf-no-header",
                                 f"--print-to-pdf={svg_path.with_suffix('.pdf')}", page.as_uri()],
                       check=True, capture_output=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--chrome", help="headless Chrome/Chromium binary for PNG and PDF output")
    ap.add_argument("--force", action="store_true", help="overwrite existing outputs")
    args = ap.parse_args()

    cases = load(args.data)
    targets = [args.out / "tool_usage_v3_data.json"]
    targets += [args.out / f"tool_usage_{case}_v3.{ext}" for case in cases for ext in ("svg", "png", "pdf")]
    existing = [p for p in targets if p.exists()]
    if existing and not args.force:
        sys.exit(f"refusing to overwrite: {', '.join(map(str, existing))}")
    args.out.mkdir(parents=True, exist_ok=True)

    record = {
        "source": "../tool_usage_data.json (v1 ordered calls, unchanged)",
        "excluded_tools": list(EXCLUDED),
        "start_marker": "boundary after this many retained calls, i.e. where the original start_wiring call fell",
        "tool_colors": COLOR,
        "cases": {case: [{k: v for k, v in r.items() if k != "retained"} for r in runs] for case, runs in cases.items()},
    }
    (args.out / "tool_usage_v3_data.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    for case, runs in cases.items():
        path = args.out / f"tool_usage_{case}_v3.svg"
        path.write_text(figure_svg(case, runs), encoding="utf-8")
        if args.chrome:
            render(args.chrome, path)
        print(path)


if __name__ == "__main__":
    main()
