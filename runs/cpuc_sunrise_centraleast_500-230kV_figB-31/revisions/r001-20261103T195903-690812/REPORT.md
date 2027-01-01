## What I changed (engineer request: left 500 kV line side, connectivity before the junction)

Previously the Imperial Valley line terminal was wired straight to `j_iv` (`t_iv — j_iv`), which skipped the whole switching/series-capacitor assembly drawn between x≈350 and x≈412 on the line conductor (y≈1331). I read that assembly at high magnification and found that **the horizontal line conductor is physically broken between x≈358 and x≈408** (verified on a tight crop — nothing is drawn between the two solid node dots at (355,1331) and (411,1331)), so all current must pass through the parallel branches below/above.

Added (all flagged as late additions, 500 kV):
- `j_lnL` junction (355,1331) — line node on the terminal side (the point where the 3 LA / 3 CVT line stub conductor arrives from the left).
- `j_lnR` junction (411,1331) — line node on the station side; from here the conductor runs right at y≈1331, **crosses the 500 kV North Bus at x≈466 without connecting**, continues to x≈749 and drops to `j_iv` (750,1400).
- Upper (bypass) branch: `d21` disconnect (352,1301) — `d22` disconnect (413,1301), with a boxed capacitor symbol between them at (383,1278).
- Lower (series) branch: `d23` disconnect (359,1351) — `d24` disconnect (407,1351), with the series capacitor string (three capacitor symbols at y≈1393 between dots at (355,1393) and (411,1393)) and a second boxed capacitor in parallel below them at (385,1427).

New edges: `t_iv—j_lnL`, `j_lnL—d21`, `d21—d22`, `d22—j_lnR`, `j_lnL—d23`, `d23—d24`, `d24—j_lnR`, `j_lnR—j_iv`. Removed: `t_iv—j_iv`. Nothing else in the network was touched. Graph check passes: 51 nodes, 54 edges, one component, 3 external terminals.

## Uncertainty / where I would like a second look
- **Capacitors are not modelled as nodes.** The kind list has no capacitor/MOV, and a capacitor cannot open, so I treated the boxed capacitor on the upper branch and the series-capacitor string (plus its parallel boxed capacitor) as plain conductors: `d21—d22` and `d23—d24` are direct edges. If you want the series capacitor bank to appear explicitly, the two bank-terminal dots at (355,1393) and (411,1393) are the places to put nodes.
- **Which branch is "line" and which is "bypass"** is my interpretation (upper = bypass path through a boxed capacitor, lower = series bank with its two isolating disconnects). Either way the two paths are electrically parallel between `j_lnL` and `j_lnR`, which is what the connectivity model needs.
- Each of the four new disconnects also carries an **earthing switch stub to ground** (symbols at ~(365,1299), ~(400,1299), ~(343,1362), ~(393,1362)). I left those out as non-topology (grounding), as elsewhere in the model.
- The boxed symbols (rectangle containing two parallel plates) are clearly *not* the plain-square breaker symbol used elsewhere on this sheet (e.g. the 500 kV breaker at (558,1400)), which is why I read them as capacitors rather than bypass breakers. Worth a confirming glance.

## Observations elsewhere (reported, not changed)
- `d7`/`d8`/`j_t1h` are drawn at y=815 in the model; the BAY 2 conductor they sit on is actually at y≈833 (the tap to transformer #1 rises at x≈1027). Off by ~18 px only — cosmetic, left alone.
- The 230 kV side has shunt-reactor/capacitor bays at (2100,1600–1750) and (3036,1600–1750) and the 12 kV tertiary / station-service and 4×45 MVAR branches around x≈1500 that are not in the model; they are outside the terminal-to-terminal connectivity scope, so I left them out.
