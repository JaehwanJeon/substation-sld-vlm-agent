## What I changed (only the DS supplement the engineer asked for)

I added 42 disconnect switches that were missing, and re-wired their neighbours (each insertion = 1 edge removed, 2 edges added). Nothing else in the reviewed network was touched: no node was moved, removed or relabelled, and no existing bus/junction/breaker/transformer/terminal was changed.

New disconnects (all unlabelled on the drawing, so left without a label):

1) 500 kV breaker-and-a-half yard — 26 DS, one on each side of all 13 breakers.
   Read off the drawing: every 500 kV breaker has a small closed-DS block ~9 px above and ~9 px below its centre (e.g. bay x=130: 92 / 110 around 5043, 142 / 160 around 5042, 192 / 209 around 5041). Same pattern verified in every bay (x=50, 130, 211, 292, 373).
   - bay x=50: ds5062a/b, ds5061a/b
   - bay x=130: ds5043a/b, ds5042a/b, ds5041a/b
   - bay x=211: ds5033a/b, ds5032a/b
   - bay x=292: ds5053a/b, ds5052a/b, ds5051a/b
   - bay x=373: ds5023a/b, ds5022a/b, ds5021a/b
   Strings now read bus II – DS – CB – DS – (tap) – DS – CB – DS – (tap) – DS – CB – DS – bus I.

2) 220 kV line bays — 12 line-side DS at y=105, between the line terminal and the line breaker (ds269L, ds270L, ds273L, ds268L, ds271L, ds272L, ds262L, ds265L, ds261L, ds266L, ds263L, ds264L). The bus-side DS already in the model were checked against the drawing and are correct (closed block on one leg, open blade on the other); the coupler/section bays 234, 224, 213, 212 already had both DS and were left alone.

3) Transformer leads — ds202t (681,222) between CB 202 and 2#, ds201t (1089,222) between CB 201 and 1#; both are the closed-DS block just below the breaker.

4) 35 kV — ds302t (147,418) and ds301t (331,418), between the transformer lead and breakers 302 / 301. Nothing below those breakers down to the bus.

Final counts: 33 breakers, 78 disconnects, 8 buses, 22 junctions, 18 terminals, 2 transformers; 180 edges, one connected component, all 18 external terminals in one group. Graph check passes.

## Uncertainty / where I would like a second look

- EASY: that a DS exists on each side of each 500 kV breaker, and on the 220 kV line leads — the symbols are unambiguous in count and placement.
- UNCERTAIN (geometry, not topology): in each gap next to a breaker the drawing shows TWO small blobs, one ~9 px and one ~17 px from the breaker centre (e.g. 134 and 142 above 5062). At this raster resolution I cannot tell which blob is the disconnector and which is the CT; they render identically. I read the pair as DS (near) + CT (far) and placed the DS glyph at the near position. Where the gap is short (between a tap and a breaker) only the near blob is drawn, which is what made me choose "near = DS". If the engineer reads it the other way, the glyphs should move ~8 px outward — the topology (one DS per breaker side) is unaffected either way. Same ambiguity applies to the 220 kV line leads (blobs at 96 and 105; I placed the DS at 105) and to the 202/201 and 302/301 leads (blobs at ~222/229 and ~411/418; I placed the DS at 222 and 418).
- NOT part of this request, reported only: the 35 kV feeder bays on both buses (325/321/326 on bus II at x≈90/142/193, and 310/…/311 on bus I at x≈277/330/381, each with a DS at y≈462 and a breaker at y≈477 ending in an earth/arrester symbol) are not in the model at all. They carry no external line terminal, so they are presumably out of scope; I left them out rather than extend the model beyond the DS request. Likewise the earthing switches on the 500 kV line leads (x≈180, x≈388) and on the 35 kV feeders were not added — they are switches to ground, not series elements.
- All new elements are flagged as late additions because the inventory was already closed; that is expected for this revision, they are exactly the 42 DS described above.