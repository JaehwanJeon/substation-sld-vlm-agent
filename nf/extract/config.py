"""Harness constants.

Single place for every knob a reviewer might ask about (render resolution, image
caps, step/nudge budgets, model defaults), so the methods section can cite one file.
"""
from __future__ import annotations

# The API keys come from the process environment (ANTHROPIC_API_KEY, OPENAI_API_KEY),
# handed to the container when the canvas or a CLI run is started; nothing here reads a
# key file. A run whose key is missing stops at startup (nf.extract, nf.extract.baseline).

DEFAULT_MODELS = {
    # The v4 benchmark ran through a Claude Code subagent, not this harness and not the
    # API, so which model served it was never recorded — "reproduction condition" was
    # never a condition we could hold. Opus 5 is the current flagship at the same price
    # as 4.8 ($5/$25, 1M context) and is the stronger model for long agentic work, so it
    # is the baseline the provider comparison gets measured from.
    "anthropic": "claude-opus-5",
    # the 5.6 family takes tool calls only through the Responses API (drivers.py)
    "openai-responses": "gpt-5.6-sol",
}
KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai-responses": "OPENAI_API_KEY"}

OPENAI_REASONING_EFFORT = "high"    # GPT reasoning setting corresponding to Claude's adaptive thinking

BASE_DPI = 300              # base PDF render resolution = the crop coordinate system (same as v4 run)
# Long-edge cap on every image the model is sent. The API's single-image limit is
# 2576px, but once a request carries MANY images each is limited to 2000px — and a
# run's requests always end up many-image, so the moment the count crosses the
# threshold an old oversized crop becomes retroactively illegal and the request is a
# hard 400. That killed benchmark1_opus5 at step 24 (a 2560px feedback image) and
# benchmark1_opus5_v3 at step 29 (a 2050px crop): the feedback cap was fixed after the
# first, the crop cap only after the second. One rule for all: no image over 2000px.
OVERVIEW_MAX_SIDE = 2000    # overview long-edge cap
CROP_MAX_SIDE = 2000        # crop long-edge cap (scale is reduced to fit)

# Loop safety net, and the DEFAULT only — raise it per run with --max-steps.
# It is a ceiling on turns, not on tool calls: a model that batches several calls into
# one turn gets much further on the same budget than one that calls a single tool per
# turn, which is what gemma did (24 mutations in 42 turns on cases/medium).
# Set the budget from the
# size of the drawing, deliberately, rather than discovering the ceiling mid-run.
MAX_STEPS = 80
ANTHROPIC_MAX_TOKENS = 64000  # matched tools/no-tools output cap approved for Benchmark1 pilot
OPENAI_MAX_TOKENS = 32000     # GPT reasoning tokens share the output cap -> avoid paid-but-truncated submissions
MAX_NUDGES = 3                # cap on "please submit" nudges after a submit-less stop (cost protection)

# Visual feedback (feedback.py). view_network hands the model the same kind of picture
# the expert reviews — its own elements drawn over the region it names. Without it the
# model's only evidence about a placement is a coordinate string it cannot check against
# the drawing, so a wrong position is unfalsifiable from inside the loop.
FEEDBACK_SCALE = 2.0        # magnification of the fed-back view, when the region is small enough

# Ceiling on the fed-back picture, in TOKENS. FEEDBACK_SCALE alone is a magnification,
# so it says nothing about the size of what comes out: a connection whose endpoints sit
# far apart derives a region spanning the whole sheet, and 2x of the whole sheet is a
# 2560px image on a 1280px drawing — ~3,500 tokens against ~900 for a crop, and over the
# 2000px per-image limit that applies once a request carries many images. That is what
# ended benchmark1_opus5 at step 24.
#
# TWO ceilings, because neither one implies the other and both are real:
#
#   tokens — what the run pays. An image is priced by AREA (~w*h/750), so a pixel cap
#     alone does not control cost: under a 2000px cap a 2000x250 strip is 667 tokens and
#     a 2000x2000 square is 5,333 — same cap, eight times the price.
#   pixels — what the API accepts. Once a request carries many images each is limited to
#     2000px on its LONG EDGE, and area says nothing about that: a 5000x100 region
#     magnified to a 1,500-token budget is 7500x150 — inside the budget, four times over
#     the limit. Flat regions are not hypothetical; two elements on the same horizontal
#     bus derive exactly that box.
#
# Scale is the smaller of what each allows, so tight regions still magnify, wide ones do
# not, and no shape of region on any drawing can produce a picture that is rejected or
# unaffordable.
FEEDBACK_MAX_TOKENS = 1500
FEEDBACK_MAX_SIDE = 2000           # the API's per-image limit for many-image requests
TOKENS_PER_IMAGE_PIXEL = 1 / 750   # the API's image-token rate; area/750 ~= tokens

# Every image the model is shown carries a grid labelled in base-render pixels, and a
# position is quoted in those pixels — there is no per-image coordinate frame and nothing
# to convert. The labels are the same numbers at every magnification, so reading a
# position off a crop and off the whole sheet give the same answer.
RULER_LINES = 8             # roughly this many gridlines across a view

# Images the model keeps in context — a context-window constraint, not a judgement about
# what the model needs. The clean-room subagent held all 21 of its crops at once, and its
# best readings came from comparing regions it had looked at many steps apart — a bus
# that runs continuous across a gap, a transformer drop that lands on the far bus.
#
# The cap must also be one the run never actually hits: pruning replaces an image in
# the MIDDLE of the history, and the prompt cache is a prefix match, so from that point
# on the whole history is re-bought at write price — benchmark1_opus5 crossed 24 at
# step 18 and paid for it every turn after. A benchmark1-scale run produces ~34 images
# (~60k tokens, cached after first send), so 40 keeps pruning as the emergency it is
# meant to be, not a per-turn event.
KEEP_IMAGES = 40

NUDGE_MSG = ("You have not handed over the network via submit_network yet. "
             "Continue drawing and complete the submission.")
CONTINUE_MSG = "Your response was cut off mid-way. Continue from where it stopped."


def snapshot() -> dict:
    """Every setting above as a run used it, for its run.json (nf.runs). The message
    texts are left to the code's commit, which the record also names."""
    return {k: v for k, v in globals().items()
            if k.isupper() and isinstance(v, (int, float, str)) and not k.endswith("_MSG")}
