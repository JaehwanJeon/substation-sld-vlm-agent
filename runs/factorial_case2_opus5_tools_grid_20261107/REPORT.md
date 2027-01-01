## What was extracted
Central East Substation (Figure B-31), 500/230/12 kV. The model covers the conducting path between the three external line terminals, as scoped.

**Counts:** 53 nodes / 56 edges — 4 buses, 3 terminals, 2 transformers, 11 breakers, 24 disconnects, 9 junctions. One connected component; all three terminals in one group.

## Structure read from the drawing
- **500 kV** — two bus bars: north bus (x≈465) and south bus (x≈1319), each a single continuous segment from y≈380 to y≈1500 (checked the whole length for section gaps; none found).
  - **BAY 1** (y=1400) is a full breaker-and-a-half diameter: N-bus – D – 52 – D – **tap to the Imperial Valley line** – D – 52 – D – **tap to Auto Transformer #2 (H1)** – D – 52 – D – S-bus.
  - **BAY 2** (y=830) contains only two motor-operated disconnects with the **tap to Auto Transformer #1 (H1)** between them (x=1028) — no breakers are drawn in this diameter. I read it twice at high zoom; it really is just switch–tap–switch (an incomplete/future diameter).
- **230 kV** — north bus (x≈2100) and south bus (x≈3038), each continuous. Two full breaker-and-a-half diameters:
  - y=768: N-bus – D – 52 – D – **XFMR #1 X1 tap (x=2422)** – D – 52 – D – **Sycamore Canyon #2 line tap (x=2730)** – D – 52 – D – S-bus.
  - y=1480: same pattern with **XFMR #2 X1 tap (x=2425)** and **Sycamore Canyon #1 line tap (x=2729)**.
- **Crossings that are NOT connections** (verified at 10x, no solder dot where the conductor crosses the heavy bus line): the XFMR #1/#2 H1 leads crossing the 500 kV south bus (y=629 and y=1309), the X1 leads crossing the 230 kV north bus (y=650 and y=1329), and the Imperial Valley line crossing the 500 kV north bus at y=1330. The transformers therefore land on the *mid-diameter taps*, not on the buses.

## Deliberately excluded (scope: terminal-to-terminal connectivity)
Surge arresters (3 LA), CVTs, the 12 kV tertiary windings with their 4×45 MVAR reactor banks and station-service transformers, and the 60 MVAR shunt capacitor bank on each 230 kV bus. All are radial dead-ends and cannot change connectivity between line terminals.

## EASY / HARD / UNCERTAIN
- EASY: both 230 kV diameters and 500 kV Bay 1 — symbols and dots are unambiguous at 4x.
- HARD / UNCERTAIN: the **500 kV line-entrance arrangement at x≈340–420, y≈1270–1430**. There are two solid nodes on the line (jL at 355,1330 and jR at 411,1330) with **no direct conductor between them**; they are bridged by two parallel paths — an upper path (disconnect – boxed device – disconnect) and a lower path (disconnect – capacitor string in parallel with a second boxed device – disconnect). This reads like a series-capacitor bank with a bypass. I modelled it as two parallel `disconnect–breaker–disconnect` strings; the identity of the two boxed devices (breaker vs. bypass switch vs. MOV) is a guess, and I folded the capacitor string into the lower path's conductor. Topologically the effect — jL and jR joined only through switchable series paths — is preserved, but this region deserves a second look.
- MINOR: the Imperial Valley terminal is drawn as an arrow at x≈250 rather than reaching the sheet edge; I treated the arrow as the line exit. Same for the two Sycamore Canyon arrows at x≈2920.
- Bay 2's lack of breakers is unusual enough that it is worth confirming against the source.
