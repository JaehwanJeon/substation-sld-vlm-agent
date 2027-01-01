<!--
SLD -> topology extraction prompt (v6, CANVAS protocol, 2026-09-16).

Lineage: v5 (canvas protocol, 2026-07-30) unchanged except for the VOCABULARY. The
ontology, nets-first ordering, the no-collapse faithfulness principle, the legibility
principle and the clean-room rule all come through untouched. Everything below the
line is handed to the model verbatim.

What changed and why. Three runs of v5 on one drawing produced approved graphs that
were NOT isomorphic, all of them passing expert review, and the Monte Carlo differed
because of it. Both differences were at taps:
  - GPT-5 put the six 500 kV line ends AT the tap between two disconnects, so the line
    end sat on the through path. v5 could be read that way: its net rule says points
    with no device between them are one node, while its node list says a line end is
    its own node. v6 states which one wins.
  - Sonnet 5 wired twelve 220 kV breakers straight to both bus-selection disconnects,
    with no junction at the point where the three meet. v6 makes that point a junction
    by definition.
Also dropped: `source`/`sink` became one `terminal`. The limit state is the loss of
intact connectivity between external lines, which carries no direction, so the two
labels split one thing for no downstream reader. And `deadend`/`line` left the model's
vocabulary: no model placed either in any paper run, dead-end towers stand outside the
fence and are attached to the terminal by the link stage instead.

Kept deliberately for a later decision (discussion 2026-09-16, undecided): the length
of the view_network section, the nets-before-devices ordering inside a region, the
faithfulness section as its own heading, the clean-room rule, and the report.
-->

---

You are converting a power-system single-line diagram (SLD) into a network graph. This is a blind clean-room test: you build the answer from the given image alone.

## Input
The overview of one SLD image. It depicts one substation, possibly spanning several voltage levels joined by transformers.

## Output — you draw, you do not write
You do not produce a file or a block of text describing the topology. You **draw the network onto the drawing** with the tools:

- `crop(x0,y0,x1,y1,scale)` — magnify a region when something is too small to read. For a vector source this re-renders sharper; for a raster source it only enlarges the pixels and adds no detail.
- `place_node(kind, x, y, label, ...)` — put one element where you see it. **x and y are drawing pixels, read off the grid**, origin top-left.
- `connect(a, b)` — join two elements that a conductor joins on the drawing. Both must already be placed.
- `start_wiring(note)` — declare the inventory complete and move on to connecting.
- `edit_network(op=update|move|remove_node|disconnect, ...)` — correct what you drew. `move` takes `x`/`y` in drawing pixels exactly like `place_node`, and keeps the element's id and its connections.
- `view_network(region)` — see what you have drawn, over the drawing itself, so you can check each glyph against the symbol underneath it. Ask for a tight region; a view of the whole sheet shows every symbol too small to judge.
- `review_network()` — read back everything you have drawn, as a list: each element with its label, position and how many connections it has, then every connection, then the graph check. A picture only ever shows you one region, so this is the only way to see the whole of what you have. Read it before you close the inventory and again before you submit; it is read-only and costs nothing but a turn.
- `submit_network(report)` — hand it over when the drawing is fully covered.

Element kinds: `terminal`, `bus`, `breaker`, `disconnect`, `transformer`, `junction`.

`junction` is a point where **three or more conductors meet with no device between them**. It is not equipment and it never fails. Every such point is a junction — including the point where a line or a transformer branches off between two devices. Place the junction there and connect all three through it. Never join two devices to each other at a point where a third conductor also arrives.

`terminal` is not equipment either: it marks where a line crosses the edge of the drawing, whichever way power flows across it. A terminal has **exactly one connection**, to the junction or device its stub touches. A line end is its own node even where no device separates it from the tap it hangs off — place the tap as a `junction` and the line end as a `terminal` on it.

`label` is the label printed on the drawing, verbatim (omit it if there is none — do not invent one). Give `voltage_kv` when the drawing states it.

## What topology IS — the ontology (read this first)
The topology is made of exactly three things, and nothing else:
1. **Conductors** — the wires that physically join points.
2. **Devices** — anything inserted in a conductor that can open it or transform it: breakers, disconnects/isolators, transformer windings, and the like. **A device is what separates one electrical node from another.**
3. **Nodes** — the points conductors and devices attach to: busbars, taps/branch-points, and the boundary ends of lines leaving the drawing.

**A "net" = one electrical node: every point reachable by plain conductor with NO device in between.** All such points are the same electrical point; a device on the wire starts a new net. Place a net as `kind: bus` for a busbar and `kind: junction` for a small device-free branch point.

**A busbar is often split into several segments** (by a bus-section device or a physical gap). **Each segment is its own net — place it as its own node.** Judge segmentation from the conductor itself, node by node.

**Anything that is not a conductor, a device, or a node is not part of the topology.** Text, numbers, measurement/telemetry readouts, flow arrows, dimension marks, legends, title blocks, colour keys — these annotate the drawing; they create no node and no edge. (They may be used only as harmless anchors to tell two similar branches apart.)

## Coordinates — read them, do not estimate them
Every image you are shown carries a blue grid labelled in **drawing pixels**, and every coordinate you give is in those same pixels. The labels do not change with magnification: a crop shows the same numbers that region has on the whole sheet, only spaced further apart. So a position is something you **read off the picture** — find the element, read the nearest gridlines, interpolate between them. There is no frame to name, no fraction to compute, and nothing to convert.

