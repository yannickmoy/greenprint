#!/usr/bin/env python3
"""Build skeleton.json for OpenAI's Lean proof of finite-time blowup for Navier–Stokes.

    python prepare.py --lean NAVIER_STOKES_AND_EULER [-o skeleton.json] [--size 54]

NAVIER_STOKES_AND_EULER  a clone of https://github.com/openai/NavierStokesAndEuler (Apache-2.0)

There is no blueprint or community map of this proof, so the skeleton comes from the code:
greenprint reads all 50,000 declarations, follows the uses from the two main theorems (cases
(C) and (D) of the Clay problem) and keeps the milestones of the dominator tree, the
declarations whose docstrings cite the paper, and a few pinned ones (see greenprint/skeleton.py).
The chapters follow the sections of the paper; the docstrings are the authors' text (Apache-2.0);
the paper ("Finite time blowup for Navier–Stokes", OpenAI, no licence stated) is only paraphrased.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.leanscan import Project          # noqa: E402
from greenprint.skeleton import build             # noqa: E402

PAPER = "https://cdn.openai.com/pdf/32d9f210-8b73-45e0-91bc-82a30aef8a9a/navier-stokes.pdf"
ROOTS = ["NavierStokes.Comparator.navier_stokes_breakdown_R3",
         "NavierStokes.Comparator.navier_stokes_breakdown_periodic"]
PINS = ["NavierStokes.PeriodicPaper.periodic_corollary",
        "NavierStokesR3.ProblemStatement.GlobalFiniteEnergySolution"]

CHAPTERS = [
    ("statement", "The problem and the two breakdown theorems", "§1, §10.4–10.5"),
    ("leading", "The leading profile and its stress cone", "§3.1–3.2, §4, Appendices A–C"),
    ("base", "Correcting the base flow to every order", "§5"),
    ("pulses", "Oscillatory pulses and their momentum flux", "§6–7"),
    ("cycle", "Correction cycles, summation and the local field", "§8–9"),
    ("force", "Localisation, forcing and whole-space breakdown", "§10"),
]

# Chapter of each node, by its declaration's namespace (first match wins); the rest is "leading".
BY_NAMESPACE = [
    ("NavierStokes.Comparator.", "statement"), ("NavierStokesR3.ProblemStatement.", "statement"),
    ("NavierStokesR3.theorem_1_1", "statement"), ("NavierStokes.PeriodicPaper.", "statement"),
    ("NavierStokes.ActualSlowAxis.", "base"), ("NavierStokes.ReferenceBounds.", "base"),
    ("NavierStokes.AxisSeries.", "base"),
    ("NavierStokes.PulseCone.", "pulses"), ("NavierStokes.PrimaryTargetBounds.", "pulses"),
    ("NavierStokes.PrimaryGeometryAssembly.", "pulses"),
    ("NavierStokes.ActualCyclePreservation.", "cycle"), ("NavierStokes.CorrectionAnalyticStep.", "cycle"),
    ("NavierStokes.CrossBasedMeanComposition.", "cycle"), ("NavierStokes.ActualParticularCycleData.", "cycle"),
    ("NavierStokes.GluedStageEstimates.", "cycle"), ("NavierStokes.ActualPhysicalStageBounds.", "cycle"),
    ("NavierStokes.ActualSignedPhysicalCoherence.", "cycle"), ("NavierStokes.DiagonalScale.", "cycle"),
    ("NavierStokes.ActualCandidateAssembly.estimates", "cycle"),
    ("NavierStokes.ActualCandidateAssembly.physicalData", "cycle"),
    ("NavierStokes.ActualCandidateAssembly.", "force"), ("NavierStokes.GermCandidateAssembly.", "force"),
    ("NavierStokes.CandidateConsequences.", "force"), ("NavierStokesR3.ActualCandidate.", "force"),
]

# The paper, paraphrased section by section (it states no licence: nothing here is quoted).
PAPER_TEXT = {
    "statement": "The paper's main theorem: for every positive viscosity there are a smooth, compactly supported "
                 "force and a solution starting from rest whose kinetic energy stays bounded while its maximum speed "
                 "becomes unbounded as time approaches 1. It derives the two breakdown alternatives of the Clay "
                 "problem: on the whole space (no global smooth solution with bounded energy) and, in Section 10.5, "
                 "on the torus by periodising the construction (Corollary 10.6).",
    "leading": "The construction starts from an axisymmetric flow that concentrates at the origin at time 1, with a "
               "thin core and a growing swirl. In similarity variables the profile equations are solved so that the "
               "momentum residual is the divergence of a stress supported in an annulus and lying in an admissible "
               "cone (Lemma 4.5 gives an equivalent test for the cone). Five cumulative radial integrals are matched "
               "so that the profile joins a heat-equation exterior (Theorem 4.6, with Appendices A-C: moment matching, "
               "the analytic profile near the axis and its continuation, and the realisation of the cone).",
    "base": "Section 5 corrects the base flow to every order: the order-n coefficients are solved near the axis "
            "(Lemma 5.1), five moment integrals are cancelled while keeping the stress in the annulus (Lemma 5.2), "
            "all orders are built by induction (Proposition 5.3) and summed with cutoffs that keep the velocity "
            "divergence-free (Lemma 5.4), giving smooth axisymmetric base fields whose residual is a stress divergence "
            "plus a flat error (Proposition 5.5).",
    "pulses": "Sections 6-7 insert two families of oscillatory pulses, supported on separated rectangles of an "
              "auxiliary torus, which take energy from the shear of the background and decay by viscosity. Their "
              "amplitudes are chosen so that the averaged momentum flux (covariance) of the pulses equals the "
              "required annular stress (Propositions 7.5 and 7.6), and an exact curl construction keeps the velocity "
              "divergence-free (Lemma 7.7).",
    "cycle": "Sections 8-9 iterate correction cycles. Mean corrections with compact support fix three compatibility "
             "defects in the integrated equations (Section 8); each full cycle improves the order of the residual "
             "by one tenth while preserving bounds and moments (Proposition 9.6); all partial sums live on one common "
             "domain (Lemma 9.7) with physical derivative bounds (Lemma 9.8), and summing the corrections with "
             "cutoffs gives smooth divergence-free local fields that still blow up (Proposition 9.9).",
    "force": "Section 10 localises the fields in space and time (Proposition 10.1), extends the residual to a smooth "
             "compactly supported force on the whole half-line of times (Lemmas 10.2-10.3), bounds the energy and "
             "dissipation (Lemma 10.4) and shows that any smooth solution with the same force, zero datum and bounded "
             "energy agrees with the constructed one before time 1 (Lemma 10.5), which contradicts the blowup.",
}


def chapter_of(name: str) -> str:
    for prefix, ch in BY_NAMESPACE:
        if name.startswith(prefix):
            return ch
    return "leading"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lean", required=True)
    ap.add_argument("-o", "--output", default="skeleton.json")
    ap.add_argument("--size", type=int, default=54)
    a = ap.parse_args(argv)
    root = Path(a.lean)
    print("Reading the Lean project (about half a minute)...", file=sys.stderr)
    project = Project(root, ["NavierStokes", "Euler"])
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    chapters = {name: chapter_of(name) for name in project.decls}
    sk = build(project, ROOTS, size=a.size, pins=PINS, doc_source="docstrings", chapters=chapters,
               title="Finite-time blowup for Navier–Stokes: a blueprint of OpenAI's Lean proof",
               lean={"root": os.path.relpath(os.path.abspath(root), os.path.dirname(os.path.abspath(a.output))),
                     "repo_url": "https://github.com/openai/NavierStokesAndEuler", "commit": commit,
                     "url_prefix": ""})
    sk["chapters"] = [{"id": c, "title": t, "paper": s} for c, t, s in CHAPTERS]
    sk["sources"] = [
        {"id": "docstrings", "title": "docstrings of the Lean code", "author": "OpenAI",
         "url": "https://github.com/openai/NavierStokesAndEuler", "licence": "Apache-2.0",
         "authority": "author", "reuse": "quote"},
        {"id": "paper", "title": "Finite time blowup for Navier–Stokes (paper)", "author": "OpenAI",
         "url": PAPER, "licence": "none stated", "authority": "author", "reuse": "paraphrase"},
    ]
    sk["fragments"] += [{"source": "paper", "chapters": [c], "text": t, "note": "paraphrase of the paper"}
                        for c, t in PAPER_TEXT.items()]
    sk["notice"] = ("This blueprint was written by a language model from OpenAI's Lean proof of finite-time blowup "
                    "for the Navier–Stokes equations with smooth forcing (cases (C) and (D) of the Clay problem), "
                    "with the code's docstrings and a paraphrase of the paper as context. The proof was produced by AI "
                    "agents and has not been peer reviewed. The results were chosen from the dependency graph of the "
                    "code; each statement was compared with its Lean statement by a second model. A result is marked "
                    "formalised when its Lean source contains no sorry, admit or axiom; greenprint did not build "
                    "the code.")
    sk["home"] = "https://openai.com/index/navier-stokes-solution/"
    Path(a.output).write_text(json.dumps(sk, indent=1, ensure_ascii=False), encoding="utf-8")
    from collections import Counter
    print(f"{len(sk['nodes'])} nodes ({sk['stats']['closure']} declarations below the main theorems), "
          f"{len(sk['edges'])} edges, chapters {dict(Counter(n['chapter'] for n in sk['nodes']))} -> {a.output}")


if __name__ == "__main__":
    main()
