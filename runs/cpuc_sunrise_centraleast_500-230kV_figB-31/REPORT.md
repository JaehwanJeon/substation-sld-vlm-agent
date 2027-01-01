## What I extracted

Central East Substation (Sunrise Powerlink, Fig. B-31): a 500 kV breaker-and-a-half yard and a 230 kV breaker-and-a-half yard joined by two 500/230-12 kV autotransformers.

**Counts:** 4 buses, 3 external line terminals, 2 transformers, 9 breakers, 20 disconnects, 7 junctions; 47 edges; one connected component; terminal group = all three terminals intact.

**Topology as drawn**
- 500 kV NORTH BUS (x≈462, y 385–1495) and 500 kV SOUTH BUS (x≈1318), both continuous — no section device or gap anywhere along either bar.
- BAY 1 (y≈1400): N bus – DS – CB – DS – [tap] – DS – CB – DS – [tap] – DS – CB – DS – S bus. First tap (x≈750) takes the 500 kV T/L to Imperial Valley; second tap (x≈1027) runs up to autotransformer #2 H1.
- BAY 2 (y≈815): N bus – DS – [tap x≈1026] – DS – S bus, the tap running up to autotransformer #1 H1. **This string really does contain no breaker** — I checked it at 5× over its whole length; only the two motor-operated disconnects are drawn. Flagging it because it is unusual.
- 230 kV NORTH BUS (x≈2100) and SOUTH BUS (x≈3036), both continuous from y≈465 to y≈1780.
- Upper 230 kV string (y≈768) and lower string (y≈1480), each: N bus – DS – CB – DS – [transformer tap] – DS – CB – DS – [line tap] – DS – CB – DS – S bus. Upper taps: transformer #1 X1 and the 230 kV T/L to Sycamore Canyon #2. Lower taps: transformer #2 X1 and the T/L to Sycamore Canyon #1.

**Crossings I verified at 10× (no connection, lines merely cross the bar):**
- Imperial Valley line over the 500 kV north bus at (462,1332);
- transformer #1 and #2 H1 leads over the 500 kV south bus at (1318,628) and (1318,1332);
- transformer X1 leads over the 230 kV north bus at (2100,628) and (2100,1332).
Each of these leads instead runs on to the mid-string tap, which is the breaker-and-a-half pattern.

## Deliberately excluded (scope = connectivity between external line terminals)
Surge arresters (3 LA), CVTs, the 12 kV tertiary circuits (4×45 MVAR capacitor banks, station-service transformers, H0X0 neutral grounds) and the 69 MVAR shunt reactors hanging off the bottom of each 230 kV bus. These are shunt/radial and change no terminal-to-terminal path.

## Uncertain / would want a second look
1. **Imperial Valley line entrance (x≈295–415, y≈1330).** There is a small assembly there — two motor-operated disconnects, a manual disconnect and two capacitor-like boxes — forming loops *above and below* a conductor that I read as continuous along y=1332 between the two tap dots. If that main conductor is in fact broken (i.e. a series element with bypass), my model omits a real device in the line. I modelled the line as a plain conductor from the terminal to the bay-1 tap.
2. **Bay 2 having no breaker** (see above) — read carefully but worth confirming.
3. Transformer internals: both are autotransformers with a 12 kV delta tertiary; I collapsed each to a single two-winding transformer node joining its 500 kV tap to its 230 kV tap, as the tertiary carries no external terminal.
4. Device x-positions were read off 4–6× crops and should be within a few pixels; the exact ordering DS–CB–DS in every string was read directly, not assumed.

EASY: the two 230 kV strings and the 500 kV bay 1 (clean, repetitive, well separated). HARD: deciding the bus crossings (no dot vs dot) and the Imperial Valley entrance assembly.