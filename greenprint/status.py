"""Formalisation state of each result, in one place, so the map, the cards, the header,
`greenprint check` and the prompts all say the same thing.

States, from most to least done:

  mathlib      already in Mathlib
  formalised   statement and proof formalised in Lean (or a statement needing no proof)
  waiting      Verso only: the Lean proof passes its own checks, but some prerequisites are unfinished
  proof_open   statement formalised, proof still in progress (or its status not recorded)
  not_started  statement not formalised yet
  informal     a step the formalisation does not state on its own (greenprint's \\nolean)
  unknown      the source records no status for this result
"""
from __future__ import annotations

from .parse import Blueprint, Node

ORDER = ["mathlib", "formalised", "waiting", "proof_open", "not_started", "informal", "unknown"]
DONE = {"mathlib", "formalised"}
LABEL = {
    "mathlib": "Already in Mathlib",
    "formalised": "Formalised in Lean",
    "waiting": "Proof done in Lean, waiting on prerequisites",
    "proof_open": "Statement formalised, proof not finished",
    "not_started": "Not yet formalised",
    "informal": "No Lean statement of its own",
    "unknown": "Formalisation status not recorded",
}
SHORT = {  # for legends and the header bar
    "mathlib": "in Mathlib", "formalised": "formalised", "waiting": "proof done, prerequisites open",
    "proof_open": "proof not finished", "not_started": "not started",
    "informal": "no Lean statement of their own", "unknown": "status not recorded",
}
VERSO_OK = {"waiting", "linked", "complete"}
VERSO_WORDS = {
    "missing": "not formalised yet", "stub": "only a placeholder so far",
    "unfinished": "incomplete in Lean (it contains a sorry or unverified steps)",
    "unassessed": "not assessed yet", "review-out-of-date": "changed since it was last reviewed",
    "awaiting-review": "awaiting review", "waiting": "done in Lean, waiting on prerequisites",
    "linked": "linked to Lean", "complete": "complete in Lean",
}


def state(n: Node, source_kind: str = "latex") -> tuple[str, str]:
    """(state, one plain sentence of detail)."""
    if n.mathlib_ok:
        return "mathlib", "This result is already in Mathlib, Lean's main library."
    if getattr(n, "no_lean", False):
        return "informal", ("The blueprint gives this step no Lean declaration: the formalisation does not "
                            "state it on its own.")
    st = getattr(n, "standings", None) or {}
    if source_kind == "verso" and "graph_statement" in st:
        return _graph_state(n, st["graph_statement"], st.get("graph_proof"))
    if source_kind == "verso" and st:
        s = st.get("statement")
        p = st.get("proof") if st.get("proof") is not None else st.get("implementation")
        if s in (None, "unassessed", "awaiting-review", "review-out-of-date"):
            return "unknown", (f"The blueprint doesn't say how far its formalisation has gone: its statement is "
                               f"{VERSO_WORDS[s]}." if s else "The blueprint doesn't record whether this result is formalised.")
        if s not in VERSO_OK:
            return "not_started", f"Its statement is {VERSO_WORDS.get(s, 'not formalised yet')}."
        if p is None:
            return "formalised", "Its statement is formalised in Lean; it needs no separate proof."
        if p in ("complete", "linked"):
            if st.get("proof") is None:      # a definition: judged by its implementation
                return "formalised", "It is formalised in Lean, definition included."
            return "formalised", "Its statement and proof are formalised in Lean."
        if p == "waiting":
            return "waiting", ("Its Lean proof passes its own checks, but some results it depends on "
                               "are not finished yet.")
        return "proof_open", f"Its statement is formalised in Lean; its proof is {VERSO_WORDS.get(p, 'in progress')}."
    if n.stmt_ok is None:
        return "unknown", "The blueprint doesn't record whether this result is formalised."
    if not n.stmt_ok:
        extra = " The blueprint marks it as not ready to be formalised." if n.not_ready else ""
        return "not_started", "Its statement is not formalised in Lean yet." + extra
    no_proof_needed = n.kind == "definition" or (source_kind != "verso" and n.proof is None and not n.proof_ok)
    if n.proof_ok or no_proof_needed:
        return "formalised", ("Its statement is formalised in Lean." if no_proof_needed and not n.proof_ok
                              else "Its statement and proof are formalised in Lean.")
    if n.proof_ok is None:
        return "proof_open", "Its statement is formalised in Lean; the status of its proof is not recorded."
    return "proof_open", "Its statement is formalised in Lean; its proof is not finished yet."


def _graph_state(n: Node, s: str, p: str | None) -> tuple[str, str]:
    """Older Verso sites (schema 11): the statuses drawn on the dependency graph."""
    if s != "formalized":
        if s == "ready":
            return "not_started", ("Its statement is not formalised in Lean yet; everything it needs is, "
                                   "so it can be started.")
        return "not_started", ("Its statement is not formalised in Lean yet, and some results it needs "
                               "are not formalised either.")
    definition = n.kind not in ("theorem", "lemma", "proposition", "corollary")
    if p == "formalizedWithAncestors":
        return "formalised", ("It is formalised in Lean, and so is everything it relies on." if definition else
                              "Its statement and proof are formalised in Lean, and so is everything they rely on.")
    if p == "formalized":
        return "waiting", ("It is formalised in Lean, but some results it relies on are not finished yet." if definition
                           else "Its Lean proof passes its own checks, but some results it depends on are not finished yet.")
    if p == "incomplete":
        return "proof_open", ("Its statement is formalised in Lean; its Lean code is incomplete "
                              "(it contains a sorry).")
    if p == "ready":
        return "proof_open", ("Its statement is formalised in Lean; its proof is not started in Lean yet, "
                              "though everything it needs is ready.")
    return "proof_open", ("Its statement is formalised in Lean; its proof is not started in Lean yet, "
                          "and some results it needs are not formalised either.")


def summary(bp: Blueprint) -> dict:
    """States of all results, counts, unfinished prerequisites, per-chapter progress."""
    states = {k: state(n, bp.source_kind) for k, n in bp.nodes.items()}
    counts = {s: 0 for s in ORDER}
    for s, _ in states.values():
        counts[s] += 1
    unfinished = {k for k, (s, _) in states.items() if s not in DONE and s not in ("unknown", "informal")}
    per_node = {}
    for k, n in bp.nodes.items():
        direct = [d for d in n.deps if d in unfinished]
        below = [d for d in bp.closure(k, "deps") if d in unfinished]
        per_node[k] = dict(state=states[k][0], label=LABEL[states[k][0]], detail=states[k][1],
                           open_deps=direct, open_below=len(below))
    known = sum(v for s, v in counts.items() if s not in ("unknown", "informal"))
    return dict(nodes=per_node, counts=counts, known=known > 0, done=counts["mathlib"] + counts["formalised"],
                total=len(bp.nodes))


def is_done(n: Node, source_kind: str = "latex") -> bool:
    return state(n, source_kind)[0] in DONE
