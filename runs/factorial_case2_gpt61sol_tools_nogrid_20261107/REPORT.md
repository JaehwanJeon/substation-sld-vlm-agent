# Extraction review

## Scope and inventory
Extracted the external-line connectivity model for Central East Substation from the supplied drawing alone. The model has 55 elements and 59 connections: 3 external terminals, 4 busbars, 11 junctions, 24 disconnects, 11 provisionally classified breakers, and 2 autotransformers.

The external terminals are Imperial Valley 500 kV and Sycamore Canyon #1 and #2 at 230 kV. Each has exactly one connection. Every breaker/disconnect has two connections; each retained junction has three. The final graph check passed, with one connected component containing all three external terminals.

## EASY
The four busbars are separately continuous, with no sectioning device or gap found. The lower 500 kV string and both 230 kV breaker strings were legible after magnification. Transformer primary and secondary leads were followed to their individual bay taps. Crossings of those leads with the busbars have no joining dot and were not connected to the buses. Placement overlays were checked for switches, breakers, junctions, terminals, transformer windings and buses.

## HARD / UNCERTAIN
The Imperial Valley series-compensation assembly needs engineering review. Its two boxed parallel-contact glyphs at (382,1280) and (382,1427), IDs cscU and cscB, are provisionally classified as breakers. Their physical branch routing is legible, but their exact equipment classification is less certain than the other breaker symbols.

The passive series-capacitor section between jscBL and jscBR is represented as an AC conducting connection, since the allowed kinds contain no capacitor. This connection is an explicit modelling approximation, not a claim that the printed capacitor symbol is plain wire. If capacitor failure/isolation behaviour is required, this portion needs a richer device ontology. No distinct branch junctions were merged to hide this uncertainty.

Transformer voltage fields are 0 as an unspecified/multiple-voltage placeholder, not a physical 0 kV rating; the printed labels retain their 500/230-12 kV designation.

## Scope exclusions
Excluded CT/CVT and surge-arrester instrumentation, grounding branches, spare equipment, unused future stubs, 230 kV shunt-reactor branches, and local 12 kV tertiary compensation/station-service branches. These do not form paths between the three external transmission-line terminals. Only the primary-to-secondary connectivity of each autotransformer is retained.
