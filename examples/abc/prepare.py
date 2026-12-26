#!/usr/bin/env python3
"""Write skeleton.json for OpenAI's abc formalisation, from the Lean code itself.

The repository has no blueprint, so the milestones are chosen from the dependency graph. Unlike
the companion example `bsd-rank`, that works here: the closure under the eleven challenge
theorems is 4,823 declarations in named mathematical modules (`Rational`, `Polar`, `Decoder`,
`Cost`, `LinearForms`, `Four`), nearly a third of them with docstrings, and the proofs in
`Main.lean` are written out in readable tactic steps. So this blueprint follows the proof down
into the machinery rather than stopping at the statements.

The roots are the eleven theorems of the four abc challenge sets, which are also exactly the
eleven Andrew Sutherland replayed through four kernels at <https://math.mit.edu/~drew/abc/>.
Three of them live outside the `ABC/` folder the repository groups them under: the higher-
dimensional results are in `Vojta/Unbounded`, because in this development abc is a corollary of
the Vojta machinery rather than a free-standing argument.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from greenprint.leanscan import Project          # noqa: E402
from greenprint.skeleton import build            # noqa: E402

COMMIT = "82134501e62799757b9ca899d24403885c3dd1bf"
REPO = "https://github.com/openai/math"

# Scanning all of `lean/` is 19 million lines; these three trees plus the four challenge files
# carry every declaration the eleven theorems reach.
FOLDERS = ["OAI/NumberTheory/ABC", "OAI/NumberTheory/Vojta", "OAI/NumberTheory/Transcendence",
           "ComparatorChallenges/ClassicalABC.lean", "ComparatorChallenges/EffectiveABC.lean",
           "ComparatorChallenges/SharpHigherABC.lean",
           "ComparatorChallenges/MinimalFourTermException.lean"]

A = "OAI.NumberTheory.ABC."
E = "OAI.NumberTheory.ABC.Effective."
V = "OAI.NumberTheory.Vojta.Unbounded."
F = "OAI.NumberTheory.Vojta.Unbounded.Four."

ROOTS = [A + "abc", A + "abc.variants.lt_constant_mul", A + "abc.variants.quality",
         E + "log_radical_bound", E + "explicit_abc_bound", E + "strict_cutoff",
         E + "optimal_multiplier", E + "primrec_maximizers", E + "primrec_optimum",
         V + "sharp_higher_abc", V + "minimal_four_term_exception"]

# Definitions the statements are phrased with, and the steps a reader needs to follow the
# argument. Dominator weight alone would drop most of them: a definition used once anywhere
# dominates nothing, and the constants are the whole point of the effective statement.
PINS = [A + "radical", A + "quality", A + "finite_obstruction",
        E + "eta", E + "wittLength", E + "digitCount", E + "heightThreshold", E + "cutoff",
        E + "RawTriple", E + "Admissible", E + "cut", E + "ratio", E + "optimum",
        E + "multipliers", E + "effective_abc",
        A + "Rational.reduction", A + "Rational.splitLemma", A + "Rational.residual_of_stability",
        A + "Rational.factors", A + "Polar.polar", A + "Polar.lineRetraction",
        A + "Decoder.decoder", A + "Count.recipe", A + "Cost.activation", A + "Cost.price_jump",
        "OAI.NumberTheory.Vojta.normalizedLogDiscriminant",
        V + "cost", V + "charge", V + "tupleHeight", V + "radical", V + "ratioField",
        V + "HigherAbc.of_relativeJacobian", V + "rationalJacobianBound_of_jointRadical",
        V + "LinearForms.uniformFormsBound", V + "Switch.separatedJacobianBound",
        F + "Curve", F + "genus", F + "Box", F + "bad", F + "exceptional", F + "equation",
        F + "Estimate", F + "Forced", F + "Smallest", F + "CanCompute", F + "Necessity.elliptic"]

# Short, readable ids. Without these the page is full of `OAI.NumberTheory.Vojta.Unbounded.Four.*`.
IDS = {A + "abc": "abc", A + "abc.variants.lt_constant_mul": "uniform",
       A + "abc.variants.quality": "qualityThm", A + "radical": "radical", A + "quality": "quality",
       A + "finite_obstruction": "obstruction",
       E + "log_radical_bound": "logRadical", E + "explicit_abc_bound": "explicitBound",
       E + "strict_cutoff": "strictCutoff", E + "optimal_multiplier": "leastMultiplier",
       E + "primrec_maximizers": "primrecMaximizers", E + "primrec_optimum": "primrecOptimum",
       E + "effective_abc": "effectiveAbc",
       V + "sharp_higher_abc": "sharpHigher", V + "radical": "radicalK", V + "cost": "cost",
       V + "charge": "charge", V + "tupleHeight": "tupleHeight", V + "ratioField": "ratioField",
       "OAI.NumberTheory.Vojta.normalizedLogDiscriminant": "normDisc",
       V + "minimal_four_term_exception": "fourTerm",
       V + "HigherAbc.of_relativeJacobian": "relJacobian",
       V + "rationalJacobianBound_of_jointRadical": "jacobianBound",
       V + "LinearForms.uniformFormsBound": "formsBound",
       V + "Switch.separatedJacobianBound": "sepJacobian",
       A + "Rational.reduction": "reduction", A + "Rational.splitLemma": "splitLemma",
       A + "Rational.residual_of_stability": "residual", A + "Rational.factors": "factors",
       A + "Polar.polar": "polar", A + "Polar.lineRetraction": "lineRetraction",
       A + "Decoder.decoder": "decoder", A + "Count.recipe": "recipe",
       A + "Cost.activation": "activation", A + "Cost.price_jump": "priceJump",
       F + "Curve": "Curve", F + "genus": "genus", F + "Box": "Box", F + "bad": "bad",
       F + "exceptional": "exceptional", F + "equation": "equation", F + "Estimate": "Estimate",
       F + "Forced": "Forced", F + "Smallest": "Smallest", F + "CanCompute": "CanCompute",
       F + "Necessity.elliptic": "elliptic"}

# (id, title, which declarations). Order is the order of the chapters on the page.
CHAPTERS = [
    ("claim", "What abc says", lambda n: n in {A + "abc", A + "abc.variants.lt_constant_mul",
                                               A + "abc.variants.quality", A + "radical",
                                               A + "quality"}),
    ("effective", "An explicit constant",
     lambda n: n.startswith(E) and n.rsplit(".", 1)[1] in {
         "eta", "wittLength", "digitCount", "heightThreshold", "cutoff", "log_radical_bound",
         "explicit_abc_bound", "effective_abc"}),
    ("optimum", "The least multiplier, and computing it", lambda n: n.startswith(E)),
    ("machine", "How the integer proof runs", lambda n: n.startswith(A)),
    ("four", "The smallest exceptional locus", lambda n: n.startswith(F) or n == V + "minimal_four_term_exception"),
    ("higher", "abc over number fields, and in higher dimension", lambda n: True),
]

NOTICE = r"""
This page explains eleven Lean theorems from OpenAI's December 2026 release, the four challenge
sets about the abc conjecture. It was written from the Lean code and its docstrings; the
repository has no blueprint of its own. Three things are worth knowing before reading it.

