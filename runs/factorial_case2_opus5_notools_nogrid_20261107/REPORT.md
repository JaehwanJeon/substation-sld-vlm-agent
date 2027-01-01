Drawing: Central East Substation 500/230/12 kV one-line (Figure B-31). Coordinates are drawing pixels (image pixels x 1.6505).

COUNTS: 51 nodes = 4 bus, 3 terminal, 8 junction, 2 transformer, 9 breaker, 25 disconnect; 55 edges. Degree checks done: every terminal has 1 edge, every breaker/disconnect exactly 2, transformers 2 each.

NETS: four busbars, each continuous across its run with no section break visible: 500KV NORTH BUS (vertical, x~470), 500KV SOUTH BUS (x~1315), 230KV NORTH BUS (x~2096), 230KV SOUTH BUS (x~3037).

EASY (high confidence):
- The two 230 kV breaker-and-a-half bays between 230 N and 230 S bus (each: DS-CB-DS | DS-CB-DS | DS-CB-DS, six motor-operated disconnects and three breakers). The third mid-position of each bay taps up to a line terminal: upper bay -> 230KV T/L TO SYCAMORE CANYON #2, lower bay -> 230KV T/L TO SYCAMORE CANYON #1. The middle mid-position of each 230 kV bay carries only CVT/LA (no line leaving the sheet), so the two adjacent disconnects are joined directly.
- 500 kV BAY 1: full three-breaker string from 500 N to 500 S bus; its third mid-point (x~1027) taps left-to-right to the H1 bushing of AUTO TRANSFORMER #2.
- 500 kV BAY 2: only two motor-operated disconnects are drawn (no breakers), with the mid-point tapping to H1 of AUTO TRANSFORMER #1. Modelled exactly as drawn; breakers there may be future equipment.
- Each autotransformer's 230 kV side (X1) runs straight to the 230 kV NORTH bus with only surge arresters / CTs on the way - no breaker or disconnect drawn in that run.

HARD / UNCERTAIN:
1. The Imperial Valley 500 kV line entrance (left of the 500 kV north bus, drawing x~200-470, y~1290-1400) is too small to resolve at this scale. It appears to be an H / bypass arrangement of four motor-operated disconnects (two upper, two lower) with a fifth bypass switch in the middle and series capacitor-like elements. I modelled it as two parallel disconnect paths plus a middle bypass disconnect between them; the exact internal wiring is LOW confidence, though the end result - the line reaches the 500 kV NORTH bus through switching devices - is clear.
2. Whether the Imperial Valley line really lands on the 500 kV NORTH BUS (as drawn, the incoming conductor is at the same y as the BAY 1 string and crosses the bus at a dot) or instead taps the first mid-position of BAY 1 is my main topological doubt. I followed the drawing: line -> north bus, and BAY 1's first mid-position is a spare position with only CVT/LA.
3. Small in-line squiggle symbols along every string were read as CTs/bushings (not topology); only the rectangles were read as breakers and the circled 'M' symbols as motor-operated disconnects.

EXCLUDED per scope (no effect on terminal-to-terminal connectivity): CVTs, surge arresters, the 4x45 MVAR tertiary reactor/capacitor banks and station-service equipment of both autotransformers, and the two 69 MVAR shunt banks hanging off the 230 kV north and south buses (drawing y~1800-1900).
