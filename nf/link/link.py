"""The link stage: which row of the tables does each element of the drawing carry?

The tables do the assigning. A row claims a combination when the published data itself
covers it -- the class's own representative value, its printed band, or a kind that
spans voltages -- and everything else is left BLANK for the expert, whose decision and
reason, recorded in the review stage, are the record that counts.

No number is produced here. q, lam and beta are read from the locked CSVs
afterwards, by key, and a blank FAILS LOUDLY later: a node with no class reaches the
compute stage with nothing to evaluate and stops it, where a borrowed row would have
buried the hole under a plausible number.

The unit of assignment is the (kind, voltage_kv) COMBINATION, not the node. The decision is then spread to nodes.

Usage:
    python -m nf.link.link <network.json> --case data/component_fragility
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from .tables import Klass, Tables

LINKS_NAME = "links.json"


def combinations(nodes: list[dict]) -> list[dict]:
    """Unique (kind, voltage_kv) of a network, with counts and example labels."""
    groups: dict[tuple[str, float | None], list[dict]] = defaultdict(list)
    for n in nodes:
        groups[(n["kind"], n.get("voltage_kv"))].append(n)
    out = []
    for (kind, v), members in sorted(groups.items(),
                                     key=lambda kv: (kv[0][0], -1 if kv[0][1] is None else kv[0][1])):
        labels = [m["label"] for m in members if m.get("label")]
        out.append({"kind": kind, "voltage_kv": v, "n_nodes": len(members),
                    "node_ids": [m["id"] for m in members],
                    "examples": labels[:4]})
    return out


def settle(tables: Tables, kind: str, v: float | None) -> Klass | None:
    """What the tables themselves answer for one combination.

    A terminal goes through the DEADEND rows: a line crosses the edge of the drawing
    through its dead-end tower, which the SLD does not draw, and the functional
    terminal row itself says so. So (terminal, v) settles to the deadend row when one
    covers v exactly, and stays a judgment when none does -- where the expert either
    borrows a deadend row or sets terminal@ to attach no tower at all. Every other kind
    matches its own rows."""
    if kind == "terminal":
        return tables.match("deadend", v)
    return tables.match(kind, v)


def lookup_assignments(tables: Tables, combos: list[dict]) -> list[dict]:
    """The tables' own answers: a row where the published data covers the combination,
    a blank where it does not. The reason line cites which rule of covers() fired."""
    return [{"kind": c["kind"], "voltage_kv": c["voltage_kv"],
             "class_key": (m := settle(tables, c["kind"], c["voltage_kv"])) and m.key,
             "reason": _lookup_reason(c["kind"], c["voltage_kv"], m)}
            for c in combos]


def _lookup_reason(kind: str, v: float | None, m: Klass | None) -> str:
    if kind == "terminal":
        if m is None:
            if v is None:
                return ("blank: this line stub carries no voltage, so no deadend row "
                        "can claim its tower — a judgment, or set "
                        f"{kind}@ to attach no tower")
            return (f"blank: no deadend row covers {v:g} kV — borrowing one is a "
                    f"judgment, or set {kind}@ to attach no tower")
        return (f"boundary lookup: the line stub's dead-end tower — {v:g} kV is "
                f"{m.key}'s own analysed structure")
    if m is None:
        if v is None:
            return f"blank: the drawing carries no voltage and no {kind} row spans voltages"
        return f"blank: {v:g} kV falls in no published band of the {kind} rows"
    if m.voltage_kv is None:
        return f"lookup: {m.key} spans voltages, the kind alone decides"
    if v is not None and abs(v - m.voltage_kv) < 1e-9:
        return f"lookup: {v:g} kV is the class's own representative value"
    return f"lookup: {v:g} kV falls in the published band {m.band_text()} of {m.key}"


def check(combo: dict, chosen: str | None, tables: Tables) -> dict:
    """Compare one assignment against what the tables settle on their own.

    Never rewrites the assignment -- the whole value of the check is that it is visible
    and the judgment stays where it was made. For the lookup it is true by construction
    (the chooser IS the table); it earns its keep on the expert's answers.
    """
    settled: Klass | None = settle(tables, combo["kind"], combo["voltage_kv"])
    settled_key = settled.key if settled else None
    if settled_key is None:
        verdict = "judged"          # tables do not cover it; any answer is a judgment
    elif chosen == settled_key:
        verdict = "agrees"
    else:
        verdict = "differs"         # a lookup existed and the answer went elsewhere
    return {"verdict": verdict, "table_says": settled_key}


def status_of(chosen: str | None, tables: Tables) -> str:
    if chosen is None:
        return "unlinked"
    k = tables.classes.get(chosen)
    if k is None:
        return "invalid"            # a key that is not in the table at all
    return "ok" if k.has_value else "empty"


def _same_voltage(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) < 1e-9


def find_combo(links: dict, kind: str, voltage_kv: float | None) -> dict:
    for rec in links["combinations"]:
        if rec["kind"] == kind and _same_voltage(rec["voltage_kv"], voltage_kv):
            return rec
    raise KeyError(f"this drawing has no {kind} at {voltage_kv} kV")


def _spread(links: dict, rec: dict) -> None:
    """Push a combination's answer onto its nodes. Combinations are the unit of both
    judgment and correction, so this is the only way a node's class ever changes."""
    for nid in rec["node_ids"]:
        links["nodes"][nid] = {"class_key": rec["class_key"], "status": rec["status"],
                               "verdict": rec["check"]["verdict"]}


