#!/usr/bin/env python3
"""Build skeleton.json for OpenAI's December 2026 Birch and Swinnerton-Dyer formalisation.

    python prepare.py --repo OPENAI_MATH_CHECKOUT [-o skeleton.json] [--size 46]

OPENAI_MATH_CHECKOUT  a clone of https://github.com/openai/math at commit 8213450 (Apache-2.0)

This blueprint covers the STATEMENT SURFACE: the six theorems the release puts forward as its
comparator challenges, together with the definitions they are built from. It deliberately stops
there, and the reason is worth stating, because it is a limit of what greenprint can honestly do.

Following the uses from `weakBSD` reaches 28,739 declarations, 27,325 of them under
`OAI/NumberTheory/BSD/RADCOM/`. That layer is machine-generated: 17% of the closure carries a
docstring and `RADCOM/Join/` has 16 in 7,000-odd declarations; its identifiers are code names
(`Join.C04.Company`, `Rostrum.Winery.provide`, `Join.Mix.ReturnsThm`) and a typical statement is
one generated constant applied to a list of others. A dominator tree over that graph picks the
bottlenecks of the plumbing, and no honest layman explanation can be written from it. Even the
documented layer below `RADCOM/C02`-`C16` speaks a private vocabulary -- "convert money to
extended nonnegative quantities at a fixed temperature" -- for which the paper is the only key.

What can be explained well, and is what a reader most needs, is the other end: what exactly has
been proved, what the words in those statements mean, and what is not covered. Hence the files
below rather than the whole tree. The solution-side files come first, so that the proved copy of
a name wins over the `sorry`-bearing one in the challenge file.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.leanscan import Project           # noqa: E402
from greenprint.skeleton import build             # noqa: E402

REPO = "https://github.com/openai/math"
PAPER = (REPO + "/blob/82134501e62799757b9ca899d24403885c3dd1bf/preprints/"
         "The-rank-conjecture-of-Birch-and-Swinnerton-Dyer-for-elliptic-curves-over-Q-"
         "December-19-2026/paper.pdf")
GUIDE = REPO + "/blob/82134501e62799757b9ca899d24403885c3dd1bf/lean/docs/386.md"
SUTHERLAND = "https://math.mit.edu/~drew/openai-bsd/"

# Proved copies first: `Project` keeps the first declaration it sees under a given name, and the
# challenge files state the same theorems with `sorry` by design.
FOLDERS = [
    "OAI/NumberTheory/BSD/WeakBSD.lean",
    "OAI/NumberTheory/ShaFiniteness/Comparator.lean",
    "OAI/NumberTheory/ShaFiniteness/Statement.lean",
    "OAI/NumberTheory/ShaAV/Comparator.lean",
    "OAI/AlgebraicGeometry/FunctionFieldBSD/Comparator.lean",
    "OAI/ArithmeticGeometry/FunctionField/TateSurface.lean",
    "ComparatorChallenges/BSD.lean",
    "ComparatorChallenges/ShaFiniteness.lean",
    "ComparatorChallenges/ShaAV.lean",
    "ComparatorChallenges/FunctionFieldBSD.lean",
    "ComparatorChallenges/TateDivisorsSurface.lean",
]

ROOTS = [
    "WeierstrassCurve.Affine.Rat.weakBSD",
    "WeierstrassCurve.Affine.Rat.finite_tateShafarevich",
    "SAV.AbVar.finite_tateShafarevich",
    "OAI.ArithmeticGeometry.FunctionField.Comparator.birch_swinnerton_dyer",
    "OAI.ArithmeticGeometry.FunctionField.Comparator.tate_divisors_surface",
    "OAI.ArithmeticGeometry.FunctionField.Comparator.tate_divisors_surface_integral",
]

PINS = [
    # Over Q: what "weak BSD" says, and the continuation it asserts.
    "HasseWeil.HasMeromorphicContinuation", "WeierstrassCurve.Affine.NumberField.WeakBSD",
    "OAI.NumberTheory.BSD.lSeries_eq", "OAI.NumberTheory.BSD.atlas_coeff",
    # The Tate-Shafarevich group of a rational elliptic curve, built by hand from cohomology.
    "OAI.NumberTheory.ShaFiniteness.Qbar", "OAI.NumberTheory.ShaFiniteness.Points",
    "OAI.NumberTheory.ShaFiniteness.Galois.cocycles", "OAI.NumberTheory.ShaFiniteness.Galois.coboundary",
    "OAI.NumberTheory.ShaFiniteness.Galois.H1", "OAI.NumberTheory.ShaFiniteness.Galois.res",
    "OAI.NumberTheory.ShaFiniteness.Galois.localization", "OAI.NumberTheory.ShaFiniteness.Sha",
    "WeierstrassCurve.Affine.Rat.toSha",
    # The same for an abelian variety over a number field.
    "SAV.AbVar",
    # Over a global function field, where the leading coefficient is proved too.
    "OAI.ArithmeticGeometry.FunctionField.Curve", "OAI.ArithmeticGeometry.FunctionField.AV",
    "OAI.ArithmeticGeometry.FunctionField.Picard", "OAI.ArithmeticGeometry.FunctionField.Dual",
    "OAI.ArithmeticGeometry.FunctionField.NT", "OAI.ArithmeticGeometry.FunctionField.Regulator",
    "OAI.ArithmeticGeometry.FunctionField.Model", "OAI.ArithmeticGeometry.FunctionField.VolumeData",
    "OAI.ArithmeticGeometry.FunctionField.LocalPolynomials", "OAI.ArithmeticGeometry.FunctionField.atShift",
    "OAI.ArithmeticGeometry.FunctionField.L", "OAI.ArithmeticGeometry.FunctionField.Continuation",
    "OAI.ArithmeticGeometry.FunctionField.Sha", "OAI.ArithmeticGeometry.FunctionField.formula",
    # The Tate conjecture for divisors on a surface.
    "OAI.ArithmeticGeometry.FunctionField.Gm", "OAI.ArithmeticGeometry.FunctionField.Extension",
    "OAI.ArithmeticGeometry.FunctionField.Kummer", "OAI.ArithmeticGeometry.FunctionField.galMap",
    "OAI.ArithmeticGeometry.FunctionField.geometric", "OAI.ArithmeticGeometry.FunctionField.cycleZ",
    "OAI.ArithmeticGeometry.FunctionField.cycleQ",
    "OAI.ArithmeticGeometry.FunctionField.tate_divisors_surface",
]

# Several short names occur in two developments at once; spell the ids out rather than let them
# be numbered, so that a reader is never shown `Sha` and `Sha-2`.
IDS = {
    "OAI.NumberTheory.ShaFiniteness.Sha": "Sha",
    "OAI.ArithmeticGeometry.FunctionField.Sha": "ShaFF",
    "WeierstrassCurve.Affine.Rat.finite_tateShafarevich": "finiteShaQ",
    "SAV.AbVar.finite_tateShafarevich": "finiteShaAV",
    "OAI.ArithmeticGeometry.FunctionField.Comparator.tate_divisors_surface": "tateQl",
    "OAI.ArithmeticGeometry.FunctionField.Comparator.tate_divisors_surface_integral": "tateZl",
    "OAI.ArithmeticGeometry.FunctionField.tate_divisors_surface": "tateCore",
}

CHAPTERS = [
    ("claim", "What is proved for an elliptic curve over $\\mathbb{Q}$",
     "OAI/NumberTheory/BSD/WeakBSD.lean"),
    ("sha", "The Tate--Shafarevich group of a rational elliptic curve",
     "OAI/NumberTheory/ShaFiniteness/Statement.lean"),
    ("shaav", "The same for abelian varieties over number fields",
     "ComparatorChallenges/ShaAV.lean"),
    ("funcfield", "Over a function field, the whole formula",
     "ComparatorChallenges/FunctionFieldBSD.lean"),
    ("tate", "Divisors and the Tate conjecture on a surface",
     "ComparatorChallenges/TateDivisorsSurface.lean"),
]

BY_NAME = [
    ("HasseWeil.", "claim"), ("WeierstrassCurve.Affine.NumberField.", "claim"),
    ("WeierstrassCurve.Affine.Rat.weakBSD", "claim"),
    ("OAI.NumberTheory.BSD.lSeries_eq", "claim"), ("OAI.NumberTheory.BSD.atlas_coeff", "claim"),
    ("SAV.", "shaav"),
    ("OAI.ArithmeticGeometry.FunctionField.Comparator.tate_divisors_surface", "tate"),
    ("OAI.ArithmeticGeometry.FunctionField.tate_divisors_surface", "tate"),
    ("OAI.NumberTheory.ShaFiniteness.", "sha"), ("WeierstrassCurve.Affine.", "sha"),
]
TATE_FILE = "TateDivisorsSurface.lean"


def chapter_of(decl: str, file: str) -> str:
    for prefix, ch in BY_NAME:
        if decl == prefix or decl.startswith(prefix):
            return ch
    if file.endswith(TATE_FILE):
        return "tate"
    return "funcfield"


NOTICE = (
    "These pages explain what OpenAI's December 2026 release actually proves about the Birch and "
    "Swinnerton-Dyer conjecture, and the gap between that and the headline is the first thing to "
    "take in. Over $\\mathbb{Q}$, what is formalised is the \\emph{rank} statement, called weak BSD "
    "here: the $L$-series of an elliptic curve has a meromorphic continuation whose order of "
    "vanishing at $s=1$ equals the rank of the group of rational points. The full conjecture also "
    "predicts the \\emph{leading coefficient} of that $L$-series, in terms of the regulator, the "
    "Tate--Shafarevich group and local data, and over $\\mathbb{Q}$ that part is not proved here; the "
    "release's own guide says the rank equality leaves the leading coefficient undetermined in "
    "general. The full formula is proved only in the fifth chapter, over global function fields, "
    "where the setting is geometric and quite different. Alongside these, the release proves that "
    "the Tate--Shafarevich group is finite for elliptic curves over $\\mathbb{Q}$ and for abelian "
    "varieties over number fields, and the Tate conjecture for divisors on surfaces over finite "
    "fields. Two further points of scope come from Andrew Sutherland's independent examination: the "
    "Riemann hypothesis for elliptic curves is used inside the BSD argument but is not among the "
    "stated challenges, and rests on modularity, which is cited rather than formalised; and the "
    "paper's extension to symmetric powers is not formalised at all. The classical Riemann "
    "hypothesis is not at stake anywhere in this release. "
    "On what the formalisation rests: the solutions use only Lean's three standard axioms "
    "($\\mathtt{propext}$, $\\mathtt{Classical.choice}$, $\\mathtt{Quot.sound}$), and contain no "
    "$\\mathtt{sorry}$. Sutherland rechecked every challenge on separate machines with their "
    "networks cut, building Mathlib from source without a cache, through four independent kernels; "
    "all his checks passed. He is careful that a kernel does not say what a theorem \\emph{states}, "
    "so the value of that check still rests on reading the statement, which is what these pages are "
    "for. "
    "Finally, the reach of this blueprint. It covers the six statements and the definitions they "
    "are built from, not the proofs underneath them: those run to some 28{,}700 declarations of "
    "machine-generated code whose names are arbitrary labels and which carries almost no "
    "documentation, so no faithful plain-language account of it can be given from the sources. The "
    "statements below were written by a language model from the Lean and checked against it by "
    "separate model calls; nobody has independently reviewed this blueprint."
)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="a clone of openai/math")
    ap.add_argument("--size", type=int, default=46)
    ap.add_argument("-o", "--output", default="skeleton.json")
    a = ap.parse_args()
    root = Path(a.repo) / "lean"
    out = Path(a.output)
    commit = subprocess.run(["git", "-C", str(Path(a.repo)), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()

    project = Project(root, FOLDERS)
    print(f"{len(project.decls)} declarations in {len(FOLDERS)} files")

    sk = build(project, ROOTS, size=a.size, pins=PINS,
               title="Birch and Swinnerton-Dyer: what OpenAI's Lean proof establishes",
               doc_source="docstrings", undocumented=0,
               lean={"root": os.path.relpath(root.absolute(), out.absolute().parent),
                     "repo_url": REPO, "commit": commit})
    sk["home"] = REPO
    sk["notice"] = NOTICE
    sk["chapters"] = [{"id": i, "title": t, "part": p} for i, t, p in CHAPTERS]
    for n in sk["nodes"]:
        n["chapter"] = chapter_of(n["decl"], n.get("file", ""))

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
        {"id": "docstrings", "title": "the docstrings of the Lean sources", "author": "OpenAI",
         "url": REPO, "licence": "Apache-2.0", "authority": "author", "reuse": "quote"},
        {"id": "guide", "title": "the release's own scope note, lean/docs/386.md", "author": "OpenAI",
         "url": GUIDE, "licence": "Apache-2.0", "authority": "author", "reuse": "quote"},
        {"id": "sutherland", "title": "Andrew Sutherland's independent verification and commentary",
         "author": "Andrew V. Sutherland (MIT)", "url": SUTHERLAND,
         "licence": "unknown", "authority": "third-party", "reuse": "paraphrase"},
    ]
    out.write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(sk['nodes'])} nodes in {len(sk['chapters'])} chapters, {len(sk['edges'])} edges; "
          f"{dict(Counter(n['chapter'] for n in sk['nodes']))}")
    print(f"Wrote {out}. Next: greenprint blueprint {out} --analyse-only")


if __name__ == "__main__":
    main()
