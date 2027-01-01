# VLM agents for substation models from single-line diagrams

Code and results for the paper "Vision-language model agents for constructing substation models from single-line diagrams for fragility assessment".

A vision-language model (VLM) agent builds an attributed graph of a substation from its single-line diagram (SLD). An engineer reviews and corrects the graph in a web interface. The reviewed graph is then combined with component failure probabilities to estimate the joint distribution of terminal connectivity states by Monte Carlo simulation.

    SLD ─extract─▶ network.json ─review─▶ signed network.json ─link─▶ links.json
        ─compute─▶ curve_<scenario>_connectivity.json ─▶ figures

## Contents

| Path | What it holds |
|---|---|
| `nf/` | the code, one subpackage per stage: `extract` (agent and tools), `review` (web interface), `link`, `compute`, `figures` |
| `prompts/` | the system prompts: `extract_topology_v6_canvas.md` (with tools) and `extract_topology_v6_baseline.md` (without tools) |
| `runs/` | for each case, the twelve model runs (three VLMs, with and without tools, with and without the grid) and the engineer-reviewed reference model (`SLD_benchmark1` for Case 1, `cpuc_sunrise_centraleast_500-230kV_figB-31` for Case 2) |
| `cases/benchmark1/` | Case 1 graph edit distance results and scripts |
| `cases/centraleast/` | Case 2 graph edit distance results and scripts |
| `figures/` | the scripts for the result figures of the paper and the data they read (`figures/data/`); outputs go to `figures/output/` |

Case 2 is the Central East Substation SLD from the Sunrise Powerlink Project Draft EIR/EIS (California Public Utilities Commission, 2008, Figure B-31).

## Setup

Python 3.10 or later:

    pip install -r requirements.txt
    pip install -e . --no-deps

The `Dockerfile` builds the environment used for the paper.

API keys are read from the environment only: `ANTHROPIC_API_KEY` for `--provider anthropic`, `OPENAI_API_KEY` for `--provider openai-responses`. A run whose key is missing stops at startup.

## Commands

From the repository root:

    python -m nf.extract --provider anthropic --image <SLD.pdf|png> \
        --prompt prompts/extract_topology_v6_canvas.md --out runs/<run>
    python -m nf.extract.baseline --provider openai-responses --image <SLD.pdf|png> \
        --prompt prompts/extract_topology_v6_baseline.md --out runs/<run>

    python -m nf.review.server                 # the review interface, on port 8600
    python -m nf.link.link runs/<run>/network.json --case <tables folder>
    python -m nf.compute runs/<run> --scenario s2 s3 s4 s5 --case <tables folder>

    python figures/fig_case2_three_models.py
    python figures/fig_case2_opus5_lead_comparison.py
    python figures/draw_terminal_labels.py
    python figures/fig_tool_usage.py --out figures/output
    python figures/fig_case2_joint_pmf_bar.py figures/data/joint_case2_s4_p100.json figures/output/fig_case2_joint_pmf_bar.pdf
    python figures/fig_connectivity.py

A run is reviewed and submitted in the review interface before `nf.compute` sweeps it.

## License

MIT License. See `LICENSE`.
