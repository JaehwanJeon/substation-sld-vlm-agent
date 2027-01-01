# Case 1 table: GED and elapsed time, 3 models x tools on/off (2026-11-07)

Six cells (tools = tools + grid, without = no tools + no grid), each scored against
`runs/SLD_benchmark1/network.json` (161 nodes / 180 edges, sha 23e8b42c…). Runs, reference and
controllers are read only; `source_hashes_{before,after}.sha256` cover them.

| Path | What it holds |
|---|---|
| `build_mapping.py` | physical-object correspondence rules, per-run bus / 500 kV terminal tables, overrides, open alternatives |
| `mapping/<cell>.csv` | one row per candidate node (matched or cand_only) and per unreached reference node (ref_only), with basis and reason |
| `mapping/alternatives.json` | readings left open, scored separately |
| `count_ged.py` | V+/V-/E+/E- count from the CSV, edit application check, elapsed time and model IDs |
| `check_count.py` | hand-made graphs (missing degree-2 node = 1 + 2 + 1, swapped taps, rejections) |
| `out/summary.json`, `out/<cell>_edits.csv` | results and every edit operation |

Inside the container, from the repo root:

    python3 -I -B cases/benchmark1/analysis/case1_table_ged_20261107/build_mapping.py
    python3 -I -B cases/benchmark1/analysis/case1_table_ged_20261107/check_count.py
    python3 -I -B cases/benchmark1/analysis/case1_table_ged_20261107/count_ged.py

Wall time is the controller's `finished - started` for the run's subprocess (`execution.json`), the same boundary
for tools and no-tools. `usage.json seconds_total` is kept for comparison only: the tools driver measures first to
last step start (`nf/extract/drivers.py` finish, last call excluded), the no-tools baseline its whole lifetime
(`nf/extract/baseline.py` close).
