"""The shared network the model draws on and the expert verifies — one source of truth.

This replaces the old submission vocabulary (a block of YAML text the model wrote in
one shot). The difference is not cosmetic:

  * Connection is construction, not judgement. `connect()` refuses endpoints that were
    never placed, so the class of error that dominated the first real sessions — edges
    referring to node ids that do not exist — cannot be expressed at all.
  * The graph is built incrementally, so the expert reviews a picture that is already
    the deliverable, rather than a text proposal that still has to be interpreted.
  * Every element carries provenance (which step placed it, which crop it was read
    from, who authored it, whether an expert has approved it), which is the record the
    comparison experiment needs.

Coordinates are stored in base-render pixels — the same coordinate system the crop
tool uses — so the console can draw the graph over the source drawing directly.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import networkx as nx

# Element kinds the model may place. Deliberately small: this is a connectivity model
# for fragility analysis, not a full electrical model. tools.py builds the place_node
# description and its `kind` enum from this table, so what is listed here is exactly
# what the model is offered.
#   terminals — expected number of connections; the gate uses it to spot half-wired kit
#   failable  — whether the fragility engine treats it as a component that can fail
#               (nf/compute/substation.py): junctions are connection points, not
#               equipment; a terminal stands for the line's dead-end structure outside
#               the fence, which the link stage attaches through the deadend rows.
KINDS: dict[str, dict] = {
    "terminal":    {"terminals": 1, "failable": True,
                    "desc": "external line terminal — where a line crosses the edge of "
                            "the drawing; exactly one connection"},
    "bus":         {"terminals": 0, "failable": True,
                    "desc": "busbar segment — any number of connections"},
    "breaker":     {"terminals": 2, "failable": True, "desc": "circuit breaker (ANSI 52)"},
    "disconnect":  {"terminals": 2, "failable": True,
                    "desc": "disconnect switch / isolator (ANSI 89)"},
    "transformer": {"terminals": 2, "failable": True, "desc": "two-winding transformer"},
    "junction":    {"terminals": 0, "failable": False,
                    "desc": "point where three or more conductors meet with no device "
                            "between them; not equipment, never fails"},
    # Retired from the model's vocabulary 2026-09-16 (prompt v6): no model ever placed
    # either in the paper runs. `line` was never used at all. `deadend` towers stand
    # outside the fence and are not drawn; the fragility engine attaches them to the
    # terminal instead (link.settle -> deadend rows), so a tower node is not
    # needed. Uncomment to let the canvas place tower nodes again.
    # "line":        {"terminals": 2, "failable": True,
    #                 "desc": "line / cable / conductor run drawn as equipment"},
    # "deadend":     {"terminals": 2, "failable": True,
    #                 "desc": "dead-end / termination tower on a line exit (often outside "
    #                         "the fence and not drawn — place only if the drawing shows it)"},
}


@dataclass
class Node:
    id: str
    kind: str
    label: str = ""
    x: int = 0                       # base-render pixels
    y: int = 0
    voltage_kv: float | None = None
    step: int = 0                    # loop step that placed it (provenance)
    region: list[int] | None = None  # crop region it was read from (provenance)
    approved: bool = False           # an expert has signed off on this element
    by: str = "model"                # who authored it: "model" or "expert"
    edited: bool = False             # an expert changed it after the model placed it
    late: bool = False               # placed after the inventory was closed — wants a second look


@dataclass
class Edge:
    a: str
    b: str
    step: int = 0
    region: list[int] | None = None
    approved: bool = False
    by: str = "model"


class NetworkGraph:
    """Mutable network state. Every mutating call either succeeds or raises ValueError
    with a message written for the model to act on."""

    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self._seq = 0

    # ── mutation ────────────────────────────────────────────────
    def place(self, kind: str, x: int, y: int, label: str = "", node_id: str | None = None,
              voltage_kv: float | None = None, step: int = 0,
              region: list[int] | None = None, by: str = "model",
              late: bool = False) -> Node:
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}. Allowed: {', '.join(KINDS)}")
        if node_id:
            if node_id in self.nodes:
                raise ValueError(f"node id {node_id!r} already exists — pick another id, "
                                 f"or use relabel/move if you meant to change that node")
        else:
            self._seq += 1
            node_id = f"n{self._seq}"
            while node_id in self.nodes:
                self._seq += 1
                node_id = f"n{self._seq}"
        n = Node(id=node_id, kind=kind, label=label, x=int(x), y=int(y),
                 voltage_kv=voltage_kv, step=step, region=region, by=by, late=late,
                 approved=(by == "expert"))   # what the expert draws is approved by the act
        self.nodes[node_id] = n
        return n

    def connect(self, a: str, b: str, step: int = 0, region: list[int] | None = None,
                by: str = "model") -> Edge:
        """Connect two placed nodes. The endpoint check is the whole point: an edge to a
        node that was never placed is refused here rather than discovered downstream."""
        for end in (a, b):
            if end not in self.nodes:
                raise ValueError(
                    f"cannot connect: {end!r} has not been placed. Place it with place_node "
                    f"first, or use one of the existing ids: {self.id_hint()}")
        if a == b:
            raise ValueError(f"cannot connect {a!r} to itself")
        if self.has_edge(a, b):
            raise ValueError(f"{a} and {b} are already connected")
        e = Edge(a=a, b=b, step=step, region=region, by=by, approved=(by == "expert"))
        self.edges.append(e)
        return e

    def remove(self, node_id: str) -> int:
        """Remove a node and every edge touching it. Returns the number of edges removed."""
        if node_id not in self.nodes:
            raise ValueError(f"no such node {node_id!r}. Existing ids: {self.id_hint()}")
        before = len(self.edges)
        self.edges = [e for e in self.edges if node_id not in (e.a, e.b)]
        del self.nodes[node_id]
        return before - len(self.edges)

    def disconnect(self, a: str, b: str) -> None:
        n = len(self.edges)
        self.edges = [e for e in self.edges if {e.a, e.b} != {a, b}]
        if len(self.edges) == n:
            raise ValueError(f"{a} and {b} are not connected")

    def split(self, a: str, b: str, kind: str, x: int, y: int, by: str = "expert") -> Node:
        """Insert a new node of `kind` into the connection a — b, at (x, y).

        One act, not three: the edge goes, the node arrives already wired to both ends,
        so the graph is never seen half-way (and one undo puts it all back). The new node
        inherits the voltage its two neighbours agree on; if they disagree or neither has
        one, it is left blank for the expert to set."""
        if not self.has_edge(a, b):
            raise ValueError(f"{a} and {b} are not connected — nothing to split")
        va, vb = self.nodes[a].voltage_kv, self.nodes[b].voltage_kv
        v = va if va == vb else (va if vb is None else vb if va is None else None)
        n = self.place(kind, x, y, voltage_kv=v, by=by)
        self.disconnect(a, b)
        self.connect(a, n.id, by=by)
        self.connect(n.id, b, by=by)
        return n

    def update(self, node_id: str, label: str | None = None, kind: str | None = None,
               voltage_kv: float | None = None, x: int | None = None, y: int | None = None,
               by: str = "model") -> Node:
        if node_id not in self.nodes:
            raise ValueError(f"no such node {node_id!r}. Existing ids: {self.id_hint()}")
        n = self.nodes[node_id]
        if by == "expert" and n.by == "model":
            n.edited = True          # the correction rate is the review measurement
        if kind is not None:
            if kind not in KINDS:
                raise ValueError(f"unknown kind {kind!r}. Allowed: {', '.join(KINDS)}")
            n.kind = kind
        if label is not None:
            n.label = label
        if voltage_kv is not None:
            n.voltage_kv = voltage_kv
        if x is not None:
            n.x = int(x)
        if y is not None:
            n.y = int(y)
        return n

    # ── queries ─────────────────────────────────────────────────
    def has_edge(self, a: str, b: str) -> bool:
        return any({e.a, e.b} == {a, b} for e in self.edges)

    def degree(self, node_id: str) -> int:
        return sum(1 for e in self.edges if node_id in (e.a, e.b))

    def listing(self) -> str:
        """Everything drawn so far, in text — the model reading its own work back.

        A feedback picture only ever covers one region, and `summary()` is only counts,
        so after forty elements there is no way for the model to check what it already
        has. The clean-room subagent could re-read the file it had written, and used
        that to catch its own mistakes (it found a malformed line that way, and it
        cited earlier readings back to itself dozens of steps later). This is that,
        for a graph that is built through tool calls instead of written out.
        """
        if not self.nodes:
            return "Nothing has been placed yet."
        out: list[str] = []
        by_kind: dict[str, list[Node]] = {}
        for n in self.nodes.values():
            by_kind.setdefault(n.kind, []).append(n)
        for kind in sorted(by_kind):
            out.append(f"{kind} ({len(by_kind[kind])}):")
            for n in sorted(by_kind[kind], key=lambda m: (m.y, m.x)):
                flags = (" [late addition]" if n.late else "") \
                        + (" [drawn by the expert]" if n.by == "expert" else "")
                lab = f" {n.label!r}" if n.label else ""
                kv = f" {n.voltage_kv}kV" if n.voltage_kv is not None else ""
                out.append(f"  {n.id}{lab}{kv} at ({n.x},{n.y}) — "
                           f"{self.degree(n.id)} connection(s){flags}")
        if self.edges:
            out.append(f"\nconnections ({len(self.edges)}):")
            for e in self.edges:
                a, b = self.nodes.get(e.a), self.nodes.get(e.b)
                na = f"{e.a}({a.label})" if a and a.label else e.a
                nb = f"{e.b}({b.label})" if b and b.label else e.b
                out.append(f"  {na} — {nb}")
        else:
            out.append("\nNothing is connected yet.")
        return "\n".join(out)

    def id_hint(self, limit: int = 20) -> str:
        ids = list(self.nodes)
        shown = ", ".join(ids[:limit])
        return shown + (f" ... (+{len(ids) - limit} more)" if len(ids) > limit else "") or "(none placed yet)"

    def summary(self) -> str:
        kinds: dict[str, int] = {}
        for n in self.nodes.values():
            kinds[n.kind] = kinds.get(n.kind, 0) + 1
        parts = ", ".join(f"{k}={v}" for k, v in sorted(kinds.items()))
        return (f"nodes={len(self.nodes)} edges={len(self.edges)}"
                + (f" ({parts})" if parts else ""))

    # ── export ──────────────────────────────────────────────────
    def to_networkx(self) -> nx.Graph:
        g = nx.Graph()
        for n in self.nodes.values():
            g.add_node(n.id, kind=n.kind, label=n.label, x=n.x, y=n.y,
                       voltage_kv=("" if n.voltage_kv is None else n.voltage_kv),
                       approved=n.approved)
        for e in self.edges:
            g.add_edge(e.a, e.b, approved=e.approved)
        return g

    def to_dict(self) -> dict:
        return {"nodes": [asdict(n) for n in self.nodes.values()],
                "edges": [asdict(e) for e in self.edges]}

    @classmethod
    def from_dict(cls, d: dict) -> "NetworkGraph":
        g = cls()
        for nd in d.get("nodes", []):
            n = Node(**{k: v for k, v in nd.items() if k in Node.__dataclass_fields__})
            g.nodes[n.id] = n
        g.edges = [Edge(**{k: v for k, v in ed.items() if k in Edge.__dataclass_fields__})
                   for ed in d.get("edges", [])]
        # restore the auto-id counter, or a reloaded graph would hand out ids that exist
        for nid in g.nodes:
            if nid.startswith("n") and nid[1:].isdigit():
                g._seq = max(g._seq, int(nid[1:]))
        return g

    @classmethod
    def load(cls, out_dir: Path) -> "NetworkGraph":
        f = Path(out_dir) / "network.json"
        if not f.exists():
            return cls()
        return cls.from_dict(json.loads(f.read_text(encoding="utf-8")))

    def save(self, out_dir: Path) -> None:
        """network.json = our state incl. coordinates and provenance (the record);
        network.graphml = plain interchange any networkx/yEd/Gephi user can open."""
        (out_dir / "network.json").write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        nx.write_graphml(self.to_networkx(), out_dir / "network.graphml")

    def provenance(self) -> dict:
        """Who authored what — the review effect, counted. This is the number the
        comparison experiment reports, and it comes free from the record."""
        n = list(self.nodes.values())
        return {"nodes_total": len(n), "edges_total": len(self.edges),
                "by_model": sum(1 for x in n if x.by == "model"),
                "by_expert": sum(1 for x in n if x.by == "expert"),
                "model_corrected_by_expert": sum(1 for x in n if x.edited),
                "edges_by_model": sum(1 for e in self.edges if e.by == "model"),
                "edges_by_expert": sum(1 for e in self.edges if e.by == "expert")}


# ───────────────────────── machine gate ─────────────────────────
def check(g: NetworkGraph) -> tuple[bool, str]:
    """Check graph completeness without imposing a power-flow direction.

    Electrically separate terminal groups can be valid in the intact drawing.
    Their topology is reported for expert review, not rejected here.
    """
    if not g.nodes:
        return False, "The network is empty — nothing has been placed."

    problems: list[str] = []

    isolated = [n.id for n in g.nodes.values() if g.degree(n.id) == 0]
    if isolated:
        problems.append(f"{len(isolated)} node(s) connect to nothing: {isolated[:10]}")

    underwired = [f"{n.id}({n.kind}, {g.degree(n.id)}/{KINDS[n.kind]['terminals']})"
                  for n in g.nodes.values()
                  if KINDS[n.kind]["terminals"] and g.degree(n.id) < KINDS[n.kind]["terminals"]]
    if underwired:
        problems.append(f"{len(underwired)} element(s) have fewer connections than terminals: "
                        f"{underwired[:10]}")

    nxg = g.to_networkx()
    terminals = {n.id for n in g.nodes.values() if n.kind == "terminal"}
    if len(terminals) < 2:
        problems.append("fewer than two external line terminals (terminal nodes)")

    terminal_groups = [sorted(terminals.intersection(comp))
                       for comp in nx.connected_components(nxg)]
    terminal_groups = sorted((group for group in terminal_groups if group),
                             key=lambda group: group[0])
    report = (f"{g.summary()} components={nx.number_connected_components(nxg)} "
              f"external_terminals={len(terminals)} terminal_groups={terminal_groups}")
    if problems:
        return False, f"Graph check failed. {report}. Problems: " + " | ".join(problems)
    return True, (f"Graph check passed. {report}. Review the intact terminal groups "
                  "against the one-line diagram.")
