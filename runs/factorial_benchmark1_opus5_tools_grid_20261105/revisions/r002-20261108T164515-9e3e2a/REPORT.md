## What I changed (disconnect review only)

**Symbol reading (the key judgement).** On this drawing a closed disconnect is drawn as a short run of conductor with a small perpendicular stub at *each* end (≈8 px apart); an open one shows the same pair of stubs with the blade swung aside (clearly visible at 35 kV bay 325, at 220 kV bay 269 bus-III leg, and at 220 kV bay 201 bus-II leg). So **a pair of stubs 8 px apart = ONE disconnect**, not two devices and not a CT. I verified this at 60× on bay 321 (35 kV, closed, stubs at y≈461 and 470 between bus and breaker) and on the known 220 kV bus disconnects. No current transformers are drawn anywhere on this diagram.

Applying that reading, the existing model was missing disconnects in four places. I added **42 disconnects** (all flagged as late additions) and re-wired each in series where it belongs:

1. **500 kV (26 new).** Every one of the 13 breakers (5062/5061, 5043/5042/5041, 5033/5032, 5053/5052/5051, 5023/5022/5021) has a disconnect on each side — stub pairs at breaker-centre −15.5/−7.5 and +9/+17 in every bay I measured (506, 504, 503, 505, 502). The previous model had **no** 500 kV disconnects at all. Placed at x = bay column, y = centre∓12 / centre+13; each bus–breaker, breaker–tap and tap–breaker edge was split by its disconnect.
2. **220 kV line bays (12 new).** Each of 269, 270, 273, 268, 271, 272, 262, 265, 261, 266, 263, 264 has one line disconnect between the line terminal and the breaker (stub pair at y≈96/105); inserted at y=100.
3. **220 kV transformer bays (2 new).** d202t and d201t, between breaker 202/201 and the transformer lead (stub pair y≈221/229).
4. **35 kV transformer bays (2 new).** d302t (147,415) and d301t (331,415), between each transformer and breaker 302/301 (stub pair y≈411/419).

Existing disconnects were checked against the drawing and are correct: the two bus-side disconnects of each 220 kV line bay, of 234/212/224/213 (couplers/section ties) and of 202/201 — including which bus each lands on (234: IV–III; 212: II–I; 224: IV–II; 213: III–I). Nothing was removed or re-kinded.

## Confidence
- EASY/high confidence: the 220 kV line disconnects, the 202/201 and 302/301 transformer-side disconnects, and the existence of two disconnects per 500 kV breaker.
- UNCERTAIN: the exact *count* interpretation at 500 kV. If the stub-pair convention were instead "each stub = one device" there would be 4 devices per breaker; I rejected that because the unambiguous open-blade symbols (35 kV 325, 220 kV 269/201) show two stubs belonging to a single switch. Connectivity between terminals is unaffected either way — only the device count differs.
- UNCERTAIN: my y-coordinates for the 500 kV disconnects are the midpoints of each stub pair; they sit on the right conductor segment but could be a couple of pixels off the symbol centre.

## Other things I noticed but did NOT change (for your decision)
- **t500b position**: the 500 kV line stub of bay 504 runs down at x≈105 (arrow at (105,42)), but terminal t500b is drawn at (117,40). Likewise worth a glance at the other 500 kV terminal x-positions; the rest (25, 178, 269, 308, 390) match what I measured.
- **Un-modelled arrester/CVT branches with their own disconnects**: bay 503's line stub below the tap (x=178, disconnect y≈196–203, arrester to ground at y≈210) and bay 502's (x=390, disconnect y≈146–155, arrester y≈160). These hang off modelled junctions but terminate in arresters, which are outside the stated scope, so I left them out rather than create dangling elements.
- **35 kV feeders** 325, 321, 326, 310, 311 each have a disconnect above their breaker; they are not in the model at all (capacitor/reactor bays, no external line terminal), so I did not add their disconnects.
