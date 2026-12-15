"""Choose the nodes of a blueprint from the Lean code itself, for projects that have no map.

Starting from the main theorems, every declaration they depend on (by name) is collected, and the
dominator tree of that graph is computed: X dominates Y when every chain of uses from the main
theorems down to Y passes through X. A declaration that dominates a large share of the
development is a milestone of the proof. Nodes are the milestones, largest first, skipping
wrappers (a declaration that dominates nearly as much as the milestone above it is the same step),
plus declarations whose docstrings cite the paper and any the caller pins. Edges between nodes are
the uses between them, followed through the declarations left out. Each node's docstring becomes
a text fragment from the authors.
"""
from __future__ import annotations

import re

from .leanscan import Project

CITE = re.compile(r"\b(Theorem|Lemma|Proposition|Corollary|Definition)\s+([A-Z]?\d+(?:\.\d+)*)")
ROOT = "<root>"


def dominators(succ: dict[str, list[str]], root: str = ROOT) -> tuple[dict, list]:
    """Immediate dominators (Cooper, Harvey and Kennedy), and a postorder of the reachable nodes."""
    order, seen, stack = [], {root}, [(root, iter(succ.get(root, [])))]
    while stack:
        n, it = stack[-1]
        for m in it:
            if m not in seen:
                seen.add(m)
                stack.append((m, iter(succ.get(m, []))))
                break
        else:
            order.append(n)
            stack.pop()
    rpo = order[::-1]
    idx = {n: i for i, n in enumerate(rpo)}
    pred: dict[str, list[str]] = {n: [] for n in rpo}
    for n in rpo:
        for m in succ.get(n, []):
            if m in pred:
                pred[m].append(n)
    idom = {root: root}

    def meet(a, b):
        while a != b:
            while idx[a] > idx[b]:
                a = idom[a]
            while idx[b] > idx[a]:
                b = idom[b]
        return a
    changed = True
    while changed:
        changed = False
        for n in rpo[1:]:
            ps = [p for p in pred[n] if p in idom]
            new = ps[0]
            for p in ps[1:]:
                new = meet(p, new)
            if idom.get(n) != new:
                idom[n] = new
                changed = True
    return idom, order


def select(project: Project, roots: list[str], size: int = 100, pins=(), chain: float = 0.85,
           undocumented: int = 400) -> dict:
    """Pick about ``size`` declarations; return selection data (nodes, dominator info, closure)."""
    missing = [r for r in roots if r not in project.decls]
    if missing:
        raise ValueError(f"main theorem(s) not found in the project: {', '.join(missing)}")
    closure = project.closure(roots)
    succ = {ROOT: list(roots)}
    for c in closure:
        succ[c] = sorted(u for u in project.uses(c) if u in closure)
    idom, order = dominators(succ)
    kids: dict[str, list[str]] = {}
    for n, d in idom.items():
        if n != ROOT:
            kids.setdefault(d, []).append(n)
    weight: dict[str, int] = {}
    for n in order:
        weight[n] = 1 + sum(weight[k] for k in kids.get(n, []))

    def selected_dominator(n, chosen):
        d = idom.get(n, ROOT)
        while d != ROOT and d not in chosen:
            d = idom[d]
        return d
    # the definitions the main theorems are stated with always get a node
    stated_with = [u for r in roots for u in sorted(project.decls[r].uses_statement)
                   if u in closure and project.decls[u].is_definition]
    chosen: list[str] = list(dict.fromkeys(list(roots) + stated_with + [p for p in pins if p in closure]))
    cited = [c for c in closure if CITE.search(project.decls[c].doc)]
    chosen += [c for c in sorted(cited, key=lambda c: -weight.get(c, 0)) if c not in chosen]
    for n in sorted(closure, key=lambda c: (-weight.get(c, 0), c)):
        if len(chosen) >= size:
            break
        if n in chosen:
            continue
        top = selected_dominator(n, set(chosen))
        if top != ROOT and weight[n] >= chain * weight[top]:
            continue                              # a wrapper of a chosen milestone: same step
        if weight[n] < 3:
            break
        if not project.decls[n].doc and weight[n] < undocumented:
            continue                              # an undocumented step must own a large share to count
        chosen.append(n)
    return {"nodes": chosen, "idom": idom, "weight": weight, "closure": closure, "cited": cited}


