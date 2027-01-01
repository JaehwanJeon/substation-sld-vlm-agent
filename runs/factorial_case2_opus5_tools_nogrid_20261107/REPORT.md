## What I extracted
Central East Substation (Sunrise Powerlink, Fig. B-31), 500/230 kV.

**Counts:** 4 buses, 3 external line terminals, 2 autotransformers, 9 breakers, 24 disconnects, 9 junctions; 54 edges; one connected component.

**Topology read from the drawing**
- 500 kV: two buses (NORTH x≈467, SOUTH x≈1320), both continuous over their length (checked for gaps/bus-section devices — none found).
  - BAY 1 (y≈1405) is a full breaker-and-a-half string: NB – D – CB – D – [tap: Imperial Valley line] – D – CB – D – [tap: Auto-Xfmr #2 H1] – D – CB – D – SB.
  - BAY 2 (y≈832) contains only two disconnects with the Auto-Xfmr #1 H1 tap between them (no breakers drawn — verified across the whole span at high zoom). This looks like a provisional/future bay, but I drew what is on the sheet.
- The Imperial Valley line, the two transformer H1 leads and the two transformer X1 leads all *cross* busbars without a connection dot; I zoomed on each crossing at 12× and confirmed no junction dot, so no connection was made there.
- 230 kV: two buses (NORTH x≈2099, SOUTH x≈3038), each row a breaker-and-a-half string with 3 breakers; the middle taps are Auto-Xfmr X1 (x≈2425) and the Sycamore Canyon line (x≈2729). Upper string ↔ Xfmr #1 / SycCyn #2, lower string ↔ Xfmr #2 / SycCyn #1.

## EASY
The two 230 kV strings and 500 kV BAY 1 — clean, unambiguous breaker/disconnect sequences, dots clearly visible at bus attachments and taps.

## HARD / UNCERTAIN
1. **The series apparatus on the 500 kV Imperial Valley line (x≈350–420, y≈1300–1420).** The main conductor is *interrupted* between two dots at x≈354 and x≈411; the two dots are bridged by two parallel branches (upper: switch–[box]–switch; lower: switch–…capacitor bank…–switch, with a second box in parallel). It reads like a series-capacitor platform with a bypass path. I modelled it as four disconnects in two parallel branches between junctions j_scl and j_scr; the boxes (likely MOV / bypass device / capacitor) and the attached grounding switches were treated as plain conductor or ignored. Connectivity between terminals is preserved, but the device inventory there is my interpretation — worth a second look.
2. **BAY 2 having no breaker** — unusual; please confirm.
3. Transformer nodes were placed on the series/common winding of each autotransformer; the 12 kV tertiary (Y1/Y2), its 4×45 MVAR capacitor banks and the station-service feed were excluded as outside the scope (they cannot carry connectivity between external terminals).
4. The 69 MVAR shunt banks hung off the bottom of both 230 kV buses, all CVTs and surge arresters, were excluded for the same reason.
5. Exact x of a few devices is ±5 px (symbol centre vs. blade hinge); all were checked against the drawing with view_network and sit on their symbols.
