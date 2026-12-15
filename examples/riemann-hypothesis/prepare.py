#!/usr/bin/env python3
"""Build skeleton.json for the claimed proof of the Riemann Hypothesis (Alpöge, release of 2026-11-20).

    python prepare.py --lean RIEMANN_LEAN --atlas RIEMANN_REV --steps RIEMANN [-o skeleton.json]

RIEMANN_LEAN  a clone of https://github.com/tamnd/riemann-lean (the release, byte for byte)
RIEMANN_REV   a clone of https://github.com/nasqret/riemann-rev (the atlas: data/model.json)
RIEMANN       a clone of https://github.com/tamnd/riemann (proof/steps/*.md)

Where each part of the skeleton comes from:
* nodes, chapters and dependencies: the atlas's 109 nodes, 14 components and 113 edges, pinned to
  the same archive (SHA-256 9631b4f0...) as riemann-lean; greenprint blueprint checks each one
  against the Lean source again, and adds the dependencies it finds there;
* text about each node: the atlas's contract and idea (BSD Zero Clause), and tamnd's step file for
  the declaration when there is one (CC BY 4.0); both say they were written with an AI assistant;
* text about each chapter: the atlas's component notes, and paraphrases of the author's note
  (https://alpo.ge/remark.pdf, no licence: paraphrased only, never quoted).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ARCHIVE_SHA = "9631b4f020199e580ba86178cb56c6e9b09f690c2369a80dc4334aa93f49c7fc"

SOURCES = [
    {"id": "author", "title": "L. Alpöge, note announcing the proof (remark.pdf)", "author": "Levent Alpöge",
     "url": "https://alpo.ge/remark.pdf", "licence": "none stated", "authority": "author", "reuse": "paraphrase"},
    {"id": "atlas", "title": "riemann-rev atlas", "author": "Bartosz Naskręcki (with an AI assistant)",
     "url": "https://github.com/nasqret/riemann-rev", "licence": "BSD Zero Clause", "authority": "community-ai",
     "reuse": "paraphrase"},
    {"id": "tamnd", "title": "tamnd/riemann proof steps", "author": "tamnd (drafted with Claude)",
     "url": "https://github.com/tamnd/riemann", "licence": "CC BY 4.0", "authority": "community-ai",
     "reuse": "paraphrase"},
]

# The author's note, paraphrased chapter by chapter (from its timeline of ideas). Item numbers are the
# note's own. The note has no licence, so nothing here is quoted.
AUTHOR = {
    "statistic": "The note's timeline moves at one point from the determinant method to a von Mangoldt-type "
                 "sum over the integers up to X, with a sign coming from the Guinand-Weil explicit formula and a "
                 "test function chosen to control a variance (item 5).",
    "criterion": "The note presents the final estimate as a smoothed positivity statement whose output is a bound "
                 "just below 1 for the relevant exponent (item 6), reached after iterating Parseval k times (item 5).",
    "residues": "The note mentions the explicit formula and smoothing as the bridge from prime sums to zeros (item 5).",
    "cohomology": "According to the note, the square-root-quality remainder comes from a cohomological estimate in "
                  "the style of Katz (item 5), and the classes left over in H^1 are handled by a weakened form of "
                  "Vandiver's conjecture, with covolume and congruence computations (items 17-18).",
    "family": "The note describes iterated theta lifts between totally definite unitary groups, "
              "U(X_0) to U(X_1) and so on up to U(X_m), as a way to gain multiplicity m, with m of the order of the "
              "square root of X (item 8). It presents this as the number-field counterpart of the multiplicity in "
              "Stepanov's function-field argument (items 1 and 4). Norms, levels and cancellation are estimated with "
              "Chowla-Selberg, Weyl and the Siegel mass formula (items 9-10); a seesaw identifies the period of a "
              "lift with a Bessel period, following Rallis (item 12); a Bost slope inequality and the cost of each "
              "lift close the count (items 13-14).",
    "primes": "In the note, an Iwasawa tower is chosen by analogy with a pigeonhole argument over finite fields "
              "(item 11), and the choice of tower uses a Behrend-type construction (item 19), which the author "
              "says in a footnote is probably unnecessary.",
    "comparison": "The note mentions gluing an integral structure across Hecke characters, a relative trace formula, "
                  "and Cauchy-Schwarz with a bound for a Poincaré series (items 15-16).",
    "endpoints": "The author announces a proof of the Riemann Hypothesis and says the method gives the Generalized "
                 "Riemann Hypothesis for Dirichlet L-functions; he says the work was done with Claude, that the "
                 "formal proof in Lean is complete and uses no extra assumptions, and that a readable account is "
                 "not written yet. He expects the argument to simplify a lot.",
}

KINDS = {"export": "theorem", "producer": "proposition", "definition": "definition", "bundle": "lemma",
         "reducer": "lemma", "wrapper": "lemma", "lemma": "lemma", "alternative": "lemma"}
EDGE_KINDS = {"statement": "statement", "calls": "proof", "bundle-field": "proof", "support": "proof",
              "analogy": "related", "alternative": "related"}


def front_matter(text: str) -> tuple[dict, str]:
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).split("\n"):
        k, _, v = line.partition(":")
        fm[k.strip()] = v.strip()
    return fm, m.group(2)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lean", required=True)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--steps", required=True)
    ap.add_argument("-o", "--output", default="skeleton.json")
    a = ap.parse_args(argv)
    lean_repo, atlas, steps = Path(a.lean), Path(a.atlas), Path(a.steps)
    model = json.loads((atlas / "data" / "model.json").read_text(encoding="utf-8"))
    src_md = (lean_repo / "SOURCE.md").read_text(encoding="utf-8")
    if ARCHIVE_SHA not in src_md or model["pins"]["archive_sha256"] != ARCHIVE_SHA:
        raise SystemExit("the atlas and riemann-lean are not pinned to the same release")
    commit = subprocess.run(["git", "-C", str(lean_repo), "rev-parse", "HEAD"], capture_output=True,
                            text=True, check=True).stdout.strip()
    tiers = model["tiers"]

    chapters = [{"id": c["id"], "title": c["title"], "part": c["stratum"]} for c in model["components"]]
    nodes, fragments = [], []
    by_decl: dict[str, str] = {}
    for n in model["nodes"]:
        if not n.get("declaration"):
            # the two "motivation" nodes paraphrase the author's note: they become chapter text
            fragments.append({"source": "atlas", "chapters": [n["component"]],
                              "text": f"{n['title']}: {n['contract']} {n['idea']}", "url": n.get("url")})
            continue
        m = re.search(r"/blob/[0-9a-f]+/(.+?)#L(\d+)", n["url"])
        tier = tiers.get(n.get("tier"), {})
        nodes.append({"id": n["id"], "decl": n["declaration"], "file": m.group(1), "line": int(m.group(2)),
                      "chapter": n["component"], "kind": KINDS.get(n["kind"], "lemma"),
                      "evidence": f"Verification recorded by the atlas: {tier.get('label', n.get('tier'))}"})
        by_decl[n["declaration"]] = n["id"]
        text = f"Atlas title: {n['title']}.\nWhat it says: {n['contract']}\nIdea: {n['idea']}"
        if n.get("assumptions"):
            text += "\nHypotheses: " + "; ".join(n["assumptions"])
        fragments.append({"source": "atlas", "nodes": [n["id"]], "text": text, "url": n["url"]})
    edges = [{"from": e["from"], "to": e["to"], "kind": EDGE_KINDS.get(e["relation"], "related")}
             for e in model["edges"] if e["from"] in {x["id"] for x in nodes} and e["to"] in {x["id"] for x in nodes}]

    # tamnd's step files, matched by declaration name (full, or a unique tail)
    tails: dict[str, set[str]] = {}
    for d, nid in by_decl.items():
        parts = d.split(".")
        for k in range(1, len(parts) + 1):
            tails.setdefault(".".join(parts[-k:]), set()).add(nid)
    matched = 0
    for p in sorted((steps / "proof" / "steps").glob("*.md")):
        fm, body = front_matter(p.read_text(encoding="utf-8"))
        hit = tails.get(fm.get("decl", ""), set())
        if len(hit) != 1:
            continue
        body = re.sub(r"\]\(/step/[^)]*\)", "]", body).strip()
        if len(body) > 3500:
            body = body[:3500].rsplit("\n", 1)[0] + "\n..."
        fragments.append({"source": "tamnd", "nodes": sorted(hit), "text": body,
                          "url": f"https://github.com/tamnd/riemann/blob/main/proof/steps/{p.name}"})
        matched += 1

    for c in model["components"]:
        text = f"{c['title']} ({c.get('kicker', '')}). {c.get('gist', '')}\nKey formula: {c.get('statement', '')}\n" + \
               "\n".join(c.get("explanation", []))
        if c.get("check"):
            text += f"\nWhat checking does not settle here: {c['check']}"
        fragments.append({"source": "atlas", "chapters": [c["id"]], "text": text})
    for cid, text in AUTHOR.items():
        fragments.append({"source": "author", "chapters": [cid], "text": text,
                          "note": "paraphrase of the note, not its words"})

    sk = {
        "schema": "greenprint-skeleton/1",
        "title": "The announced proof of the Riemann Hypothesis: a blueprint of the Lean code",
        "notice": ("This blueprint was written by a language model from the Lean code of a claimed proof "
                   "(L. Alpöge, release of 20 November 2026), with help from texts by the author and by others. "
                   "The proof has not been refereed. Each statement here was compared with its Lean statement by "
                   "a second model; each says where its text came from. Neither replaces reading the Lean. "
                   "A result is marked formalised when its Lean source contains no sorry, admit or axiom; "
                   "greenprint did not build the code (others report two independent kernel checks)."),
        "lean": {"root": os.path.relpath(os.path.abspath(lean_repo / "lean"), os.path.dirname(os.path.abspath(a.output))),
                 "repo_url": "https://github.com/tamnd/riemann-lean",
                 "commit": commit, "url_prefix": "lean/"},
        "home": "https://alpo.ge",
        "sources": SOURCES, "chapters": chapters, "nodes": nodes, "edges": edges, "fragments": fragments,
    }
    Path(a.output).write_text(json.dumps(sk, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(nodes)} nodes, {len(edges)} edges, {len(chapters)} chapters, {len(fragments)} fragments "
          f"({matched} step files matched) -> {a.output}")


if __name__ == "__main__":
    main()
