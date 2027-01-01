#!/usr/bin/env python3
"""Replay a finished run as an animation — the network appearing on the drawing.

Nothing is recorded while a run happens and nothing needs to be. Every element carries
the step that placed it and the region it was read from, and usage.json carries how long
each turn took, so the whole run can be rebuilt afterwards. That makes the animation
deterministic and re-renderable: change how a frame looks, or how fast it plays, and run
it again over the same run directory.

Frames hold for the time the turn actually took, divided by --speed. The recording stays
real; the compression happens here, at render time, so one run can give you a real-time
version and a 60x version without running anything twice. That matters because the speed
IS the finding — gemma4:26b spends a minute placing one element where Opus 5 places
fifteen in a few seconds, and at a fixed frame rate those look identical.

What a frame shows: the drawing, everything drawn up to that step, and the region the
model was looking at when it acted. The last of those is the part worth watching — a
model sweeping the sheet and a model jumping back to a bay it read twenty steps ago look
completely different here and identical in the final picture.

    python -m nf.extract.replay runs/<run>                  real time, gif
    python -m nf.extract.replay runs/<run> --speed 60       an hour becomes a minute
    python -m nf.extract.replay runs/<run> --mp4 --speed 4
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from . import overlay

TOOL_RE = re.compile(r"^\*\*\[(\d+)\] 🔧 ([a-z_]+)\*\*")
ERR_RE = re.compile(r"^\*\*\[(\d+)\] ⛔\*\*")
BOX_RE = re.compile(r'"x0":\s*(-?\d+).*?"y0":\s*(-?\d+).*?"x1":\s*(-?\d+).*?"y1":\s*(-?\d+)')

BAR_H = 56
INK, DIM, BAD = "#111827", "#6b7280", "#dc2626"
MIN_HOLD, MAX_HOLD = 0.04, 5.0     # a frame nobody can see, and one nobody will wait through


def read_trace(run: Path) -> dict[int, dict]:
    """Per step: the tools called, whether any was refused, the region cropped."""
    steps: dict[int, dict] = {}
    for line in (run / "trace.md").read_text(encoding="utf-8").splitlines():
        m = TOOL_RE.match(line)
        if m:
            n = int(m.group(1))
            s = steps.setdefault(n, {"tools": [], "error": False, "crop": None})
            s["tools"].append(m.group(2))
            if m.group(2) == "crop":
                b = BOX_RE.search(line)
                if b:
                    s["crop"] = [int(v) for v in b.groups()]
            continue
        m = ERR_RE.match(line)
        if m:
            steps.setdefault(int(m.group(1)), {"tools": [], "error": False, "crop": None})
            steps[int(m.group(1))]["error"] = True
    return steps


def base_image(run: Path) -> Image.Image:
    """The drawing at the resolution the coordinates are in (see drivers.prepare)."""
    for cand in [run / "base.png", *sorted((run / "render").glob("full*.png"))]:
        if cand.exists():
            return Image.open(cand).convert("RGB")
    return Image.open(run / "overview.png").convert("RGB")


def frame(base: Image.Image, graph: dict, upto: int, info: dict, width: int,
          seconds: float | None) -> Image.Image:
    """One step of the run, drawn on the drawing, with a caption bar under it."""
    sofar = {"nodes": [n for n in graph["nodes"] if n.get("step", 0) <= upto],
             "edges": [e for e in graph["edges"] if e.get("step", 0) <= upto]}
    fresh = {n["id"] for n in sofar["nodes"] if n.get("step") == upto}

    im = base.resize((width, max(1, round(base.height * width / base.width))))
    im = overlay.draw(im, sofar, base.size, labels=True, highlight=fresh or None,
                      regions=[info["crop"]] if info.get("crop") else None)

    out = Image.new("RGB", (im.width, im.height + BAR_H), "white")
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    big, small = overlay._font(max(15, width // 55)), overlay._font(max(12, width // 75))
    tools = ", ".join(info.get("tools") or []) or "(no tool — thinking, or an empty turn)"
    if len(tools) > 64:
        tools = tools[:61] + "..."
    d.text((14, im.height + 10), f"step {upto}    {tools}",
           font=big, fill=BAD if info.get("error") else INK)
    tail = f"{len(sofar['nodes'])} elements, {len(sofar['edges'])} connections"
    if seconds is not None:
        tail += f"    ·    this turn took {seconds:.0f}s"
    d.text((14, im.height + 34), tail, font=small, fill=DIM)
    return out


def write_mp4(frames, holds, out: Path, tmp: Path) -> None:
    """ffmpeg concat demuxer — the only way to keep a per-frame duration in a video."""
    tmp.mkdir(exist_ok=True)
    for i, im in enumerate(frames):
        im.save(tmp / f"f{i:04d}.png")
    listing = tmp / "list.txt"
    lines = []
    for i, h in enumerate(holds):
        lines.append(f"file 'f{i:04d}.png'\nduration {h:.3f}")
    lines.append(f"file 'f{len(frames) - 1:04d}.png'")   # concat needs the last one twice
    listing.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(listing), "-vsync", "vfr", "-pix_fmt", "yuv420p",
                    "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(out)], check=True)
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--width", type=int, default=1100, help="frame width in px")
    ap.add_argument("--speed", type=float, default=1.0,
                    help="playback multiplier; 1 = the run's own pace, 60 = an hour in a minute")
    ap.add_argument("--mp4", action="store_true", help="write mp4 via ffmpeg instead of gif")
    a = ap.parse_args()

    run = a.run
    graph = json.loads((run / "network.json").read_text(encoding="utf-8"))
    steps = read_trace(run)
    last = max([*steps, *(n.get("step", 0) for n in graph["nodes"])] or [0])
    if not last:
        return print("nothing to replay: this run recorded no steps") or 2

    secs: list = []
    if (run / "usage.json").exists():
        secs = json.loads((run / "usage.json").read_text(encoding="utf-8")).get("seconds_per_step", [])
    if not secs:
        print("no per-step timing in usage.json (run predates it) — falling back to 1s per step")

    frames, holds = [], []
    base = base_image(run)
    for n in range(1, last + 1):
        t = secs[n - 1] if n - 1 < len(secs) else None
        frames.append(frame(base, graph, n, steps.get(
            n, {"tools": [], "error": False, "crop": None}), a.width, t))
        holds.append(min(MAX_HOLD, max(MIN_HOLD, (t if t is not None else 1.0) / a.speed)))
    frames += [frames[-1]] * 2          # let the finished network sit for a moment
    holds += [1.0, 1.0]

    out = a.out or (run / ("replay.mp4" if a.mp4 else "replay.gif"))
    if a.mp4:
        write_mp4(frames, holds, out, run / "_frames")
    else:
        frames[0].save(out, save_all=True, append_images=frames[1:],
                       duration=[max(20, int(h * 1000)) for h in holds], loop=0, optimize=True)
    print(f"{out}   {len(frames)} frames, {sum(holds):.0f}s, {out.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