def set_class(links: dict, tables: Tables, kind: str, voltage_kv: float | None,
              class_key: str | None) -> dict:
    """An expert overrules one combination -- the point of the review stage.

    The tables' answer is not erased but moved aside into `lookup_said`, which is what
    the revert button reads. An answer the expert disagreed with stays legible: the
    record shows both what was proposed and what was decided.
    """
    if class_key is not None and class_key not in tables.classes:
        raise ValueError(f"no such class {class_key!r}")
    rec = find_combo(links, kind, voltage_kv)
    if "lookup_said" not in rec:
        rec["lookup_said"] = {"class_key": rec["class_key"], "reason": rec["reason"],
                              "by": rec.get("by", "lookup")}
    rec["class_key"] = class_key
    rec["by"] = "expert"
    rec["reason"] = "set by the expert in the review stage"
    rec["status"] = status_of(class_key, tables)
    rec["check"] = check(rec, class_key, tables)
    _spread(links, rec)
    return rec


def revert(links: dict, tables: Tables, kind: str, voltage_kv: float | None) -> dict:
    """Put the tables' answer back, exactly as it came."""
    rec = find_combo(links, kind, voltage_kv)
    said = rec.pop("lookup_said", None)
    if said is None:
        return rec                       # never overruled; nothing to put back
    rec["class_key"] = said["class_key"]
    rec["reason"] = said["reason"]
    rec["by"] = said.get("by", "lookup")
    rec["status"] = status_of(rec["class_key"], tables)
    rec["check"] = check(rec, rec["class_key"], tables)
    _spread(links, rec)
    return rec


def link(network_path: Path, case_dir: Path) -> dict:
    net = json.loads(network_path.read_text())
    tables = Tables(case_dir)
    combos = combinations(net["nodes"])

    linked_combos, nodes = [], {}
    for c, a in zip(combos, lookup_assignments(tables, combos)):
        chosen = a["class_key"]
        rec = {**{k: c[k] for k in ("kind", "voltage_kv", "n_nodes", "examples", "node_ids")},
               "class_key": chosen, "reason": a["reason"],
               "status": status_of(chosen, tables), "by": "lookup",
               "check": check(c, chosen, tables)}
        linked_combos.append(rec)
        for nid in c["node_ids"]:
            nodes[nid] = {"class_key": chosen, "status": rec["status"],
                          "verdict": rec["check"]["verdict"]}

    return {"network": str(network_path), "case": str(case_dir), "by": "lookup",
            "scenarios": tables.scenarios, "combinations": linked_combos, "nodes": nodes}


