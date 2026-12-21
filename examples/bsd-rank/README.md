# Birch and Swinnerton-Dyer: what OpenAI's Lean proof establishes

[openai/math](https://github.com/openai/math) at commit `8213450` (Apache-2.0) carries the December 2026 release whose headline paper is [*The rank conjecture of Birch and Swinnerton-Dyer for elliptic curves over ℚ*](https://github.com/openai/math/blob/82134501e62799757b9ca899d24403885c3dd1bf/preprints/The-rank-conjecture-of-Birch-and-Swinnerton-Dyer-for-elliptic-curves-over-Q-December-19-2026/paper.pdf). Andrew Sutherland (MIT) rechecked the formalisation independently and wrote it up at [math.mit.edu/~drew/openai-bsd](https://math.mit.edu/~drew/openai-bsd/).

This blueprint covers 44 results in 5 chapters, built from the Lean with no blueprint in the repository. The page is `index.html`.

## What is and is not proved

| Over | Rank part | Leading coefficient |
|---|---|---|
| ℚ, elliptic curves | **proved** (`weakBSD`) | **not proved** |
| global function fields, abelian varieties | **proved** | **proved** (`birch_swinnerton_dyer`) |

That distinction is the page's reason for existing. Over ℚ what is formalised is *weak BSD*: the $L$-series has a meromorphic continuation whose order of vanishing at $s=1$ equals the rank of $E(\mathbb{Q})$. The conjecture also predicts the leading coefficient at $s=1$, from the regulator, the order of Ш, torsion and local factors — and over ℚ that is absent. The release's own scope note (`lean/docs/386.md`) says the rank equality leaves the leading coefficient undetermined in general. The full formula is proved only in the function-field chapter, a genuinely different setting where the $L$-function is a ratio of two polynomials in $q^{-s}$.

Also proved: Ш is finite for elliptic curves over ℚ and for abelian varieties over any number field, and the Tate conjecture for divisors on smooth projective surfaces over finite fields, with both ℚ_ℓ and ℤ_ℓ coefficients.

Two scope points come from Sutherland rather than from the repository. The Riemann hypothesis for elliptic curves is used inside the BSD argument but is not among the five stated challenges — he extracted it as a sixth — and it rests on modularity, which is cited rather than formalised. The paper's extension to symmetric powers is not formalised at all. Neither has anything to do with the classical Riemann hypothesis, which is untouched here.

On trust: the solutions use only `propext`, `Classical.choice` and `Quot.sound`, and contain no `sorry`. Sutherland rebuilt each challenge on separate machines with their networks cut, compiling Mathlib from source without a cache, through four independent kernels; all his checks passed. He is careful that a kernel confirms a proof is valid but says nothing about what the theorem *states* — which is what a blueprint is for.

## Why this one stops at the statements

greenprint usually follows the dependency graph down from the main theorem. Here that does not work, and the reason is worth recording.

Following the uses from `weakBSD` reaches **28,739 declarations**, 27,325 of them under `OAI/NumberTheory/BSD/RADCOM/`. That layer is machine-generated. Only 17% of the closure carries a docstring, and `RADCOM/Join/` has 16 in some 7,000 declarations. Its identifiers are code names — `Join.C04.Company`, `Rostrum.Winery.provide`, `Join.Mix.ReturnsThm` — and a typical statement is one generated constant applied to a list of others:

```lean
public theorem OAI.NumberTheory.BSD.RADCOM.Join.C04.Construction :
    @_root_.OAI.NumberTheory.BSD.RADCOM.C04.Construction :=
  @_root_.OAI.NumberTheory.BSD.RADCOM.C04.construction
      (@_root_.OAI.NumberTheory.BSD.RADCOM.Join.Curve.PacketFields) ...
```

A dominator tree over that graph faithfully picks out the bottlenecks of the plumbing, which is not an explanation of anything. Even the documented layer under `RADCOM/C02`–`C16` speaks a private vocabulary — "convert money to extended nonnegative quantities at a fixed temperature" — for which the paper is the only key.

So this example is rooted at the other end: the six comparator statements and the definitions they are built from, scanned out of eleven named files rather than a directory. That is also the part a reader most needs, and the part Sutherland's verification does *not* speak to.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). Eleven files, 151 declarations, closure 94, 44 milestones. Solution-side files are listed first, so the proved copy of each name wins over the `sorry`-bearing one in the challenge file — the challenge files carry `sorry` by design.

2. **Prose.** Each statement written from the Lean text. No `sorry`, `admit`, `native_decide` or `axiom` in any of the 44.

3. **Back-check.** Separate model instances compared each informal statement with its Lean declaration. Two were corrected: `Gm` was too vague to be a statement of the structure, omitting that its sections are *identified with the units* of the ring of global sections; and `NT` claimed the quadratic normalisation removes dependence on the model, which that declaration does not state. **All 44 now match.**

4. **Plain language.** `greenprint explain` wrote the reader-facing layers: a plain title and summary for each of the 44 results, a story in 9 illustrated steps, and a 25-term glossary. All of it is in `explanations.json`, which is the file to edit.

## Running it again

```sh
git clone https://github.com/openai/math ../../../math       # large: ~4.6 GB
git -C ../../../math fetch origin 82134501e62799757b9ca899d24403885c3dd1bf
git -C ../../../math checkout 82134501e62799757b9ca899d24403885c3dd1bf
python prepare.py --repo ../../../math
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint explain --answers model
greenprint build
```

With `--answers model` no model is called: the saved answers are used and any missing one is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. `greenprint blueprint skeleton.json --analyse-only` runs the Lean side alone.