def collapsed_edges(project: Project, chosen: list[str]) -> list[dict]:
    """Uses between chosen declarations, followed through the declarations left out."""
    keep = set(chosen)
    edges = []
    for n in chosen:
        d = project.decls[n]
        for kind, start in (("statement", d.uses_statement), ("proof", d.uses_body)):
            reached, seen, todo = {}, set(), [(u, (u,)) for u in sorted(start)]
            while todo:
                u, path = todo.pop()
                if u in seen or u not in project.decls or u == n:
                    continue
                seen.add(u)
                if u in keep:
                    reached.setdefault(u, path)
                    continue
                todo += [(v, path + (v,)) for v in sorted(project.uses(u))]
            for t, path in sorted(reached.items()):
                edges.append({"from": n, "to": t, "kind": kind, "from_lean": True,
                              "via": list(path[:-1])})
    # a dependency found through the statement is not repeated for the proof
    seen_pairs = {(e["from"], e["to"]) for e in edges if e["kind"] == "statement"}
    edges = [e for e in edges if e["kind"] == "statement" or (e["from"], e["to"]) not in seen_pairs]
    # transitive reduction of proof uses: a -> c is dropped when a reaches c through another node
    out: dict[str, set] = {}
    for e in edges:
        out.setdefault(e["from"], set()).add(e["to"])

    def reach(a, skip):
        seen, todo = set(), [b for b in out.get(a, ()) if b != skip]
        while todo:
            b = todo.pop()
            if b not in seen:
                seen.add(b)
                todo += out.get(b, ())
        return seen
    return [e for e in edges if e["kind"] == "statement" or e["to"] not in reach(e["from"], e["to"])]


def node_id(name: str, taken: set) -> str:
    base = re.sub(r"[^A-Za-z0-9:_.\-]+", "-", name.split(".")[-1]).strip("-") or "node"
    nid, k = base, 2
    while nid in taken:
        nid = f"{base}-{k}"
        k += 1
    taken.add(nid)
    return nid


def build(project: Project, roots: list[str], *, size=100, pins=(), title="", lean=None,
          doc_source=None, chapters=None, undocumented: int = 400) -> dict:
    """A greenprint skeleton (see greenprint.blueprint) chosen from the code.

    ``chapters`` maps a declaration name to a chapter id; by default each node goes in the chapter
    of the largest milestone directly below the main theorems that dominates it."""
    sel = select(project, roots, size=size, pins=pins, undocumented=undocumented)
    chosen = sel["nodes"]
    taken: set = set()
    ids = {n: node_id(n, taken) for n in chosen}
    idom, weight = sel["idom"], sel["weight"]
    if chapters is None:
        # a chapter per milestone that owns a sizeable share (but at most half) of the development
        keep = set(chosen)
        total = len(sel["closure"])

        def chosen_dom(n):
            d = idom.get(n, ROOT)
            while d != ROOT and d not in keep:
                d = idom[d]
            return d
        heads = {}
        for n in chosen:
            head, d = n, n
            while d != ROOT and weight.get(d, 0) <= total / 2:
                head = d
                d = chosen_dom(d)
            heads[n] = "main" if weight.get(head, 0) > total / 2 or weight.get(head, 0) < total / 50 else head
        chapters = heads
    chap_ids = list(dict.fromkeys(chapters.get(n, "main") for n in chosen))
    nodes = []
    for n in chosen:
        d = project.decls[n]
        nodes.append({"id": ids[n], "decl": n, "file": d.file, "line": d.line,
                      "chapter": chapters.get(n, "main"),
                      "kind": "definition" if d.is_definition else ("theorem" if n in roots else "lemma"),
                      "weight": weight.get(n, 0)})
    edges = [dict(e, **{"from": ids[e["from"]], "to": ids[e["to"]]}) for e in collapsed_edges(project, chosen)]
    fragments = []
    if doc_source:
        for n in chosen:
            if project.decls[n].doc:
                fragments.append({"source": doc_source, "nodes": [ids[n]], "text": project.decls[n].doc})
    return {"schema": "greenprint-skeleton/1", "title": title, "lean": lean or {},
            "sources": [], "chapters": [{"id": c, "title": c} for c in chap_ids],
            "nodes": nodes, "edges": edges, "fragments": fragments,
            "stats": {"closure": len(sel["closure"]), "cited": len(sel["cited"])}}
