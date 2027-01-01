## What was extracted

Three voltage levels, one substation.

**500 kV (red, "526.x kV")** — breaker-and-a-half:
- 2 continuous busbars: II (y=80, 526.434) and I (y=232, 526.688). I scanned both bars end-to-end at 4x: no section gaps, so each is one net.
- 5 strings between them: 5043/5042/5041 and 5053/5052/5051 and 5023/5022/5021 (complete 3-breaker strings, two taps each) plus two incomplete 2-breaker strings 5062/5061 and 5033/5032 (one tap each). 13 breakers, 8 tap junctions.
- 6 external line terminals (arrowed stubs leaving the top of the sheet at x=25,117,178,269,308,390). These stubs visually cross bus II; the crossings are not connections (they are drawn straight through, with the real tap between the string breakers).
- Taps: j4t→transformer 2#, j4b→line(117); j2t→line(390), j2b→transformer 1#; j5t→line(308), j5b→line(269); j6→line(25); j3→line(178).

**220 kV (magenta, "232.x kV")** — double bus, split into FOUR segments:
- Upper line: IV (left, x≈487–851, 232.218) and II (right, x≈892–1235, 232.089). Lower line: III (left, 232.282) and I (right, 232.475). The gaps at x≈851–892 were verified at 20x — there is no conductor bridging them, and no vertical linking the upper and lower left legs of 224/213 either.
- 12 line bays, each: terminal(top) → breaker → junction → two bus disconnects → upper bus / lower bus. Bays 269,270,273,268,271,272 on IV/III; 262,265,261,266,263,264 on II/I.
- 234 = coupler IV–III; 212 = coupler II–I; 224 = sectionaliser IV–II; 213 = sectionaliser III–I (each breaker with a disconnect on either side).
- Transformer bays 202 (to 2#) and 201 (to 1#): two bus disconnects → junction → breaker → transformer.

**35 kV (blue)** — two separate bus segments (clear gap at x≈220–260), each fed through one breaker (302 from 2#, 301 from 1#).

**Transformers**: 1# and 2# are three-winding (500 / 220 / 35). The tool only offers a two-winding kind, so each is a single `transformer` node with three edges (500 kV tap, 220 kV bay breaker, 35 kV breaker). Flagged for a second look if a 3-winding star model is wanted.

## Counts
bus 8, breaker 33, disconnect 36, junction 22, terminal 18, transformer 2 — 119 nodes, 138 edges, one connected component.

## EASY
500 kV strings and the 220 kV line bays: symbols large, taps unambiguous.

## HARD / UNCERTAIN
- **Bus segmentation at 224/213** — decided on a 20x view; I am confident there is a gap, but this is the single decision that most changes connectivity. Kept as four distinct nets rather than merged.
- **Crossings vs. connections.** Several conductors cross a bus bar on their way to the farther bus (500 kV line stubs crossing bus II; 500 kV transformer drops crossing bus I; 234/212 right legs crossing the upper bus; 202/201 left legs crossing the lower bus). No junction dots are drawn anywhere, so I applied the uniform rule "drawn through = crossing", which also makes each bay's two disconnects land on two *different* buses, as expected. If this drawing instead means connection at crossings, several bays would change.
- **Which leg goes to which bus in bays 202/201** (their legs come from below): left leg traced up to the upper bus, right leg to the lower bus.
- The small zig-zag glyphs on the 500 kV string conductors were read as CTs, not switches (no switch blade is drawn); accordingly no disconnects were placed at 500 kV.
- **Deliberately excluded (scope: connectivity between external line terminals):** the dead-end 35 kV bays 325/321/326/310/311 and one unlabelled bay, all ending in a coil-plus-earth (reactor/arrester) symbol, and the same coil-plus-earth dead ends on the 500 kV line taps at (178,210) and (390,163). They carry no terminal-to-terminal connectivity.
