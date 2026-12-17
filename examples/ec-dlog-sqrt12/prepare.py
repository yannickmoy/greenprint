#!/usr/bin/env python3
"""Build skeleton.json for kzoacn/math's two elliptic-curve discrete logarithm developments.

    python prepare.py --repo MATH_CHECKOUT [-o skeleton.json] [--size 52]

MATH_CHECKOUT  a clone of https://github.com/kzoacn/math at tag ec-dlog-sqrt12-v1
               (preprint and notes CC BY 4.0, code MIT)

The repository's table lists the two as separate results, and this blueprint covers both, because
neither on its own supports the headline. That tag contains both trees, so one checkout suffices.

  lean/ec-dlog-lean   "Elliptic curves - machine-checked search". The algorithm itself: one
                      deterministic single-tape machine that returns the least logarithm or
                      failure for every explicitly presented finite field, within L_q[1/2,c] bit
                      transitions for SOME c > 0 that the compiler leaves existential.

  lean/ec-dlog-sqrt12 "Elliptic curves - single-tape algorithm". Where the constant sqrt(12)
                      comes from. It derives the exponent, but every statement carries
                      hypotheses -- the address bound of a run, and the stage costs -- that the
                      Lean does not discharge; the paper's prose supplies them.

So the correctness of the algorithm is proved with an unspecified constant, and the constant is
derived from assumptions that are not proved. The repository says as much itself: "The Lean
theorem for elliptic curves leaves c>0 unspecified. The sqrt(12) bound awaits full formal
verification."

Neither release has a blueprint, so the skeleton comes from the code: greenprint reads the Lean
sources, follows the uses from the top-level results of both trees, and keeps the milestones of
the dominator tree (see greenprint/skeleton.py).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.leanscan import Project           # noqa: E402
from greenprint.skeleton import build             # noqa: E402

REPO = "https://github.com/kzoacn/math"
RELEASE = REPO + "/releases/tag/ec-dlog-sqrt12-v1"
FOLDERS = ["lean/ec-dlog-sqrt12", "lean/ec-dlog-lean/certified", "lean/ec-dlog-lean/formal"]

# The sqrt(12) side: the two implications of Section 10 and the two tape lemmas under them.
ROOTS_SQRT12 = ["SqrtTwelveInterface.rate_at_v1", "SqrtTwelveInterface.halts_at_v1",
                "LocalTape.buffer_return", "LocalTape.left_return"]
# The machine-checked search: the expanded statement, the packaged ones, and field transport.
ROOTS_SEARCH = ["ECSolve.single_tape", "ECSolve.order_and_logarithm", "ECSolve.all_finite_fields",
                "ECSolve.shortcut_steps"]
# The elliptic net of Section 3 of the paper, after Stange (2011). These need roots of their own:
# `ECSolve/Verification.lean` and `Algorithm.lean` never mention `Frame`, so nothing above reaches
# the net identities, and a dominator tree over the uses graph shows only what its roots reach.
ROOTS_NETS = ["ECSolve.Frame.support", "ECSolve.Frame.search", "ECIdentity.Telescope.support_iff"]

ROOTS = ROOTS_SEARCH + ROOTS_SQRT12 + ROOTS_NETS

# Every node this example had when it covered the sqrt(12) tree alone. They are pinned so that
# widening the roots cannot drop one and silently discard the explanation written for it.
KEPT = [
    "SqrtTwelveInterface.rate_at_v1", "SqrtTwelveInterface.halts_at_v1",
    "LocalTape.buffer_return", "LocalTape.left_return", "ECIdentity.Rate.bits",
    "ECSolve.Specification.rate", "SqrtTwelveRate.A", "SqrtTwelveRate.Schedule",
    "SqrtTwelveRate.clock", "ECSolve.Specification.Bits", "ECSolve.Specification.halts",
    "ECSolve.Specification.tape", "LocalTape.run", "SqrtTwelveRate.a", "LocalTape.buffer",
    "LocalTape.position", "LocalTape.withRight", "SqrtTwelveRate.exact_clock",
    "LocalTape.Reads", "LocalTape.Frame", "SqrtTwelveRate.optimum", "LocalTape.local_run",
    "SqrtTwelveRate.total_limit", "ECIdentity.Rate.transfer", "ECIdentity.Rate.log_field_ratio",
    "ECIdentity.Rate.scale_ratio", "LocalTape.return_home", "ECIdentity.Rate.log_bits_ratio",
    "ECIdentity.Rate.twoCosts_ratio", "SqrtTwelveRate.grouped_limit"
]

PINS = KEPT + [
    # What the problem is, before any algorithm: the input and output words, what a correct
    # answer is, what halting within a budget means, and what the clock's rate means.
    "ECSolve.Primary.CurveInput", "ECSolve.Specification.input", "ECSolve.Specification.output",
    "ECSolve.Specification.correct", "ECSolve.Specification.correctPair",
    "ECSolve.Specification.halts", "ECSolve.Specification.rate",
    # The claims assembled from it.
    "ECSolve.Specification.SearchAt", "ECSolve.Specification.OrderAndSearchAt",
    "ECSolve.Specification.AllFieldsAt", "ECSolve.Specification.every_field",
    "ECSolve.elliptic_discrete_logarithm",
    # The solver and the obligation that prices it.
    "ECSolve.Algorithm.run", "ECSolve.algorithm_program",
    # Section 3.1-3.2: the net, the Ward relation it obeys, and the regular odd quotient that
    # replaces division by a value that may vanish.
    "ECIdentity.Telescope.NetLaw", "ECIdentity.Uniqueness.FullIdentity",
    "ECIdentity.Telescope.polarized", "ECIdentity.Division.formalDegree",
    "ECIdentity.Division.form", "ECIdentity.Division.numerator", "ECIdentity.Division.regular",
    "ECIdentity.Division.regular_at_zero", "ECIdentity.Telescope.homogeneous",
    # Section 3.3: division-free telescoping, and the test it yields.
    "ECIdentity.Telescope.determinant_sum", "ECIdentity.Telescope.weighted",
    "ECIdentity.Telescope.regular_identity", "ECIdentity.Telescope.specialized_identity",
    "ECIdentity.Telescope.support_iff", "ECSolve.Frame.mass", "ECSolve.Frame.support",
]

CHAPTERS = [
    ("claim", "What is claimed, and what the two developments check", ""),
    ("problem", "The problem, written on a tape", "ECSolve/Specification.lean"),
    ("nets", "An elliptic net supported on the solutions", "ECIdentity/Telescope.lean"),
    ("solver", "The solver and its correctness", "ECSolve/Algorithm.lean"),
    ("machine", "One machine for every curve, in $L_q[1/2,c]$ for some $c$",
     "ECSolve/Verification.lean"),
    ("tape", "A run only depends on the tape it visits", "LocalTape.lean"),
    ("rate", "From stage costs to the exponent $\\sqrt{12}$", "RateSqrtTwelve.lean"),
    ("scale", "The normalisation $L_q[1/2,\\cdot]$", "ECIdentity/Rate.lean"),
    ("interface", "Agreement with the machine theorem", "AgainstV1.lean"),
]

# Chapter of each node, by its declaration's name (first match wins); the rest is "rate".
# `ECSolve.Specification.*` moved out of "claim": those definitions are now a chapter of their
# own, read before either development's theorems.
BY_NAME = [
    ("SqrtTwelveInterface.", "interface"),
    ("LocalTape.", "tape"),
    ("ECIdentity.Rate.", "scale"),
    ("ECSolve.Specification.every_field", "machine"),
    ("ECSolve.Specification.AllFieldsAt", "machine"),
    ("ECSolve.Specification.SearchAt", "machine"),
    ("ECSolve.Specification.OrderAndSearchAt", "machine"),
    ("ECSolve.Specification.", "problem"),
    ("ECSolve.Primary.CurveInput", "problem"),
    ("ECSolve.single_tape", "claim"),
    ("ECSolve.elliptic_discrete_logarithm", "claim"),
    ("ECSolve.order_and_logarithm", "machine"),
    ("ECSolve.all_finite_fields", "machine"),
    ("ECSolve.multi_tape", "machine"),
    ("ECIdentity.Telescope.", "nets"),
    ("ECIdentity.Search.", "nets"),
    ("ECIdentity.Division.", "nets"),
    ("ECIdentity.Uniqueness.", "nets"),
    ("ECSolve.Frame.mass", "nets"),
    ("ECSolve.Frame.support", "nets"),
    ("ECSolve.Frame.search", "nets"),
    ("ECSolve.Degree.", "solver"),
    ("ECSolve.shortcut_steps", "solver"),
    ("ECSolve.Algorithm.", "solver"),
    ("ECSolve.algorithm_program", "solver"),
    ("ECSolve.logarithm_program", "solver"),
    ("ECSolve.Gauss.", "solver"),
    ("ECSolve.Normalize", "solver"),
]


# Two names from the search tree collide with names this example already used. `node_id` would
# resolve the clash by numbering, which would move `LocalTape.run` to `run-2` and hand its
# explanation to the solver's `run`. Spell the ids out instead so the existing keys never move.
IDS = {
    "LocalTape.run": "run",
    "ECSolve.Algorithm.run": "solve",
    "ECSolve.Gauss.polynomial": "polynomial",
    "ECSolve.Gauss.Program.polynomial": "polynomialProgram",
}


def chapter_of(decl: str) -> str:
    for prefix, ch in BY_NAME:
        if decl.startswith(prefix):
            return ch
    return "rate"


NOTICE = (
    "These pages cover the two elliptic-curve discrete logarithm developments of kzoacn/math, which "
    "its own table lists side by side, because neither of them on its own supports the headline. The "
    "first, \\emph{machine-checked search} (ec-dlog-lean-v1), is the algorithm: one fixed deterministic "
    "single-tape machine that, for every explicitly presented finite field and every nonsingular curve "
    "on it, returns the least nonnegative discrete logarithm or reports that none exists, and halts "
    "within a clock whose rate is $L_q[1/2,c]$. That part is proved, with no hypotheses left over. What "
    "it does not fix is $c$: the constant is produced by the complexity compiler and appears only "
    "existentially, so the theorem says that \\emph{some} positive constant works, not which. The second, "
    "\\emph{single-tape algorithm} (ec-dlog-sqrt12-v1), is where the value $\\sqrt{12}$ comes from. It "
    "derives that exponent and compares its definitions with the machine theorem, but every statement in "
    "it carries hypotheses the Lean does not discharge \u2014 the address bound of a run, and the stage "
    "costs of the algorithm \u2014 which the paper\'s prose supplies. So the correctness of the algorithm is "
    "established with an unspecified constant, and the constant is derived from assumptions that are not "
    "established; no result here proves an $L_q[1/2,\\sqrt{12}]$ bound. The repository says this itself: "
    "its table notes that the Lean theorem leaves $c>0$ unspecified and that the $\\sqrt{12}$ bound awaits "
    "full formal verification. Both releases state that the work is primarily AI-generated and awaits "
    "human review, and ec-dlog-lean-v1 adds that no part of it has been both checked and understood by a "
    "human as of that version. The statements below were written by a language model from the Lean source "
    "and checked against it by separate model calls; nobody has reviewed either the mathematics or this "
    "blueprint."
)

GUIDE = (
    "the project's proof guide (proof-guide.md) and README files, CC BY 4.0, "
    "\u00a9 Kaiyi Zhang; see " + RELEASE
)
PAPER = (
    "the preprint \"Elliptic Curve Discrete Logarithms in L[1/2] Time\" (16 December 2026), "
    "CC BY 4.0, \u00a9 Kaiyi Zhang; Section 3 and its reference [22] to K. E. Stange, "
    "\"Elliptic nets and elliptic curves\", Algebra & Number Theory 5 (2011), 197-229"
)
PAPER_URL = (REPO + "/blob/main/preprints/"
             "Elliptic-Curve-Discrete-Logarithms-in-L-half-Time-December-16-2026/paper.pdf")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="a clone of kzoacn/math at tag ec-dlog-sqrt12-v1")
    ap.add_argument("--size", type=int, default=74)
    ap.add_argument("-o", "--output", default="skeleton.json")
    a = ap.parse_args()
    root = Path(a.repo)
    out = Path(a.output)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    project = Project(root, FOLDERS)
    sk = build(project, ROOTS, size=a.size, pins=PINS,
               title="Elliptic curve discrete logarithms: the algorithm, and where √12 comes from",
               doc_source="docstrings", undocumented=0,
               lean={"root": os.path.relpath(root.absolute(), out.absolute().parent),
                     "repo_url": REPO, "commit": commit})
    sk["home"] = RELEASE
    sk["notice"] = NOTICE
    sk["chapters"] = [{"id": i, "title": t, "part": p} for i, t, p in CHAPTERS]
    for n in sk["nodes"]:
        n["chapter"] = chapter_of(n["decl"])

    rename = {n["id"]: IDS[n["decl"]] for n in sk["nodes"] if n["decl"] in IDS}
    if rename:
        for n in sk["nodes"]:
            n["id"] = rename.get(n["id"], n["id"])
        for e in sk["edges"]:
            e["from"] = rename.get(e["from"], e["from"])
            e["to"] = rename.get(e["to"], e["to"])
        for f in sk["fragments"]:
            f["nodes"] = [rename.get(i, i) for i in f["nodes"]]
        assert len({n["id"] for n in sk["nodes"]}) == len(sk["nodes"]), "duplicate node id"
    sk["sources"] = [
        {"id": "docstrings", "title": "the module docstrings of the Lean code", "author": "Kaiyi Zhang",
         "url": REPO + "/tree/ec-dlog-sqrt12-v1/lean/ec-dlog-sqrt12", "licence": "MIT",
         "authority": "author", "reuse": "quote"},
        {"id": "guide", "title": GUIDE, "author": "Kaiyi Zhang", "url": RELEASE,
         "licence": "CC BY 4.0", "authority": "author", "reuse": "quote"},
        {"id": "paper", "title": PAPER, "author": "Kaiyi Zhang", "url": PAPER_URL,
         "licence": "CC BY 4.0", "authority": "author", "reuse": "quote"},
    ]
    out.write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    from collections import Counter
    print(f"{len(sk['nodes'])} nodes in {len(sk['chapters'])} chapters, {len(sk['edges'])} edges; "
          f"{dict(Counter(n['chapter'] for n in sk['nodes']))}")
    print(f"Wrote {out}. Next: greenprint blueprint {out} --analyse-only")


if __name__ == "__main__":
    main()
