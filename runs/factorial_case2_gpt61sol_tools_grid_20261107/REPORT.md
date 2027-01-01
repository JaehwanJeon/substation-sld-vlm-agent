# Extraction review

## Scope and counts
External-line connectivity model for Central East Substation. Drawn: 55 elements and 59 connections: 4 buses, 11 junctions, 3 external line terminals, 24 disconnects, 11 breakers, and 2 transformers.

The three external line ends are Imperial Valley and Sycamore Canyon #1/#2. Each terminal has exactly one connection; all breakers, disconnects, and transformers have two. All junctions have three. Final graph check passed, with one connected component containing all three external terminals. This is structural connectivity, not a determination of operating switch states.

## EASY / high confidence
The four continuous vertical busbars, lower 500 kV three-breaker string, both 230 kV three-breaker strings, and their line/transformer taps were clearly readable. The upper 500 kV bay contains two disconnects and a transformer tap, with no breaker shown. Both transformer winding conductors were followed across the adjacent buses; undotted bus crossings were not connected. Regional overlays were checked against the symbols.

## HARD / UNCERTAIN — Imperial Valley compensation assembly
The apparatus around drawing x=350–415, y=1275–1430 warrants expert review. Four disconnects and four distinct branch junctions were retained. The two boxed double-bar symbols were interpreted as bypass breakers (cbsc1 and cbsc2); that classification is less certain than the nine conventional main-bay breaker symbols.

The connection jsc3–jsc4 represents AC continuity through the passive series-capacitor bank, NOT a literal bare-wire short. No capacitor kind is available. Its two endpoint junctions were kept distinct, and the parallel lower bypass device was retained rather than collapsing the assembly. This connection is a connectivity-only approximation and is the principal limitation of the submitted model. A physical-device or impedance model needs the capacitor represented explicitly.

## Scope exclusions and metadata
Metering transformers, surge arresters, grounding contacts, grounded shunt reactors/capacitors, spare dead-end stubs, and tertiary station-service branches were omitted because they do not provide paths between the external transmission-line terminals. The two autotransformers represent their 500/230 kV connectivity; their 12 kV auxiliary branches are outside this scope. Their voltage field is 0 as an unassigned cross-voltage value, not an actual winding voltage; winding ratings remain in their printed labels.

No other connections were placed with reduced confidence.