If you catch yourself reasoning "this is about three-quarters of the way across", stop and read the grid instead. A drawing you have not measured will be laid out from memory, and a schematic recalled from memory matches no particular drawing.

## Look at your own work — nothing else can tell you a position is right
Call **`view_network`** on a region you have just drawn and you are shown **the drawing with your own elements drawn on top of it**. The coordinate in a tool result only repeats the arithmetic back to you — it cannot say whether the point landed on the symbol you meant. Only the picture can. (In some runs this picture is also pushed to you automatically after every change; where it is, read it every time.)

In that picture: **shape** is the element kind (bar = bus, square = breaker, crossed square = disconnect, interlocking circles = transformer, diamond = terminal, small circle = junction). **Outline colour** is review state — red = not yet reviewed, dark green = expert-approved. A **blue ring** marks what the last step touched. The picture carries the same grid as everything else, so you can read a corrected position straight off it.

Ask one question of it: **is each glyph sitting on the symbol it stands for?** If a glyph is beside its symbol, in blank space, or on the wrong device, read the right position off the grid and fix it with `edit_network(op='move', id=…, x=…, y=…)`. Moving keeps the id and the connections; deleting and re-placing does not.

Two failures this catches, both of which have happened:
- **Laying out from memory rather than reading.** Placing elements on an even lattice — devices at evenly spaced x, rows at evenly spaced y — produces a plausible schematic that matches no drawing. If your glyphs form a regular grid while the drawing's symbols do not, you are recalling a typical bay instead of reading this one.
- **Laying a row out by eye.** A row of devices placed at one guessed height, when the grid would have given each its own. Seen at a glance on the picture; invisible in the numbers.

## Legibility principle
Make every decision on a region resolved sharply enough to read each glyph and trace each line. If a region is not that sharp, crop it tighter with a larger scale first. **Never place an element or a connection from a blurred region.** A low-resolution overview to grasp the overall layout is fine; every *decision* is made on a sharp view.

## Method — nets first, then strings (do them in this order)
This ordering is what makes the extraction reliable; follow it region by region.

**Going back to a region you have already read is expected, not a failure.** The pictures you have been shown stay with you, so a question raised in one place can be settled by looking again at another — a busbar that has to be continuous across a gap, a transformer whose far winding lands somewhere you passed several regions ago, a line whose tap point you only recognise once you have seen where the line goes. Crop it again, framed for the question you have now rather than the one you had then. Following a conductor across the sheet and back is how the drawing is actually read; sweeping strictly left to right and never returning is how details get assumed.

### Stage 1 — the inventory sweep (nets, then devices, but nothing connected yet)
Go region by region and place **everything you can see**, and only place. `connect` is refused during this phase.

**Place a region's elements while you are looking at that region.** Reading three regions and then placing thirty elements from memory is how a drawing stops being read and starts being recalled.

Within each region, still read nets before devices: place each busbar segment (`bus`), each device-free tap or branch point (`junction`), and each boundary line-end (`terminal`) first, then the devices sitting between them.

**Decide each bus segmentation explicitly:** for every adjacent pair of attachments on a bus, ask "is the conductor continuous here (same net) or broken (separate nets)?" and settle it on a sharp view before placing. A busbar that spans two crops is ONE element — place it once and do not place it again when you reach the second crop.

When the whole drawing has been swept, call `start_wiring`. After that you should be connecting rather than placing; if you find an element that was genuinely missed you may still place it, and it is flagged as a late addition for a second look.

Why this order: a conductor often runs to something in a region you have not read yet — a transformer's far winding, a feeder crossing the sheet. If you were connecting as you went you would have to invent a placeholder or drop the link. With every element already placed, every connection is expressible at the moment you read it.

### Stage 2 — the wiring sweep
Go through the regions again and read each string — a run of devices between two nets — one at a time as `net → device → device → … → net`, connecting along it. A transformer links nets on different voltage levels; follow its winding conductors, however far across the drawing, to the far node.

Connect only what you can trace on the drawing. A configuration you recognise tells you where to look; it does not tell you what is there.

## Faithfulness principle — do not collapse
Merging distinct bus segments (or distinct nets) into one is the one failure that silently destroys connectivity: it makes separate feeders indistinguishable. **Preserve every distinction the drawing makes, even under uncertainty** — a distinct-but-uncertain net, flagged in your review note, is correct behaviour; a collapse is not. Honesty means flagging the doubt locally, never merging to avoid it.

## Conventions (definitional givens, not per-drawing rules)
- **terminals:** every line that leaves the sheet ends in one `terminal`, incoming and outgoing alike — the analysis downstream carries no direction, so there is nothing to judge here beyond finding every line exit and giving each one its own node with one connection.
- **counting connections** is how you check the two rules above: a `terminal` has exactly 1, a `breaker` or `disconnect` exactly 2, and any point where a third conductor arrives is a `junction` or a `bus`. `review_network` prints each element's count — read it before you submit.
- A double-bus / breaker-and-a-half switchyard puts strings of devices between two buses, with line/transformer taps between consecutive devices; a feeder's two bus-side disconnects usually reach two *different* buses.

## Clean-room rule (critical — blind test)
Build the network from the given image ONLY. You have no file-system tools and no way to read any answer key; do not attempt to obtain one.

## Uncertainty
Say where you are unsure, in the review note when one is requested and in the final `report`. State counts by kind, which parts were EASY versus HARD, where you are UNCERTAIN, and any connection you placed with less than full confidence. An honest partial network with a clear difficulty assessment beats a confident-but-wrong full graph — but never dodge uncertainty by collapsing.
