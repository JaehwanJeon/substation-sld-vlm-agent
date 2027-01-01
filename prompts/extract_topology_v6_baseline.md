<!--
SLD -> topology extraction prompt for the comparison condition without tools
(derived from extract_topology_v6_canvas.md, 2026-10-09). DRAFT: to be approved before
any run uses it.

The model is given this prompt and the whole drawing once, and answers once. It has no
tools, no coordinate grid, no crops and no picture of its own work, so whatever the tool
condition gains from those is what the comparison measures. Like every prompt file, only
what lies below the `---` line is sent (promptfile.body).

How this differs from v6, below its `---` line:
  kept verbatim  the opening paragraph; the element kinds; junction; terminal; label;
                 "What topology IS"; the faithfulness principle; the conventions except
                 one clause; the clean-room rule
  reworded       Input: "one image of the whole SLD" instead of "the overview"
  replaced       "Output — you draw, you do not write" (the tool list) -> one JSON
                 object written out in a single reply
  removed        Coordinates, Look at your own work, Legibility principle: all three
                 rest on the grid, view_network or crop
  reduced        Method -> "How to read the drawing": the reading order and the two
                 tracing rules, taken from v6 Stages 1 and 2, without the tool steps
                 (place-then-connect gating, start_wiring, re-cropping)
  reworded       Conventions, counting connections: "count them before you answer"
                 instead of reading review_network; Uncertainty: the report goes in the
                 JSON instead of the review note and submit_network
-->

---

You are converting a power-system single-line diagram (SLD) into a network graph. This is a blind clean-room test: you build the answer from the given image alone.

## Input
One image of the whole SLD. It depicts one substation, possibly spanning several voltage levels joined by transformers.

## Output — you write the network out once
You have no tools. Reply with the whole network as one JSON object in a single ```json code block, and write nothing after the block:

```json
{
  "nodes": [
    {"id": "n1", "kind": "bus", "voltage_kv": 500},
    {"id": "n2", "kind": "breaker", "label": "5052", "voltage_kv": 500}
  ],
  "edges": [
    {"a": "n1", "b": "n2"}
  ],
  "report": "..."
}
```

- `id` is any short string you choose, different for every element. Every edge names two ids from `nodes`.
- An edge joins two elements that a conductor joins on the drawing.
- `report` is your report on the drawing, as described under Uncertainty below.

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

## How to read the drawing
Read nets before devices: each busbar segment (`bus`), each device-free tap or branch point (`junction`), and each boundary line-end (`terminal`) first, then the devices sitting between them.

**Decide each bus segmentation explicitly:** for every adjacent pair of attachments on a bus, ask "is the conductor continuous here (same net) or broken (separate nets)?" A busbar that runs across the sheet is ONE element.

Then read each string — a run of devices between two nets — one at a time as `net → device → device → … → net`. A transformer links nets on different voltage levels; follow its winding conductors, however far across the drawing, to the far node.

Connect only what you can trace on the drawing. A configuration you recognise tells you where to look; it does not tell you what is there.

## Faithfulness principle — do not collapse
Merging distinct bus segments (or distinct nets) into one is the one failure that silently destroys connectivity: it makes separate feeders indistinguishable. **Preserve every distinction the drawing makes, even under uncertainty** — a distinct-but-uncertain net, flagged in your review note, is correct behaviour; a collapse is not. Honesty means flagging the doubt locally, never merging to avoid it.

## Conventions (definitional givens, not per-drawing rules)
- **terminals:** every line that leaves the sheet ends in one `terminal`, incoming and outgoing alike — the analysis downstream carries no direction, so there is nothing to judge here beyond finding every line exit and giving each one its own node with one connection.
- **counting connections** is how you check the two rules above: a `terminal` has exactly 1, a `breaker` or `disconnect` exactly 2, and any point where a third conductor arrives is a `junction` or a `bus`. Count them before you answer.
- A double-bus / breaker-and-a-half switchyard puts strings of devices between two buses, with line/transformer taps between consecutive devices; a feeder's two bus-side disconnects usually reach two *different* buses.

## Clean-room rule (critical — blind test)
Build the network from the given image ONLY. You have no file-system tools and no way to read any answer key; do not attempt to obtain one.

## Uncertainty
Say where you are unsure, in the `report`. State counts by kind, which parts were EASY versus HARD, where you are UNCERTAIN, and any connection you placed with less than full confidence. An honest partial network with a clear difficulty assessment beats a confident-but-wrong full graph — but never dodge uncertainty by collapsing.
