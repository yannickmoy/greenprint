#!/usr/bin/env python3
"""Build skeleton.json for the Lean checks of "Elliptic Curve Discrete Logarithms in L[1/2] Time".

    python prepare.py --repo MATH_CHECKOUT [-o skeleton.json] [--size 30]

MATH_CHECKOUT  a clone of https://github.com/kzoacn/math at tag ec-dlog-sqrt12-v1
               (preprint and notes CC BY 4.0, code MIT)

The release has no blueprint, so the skeleton comes from the code: greenprint reads the Lean
sources, follows the uses from the four top-level results of lean/ec-dlog-sqrt12 and keeps the
milestones of the dominator tree (see greenprint/skeleton.py).

Scope, which the blueprint's notice repeats: these modules do NOT prove the paper's Theorem 1.2.
They check two implications used in its Section 10 and compare definitions with the machine
theorem of the earlier release (ec-dlog-lean-v1, Theorem 1.1, whose time constant is
unspecified). Every statement below has explicit hypotheses that the Lean does not discharge;
the paper's prose supplies them. The project's own README says so, and its proof guide points at
the three places where the formal checks stop.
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
FOLDERS = ["lean/ec-dlog-sqrt12", "lean/ec-dlog-lean/certified"]
ROOTS = ["SqrtTwelveInterface.rate_at_v1", "SqrtTwelveInterface.halts_at_v1",
         "LocalTape.buffer_return", "LocalTape.left_return"]
PINS = ["SqrtTwelveRate.exact_clock", "SqrtTwelveRate.Schedule", "LocalTape.Reads",
        "LocalTape.Frame", "SqrtTwelveRate.optimum", "LocalTape.local_run"]

CHAPTERS = [
    ("claim", "What is claimed, and what these modules check", ""),
    ("tape", "A run only depends on the tape it visits", "LocalTape.lean"),
    ("rate", "From stage costs to the exponent $\\sqrt{12}$", "RateSqrtTwelve.lean"),
    ("scale", "The normalisation $L_q[1/2,\\cdot]$", "ECIdentity/Rate.lean"),
    ("interface", "Agreement with the machine theorem of Theorem 1.1", "AgainstV1.lean"),
]

# Chapter of each node, by its declaration's name (first match wins); the rest is "rate".
BY_NAME = [
    ("SqrtTwelveInterface.", "interface"),
    ("ECSolve.Specification.", "claim"),
    ("LocalTape.", "tape"),
    ("ECIdentity.Rate.", "scale"),
]


def chapter_of(decl: str) -> str:
    for prefix, ch in BY_NAME:
        if decl.startswith(prefix):
            return ch
    return "rate"


NOTICE = (
    "These pages explain the Lean modules of the release ec-dlog-sqrt12-v1 of kzoacn/math, which "
    "accompanies a preprint claiming an $L_q[1/2,\\sqrt{12}]$ time bound for elliptic curve discrete "
    "logarithms. Read the scope carefully. The modules do \\emph{not} prove that bound. They check two "
    "implications used in Section~10 of the paper and compare two definitions with the earlier machine "
    "theorem of ec-dlog-lean-v1, whose own time constant is unspecified. Every result below carries "
    "hypotheses that the Lean does not establish: the address bound of a run, and the stage costs of the "
    "algorithm. The paper's prose supplies them, and the project's README states that the checked "
    "implications do not establish the $\\sqrt{12}$ bound. The release also states that the work is "
    "primarily AI-generated and awaits human review. The statements here were written by a language "
    "model from the Lean source and checked against it by a separate model call; nobody has reviewed "
    "either the preprint's mathematics or this blueprint."
)

GUIDE = (
    "the project's proof guide (proof-guide.md) and README files, CC BY 4.0, "
    "\u00a9 Kaiyi Zhang; see " + RELEASE
)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="a clone of kzoacn/math at tag ec-dlog-sqrt12-v1")
    ap.add_argument("--size", type=int, default=30)
    ap.add_argument("-o", "--output", default="skeleton.json")
    a = ap.parse_args()
    root = Path(a.repo)
    out = Path(a.output)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    project = Project(root, FOLDERS)
    sk = build(project, ROOTS, size=a.size, pins=PINS,
               title="Elliptic curve discrete logarithms: the Lean checks for an L_q[1/2, √12] bound",
               doc_source="docstrings", undocumented=0,
               lean={"root": os.path.relpath(root.absolute(), out.absolute().parent),
                     "repo_url": REPO, "commit": commit})
    sk["home"] = RELEASE
    sk["notice"] = NOTICE
    sk["chapters"] = [{"id": i, "title": t, "part": p} for i, t, p in CHAPTERS]
    for n in sk["nodes"]:
        n["chapter"] = chapter_of(n["decl"])
    sk["sources"] = [
        {"id": "docstrings", "title": "the module docstrings of the Lean code", "author": "Kaiyi Zhang",
         "url": REPO + "/tree/ec-dlog-sqrt12-v1/lean/ec-dlog-sqrt12", "licence": "MIT",
         "authority": "author", "reuse": "quote"},
        {"id": "guide", "title": GUIDE, "author": "Kaiyi Zhang", "url": RELEASE,
         "licence": "CC BY 4.0", "authority": "author", "reuse": "quote"},
    ]
    out.write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    from collections import Counter
    print(f"{len(sk['nodes'])} nodes in {len(sk['chapters'])} chapters, {len(sk['edges'])} edges; "
          f"{dict(Counter(n['chapter'] for n in sk['nodes']))}")
    print(f"Wrote {out}. Next: greenprint blueprint {out} --analyse-only")


if __name__ == "__main__":
    main()