\medskip
\noindent\textbf{abc here is a corollary, not a separate argument.}
The proof of the classical statement over the integers does not stand alone. It is a special case
of a general height inequality in the style of Vojta's conjecture, and the higher-dimensional
theorems below are the version that argument really proves. The release's own scope note says
Lean proves abc over every number field, not only over the rational numbers. A reader who wants
the shape of the proof should read the last two chapters, not only the first.

\medskip
\noindent\textbf{The constant is explicit, and it is enormous.}
The effective chapter gives a multiplier $K_\varepsilon$ in closed form: a tower of exponentials,
$3$ raised to $2$ raised to a power of a power of $2^{\lceil 64000/\eta\rceil}$. Nothing is
hidden in it and nothing is approximated, but it is not a number anyone will compute with. What
is proved is that the least valid multiplier exists, is attained by a triple below that cutoff,
and for rational $\varepsilon = p/q$ is computed exactly as a $q$-th root of a rational, with
every binary digit obtained by a primitive recursive function.

\medskip
\noindent\textbf{What an independent check does and does not settle.}
Andrew Sutherland (MIT) replayed exactly these eleven theorems through four independent kernels
on a sandboxed machine with Mathlib built from source, and all of them passed; they depend on
Lean's three standard axioms and nothing else. He is explicit that this does not settle whether
the Lean statements say what the papers claim, which is a separate question --- and the one this
page exists to help with. He also records that the challenge files themselves contain
\texttt{sorry}: the statements live there and the proofs live in separate solution modules, which
is the arrangement this blueprint reads. The match against the Formal Conjectures source text was
checked by comparing text, not by compiling the two against each other.
"""

SOURCES = [
    {"id": "docstrings", "title": "docstrings of the Lean code", "authority": "author",
     "licence": "Apache-2.0", "reuse": "quote"},
    {"id": "scope", "title": "the release's own scope note, lean/docs/383.md", "authority": "author",
     "licence": "Apache-2.0", "reuse": "quote"},
    {"id": "sutherland", "title": "Andrew Sutherland, independent verification, math.mit.edu/~drew/abc/ "
                                  "(retrieved 2026-12-26)", "authority": "third-party", "reuse": "paraphrase"},
]


class _Chapters:
    """`build` asks this for the chapter of each declaration it chose."""

    def get(self, name: str, default: str = "main") -> str:
        return chapter_of(name)


def chapter_of(name: str) -> str:
    for cid, _t, pred in CHAPTERS:
        if pred(name):
            return cid
    return CHAPTERS[-1][0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    default = HERE.parents[3] / "math" if len(HERE.parents) > 3 else Path("math")
    ap.add_argument("--repo", default=str(default),
                    help="a checkout of github.com/openai/math")
    ap.add_argument("--size", type=int, default=56)
    ap.add_argument("-o", "--output", default=str(HERE / "skeleton.json"))
    a = ap.parse_args()
    lean = Path(a.repo) / "lean"
    if not lean.is_dir():
        raise SystemExit(f"No lean/ folder under {a.repo}. Clone {REPO} and check out {COMMIT[:9]}.")

    print(f"Scanning {lean} ...")
    project = Project(lean, FOLDERS)
    print(f"  {len(project.decls)} declarations")
    sk = build(project, ROOTS, size=a.size, pins=[p for p in PINS if p in project.decls],
               title="The abc conjecture, formalised", doc_source="docstrings",
               chapters=_Chapters(),
               lean={"root": os.path.relpath(lean.resolve(), Path(a.output).resolve().parent),
                     "repo_url": REPO, "commit": COMMIT})

    # Readable ids. The generated ones are the declaration's last segment, which collides often
    # here (`radical` and `cost` exist in two namespaces), so the chosen names win.
    taken = {n["id"] for n in sk["nodes"] if n["decl"] not in IDS}
    old2new = {}
    for n in sk["nodes"]:
        want = IDS.get(n["decl"])
        if want and want != n["id"] and want not in taken:
            old2new[n["id"]], n["id"] = want, want
            taken.add(want)
    for e in sk["edges"]:
        for k in ("from", "to"):
            e[k] = old2new.get(e[k], e[k])
    for f in sk.get("fragments", []):
        f["nodes"] = [old2new.get(x, x) for x in f["nodes"]]

    titles = dict((c, t) for c, t, _ in CHAPTERS)
    seen = [c for c, _t, _p in CHAPTERS if any(n["chapter"] == c for n in sk["nodes"])]
    sk["chapters"] = [{"id": c, "title": titles[c]} for c in seen]
    sk["notice"] = NOTICE.strip()
    sk["sources"] = SOURCES
    Path(a.output).write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = {c: sum(1 for n in sk["nodes"] if n["chapter"] == c) for c in seen}
    print(f"Wrote {a.output}: {len(sk['nodes'])} nodes, {len(sk['edges'])} edges")
    for c in seen:
        print(f"  {counts[c]:3d}  {titles[c]}")


if __name__ == "__main__":
    main()