def read(path: Path) -> dict | None:
    """A links.json, or None when the run has not been linked."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write(path: Path, links: dict) -> None:
    path.write_text(json.dumps(links, indent=2) + "\n", encoding="utf-8")


def presence(links: dict, network_path: Path) -> dict:
    """Say how much of each combination is still on the drawing.

    The expert deletes elements (the 27.6 kV area, above all) after the linking ran, so
    a combination can outlive its nodes. Rather than silently re-linking on every look,
    the stale rows are shown as stale: each combination gets `present`, and nodes no
    longer drawn leave the view. The file itself is not touched.
    """
    ids = {n["id"] for n in json.loads(network_path.read_text(encoding="utf-8"))["nodes"]}
    for rec in links.get("combinations", []):
        rec["present"] = sum(1 for i in rec.get("node_ids", []) if i in ids)
    links["nodes"] = {k: v for k, v in links.get("nodes", {}).items() if k in ids}
    return links


# Why an element the sweep needs has no probability, in the words the page shows.
REASONS = {
    "not_linked": lambda key: "not in the linking: drawn or changed after the last Link — run Link again",
    "no_class": lambda key: "no component row assigned",
    "invalid_class": lambda key: f"assigned row {key} is not a row of the component tables",
    "no_value": lambda key: f"assigned row {key} has no published failure data",
}
CATEGORY = {"unlinked": "no_class", "invalid": "invalid_class", "empty": "no_value"}


def blockers(links: dict, tables: Tables, nodes: list[str]) -> list[dict]:
    """Every one of `nodes` that has no usable row, with why, in id order: the single
    definition of what stops a sweep, used both to refuse it (probabilities) and to show
    the engineer the list before asking (nf.compute.sweep.assessment).

    category: not_linked     the element is not in the linking at all (drawn after Link)
              no_class       linked, with no row assigned (status "unlinked")
              invalid_class  a row the tables do not have (status "invalid")
              no_value       a row with no published value (status "empty")
    """
    out = []
    for nid in nodes:
        rec = links["nodes"].get(nid)
        key = (rec or {}).get("class_key")
        status = status_of(key, tables)
        if status == "ok":
            continue
        cat = "not_linked" if rec is None else CATEGORY[status]
        out.append({"id": nid, "class_key": key, "status": status, "category": cat,
                    "reason": REASONS[cat](key)})
    return sorted(out, key=lambda b: b["id"])


class MissingAssignments(ValueError):
    """A sweep refused for elements with no usable row; `blockers` lists them (blockers())."""

    def __init__(self, found: list[dict]):
        self.blockers = found
        holes = sorted(f"{b['id']} ({b['class_key'] or 'no class'}, {b['status']})" for b in found)
        super().__init__(f"{len(holes)} element(s) carry no number and must be resolved "
                         f"before computing: {', '.join(holes)}")


def probabilities(links: dict, tables: Tables, scenario: str, x: float,
                  nodes: list[str] | None = None) -> dict[str, float]:
    """{node id -> probability it is down} at one point of one scenario's axis, for
    `nodes` (by default every node of the linking). The compute stage asks it for the
    components a sweep depends on (substation.curve).

    Stops on a drawing that still has holes in it, and names all of them at once
    rather than one per run: an expert deletes the 27.6 kV area in one pass, not ten.
    This is the loud failure the blank exists to cause -- see the module docstring.
    A hole is judged against the tables as they are, so an element missing from the
    linking, or carrying a row the tables do not have, is named like any other.
    """
    ids = list(links["nodes"]) if nodes is None else list(nodes)
    keys = {nid: (links["nodes"].get(nid) or {}).get("class_key") for nid in ids}
    found = blockers(links, tables, ids)
    if found:
        raise MissingAssignments(found)     # a ValueError, with the same message as before
    return {nid: tables.classes[key].p(scenario, x) for nid, key in keys.items()}


def summarize(links: dict) -> str:
    tally: dict[str, int] = defaultdict(int)
    for n in links["nodes"].values():
        tally[n["status"]] += 1
    lines = [f"{links['by']}: {len(links['combinations'])} combinations -> {len(links['nodes'])} nodes",
             "  " + ", ".join(f"{k}={v}" for k, v in sorted(tally.items()))]
    for c in links["combinations"]:
        v = "blank" if c["voltage_kv"] is None else f"{c['voltage_kv']:g}"
        mark = {"agrees": " ", "judged": "?", "differs": "!"}[c["check"]["verdict"]]
        lines.append(f" {mark} {c['kind']:12} {v:6} x{c['n_nodes']:<3} -> "
                     f"{c['class_key'] or '(blank)':16} [{c['status']}]  {c['reason']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("network", type=Path, help="a run's network.json")
    ap.add_argument("--case", type=Path, required=True, help="case dir holding the two tables")
    ap.add_argument("--out", type=Path, default=None,
                    help=f"where to write (default: {LINKS_NAME} beside the network)")
    args = ap.parse_args(argv)

    links = link(args.network, args.case)
    out = args.out or args.network.parent / LINKS_NAME
    write(out, links)
    print(summarize(links))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
