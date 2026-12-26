# The abc conjecture, as OpenAI's Lean proof actually states it

[openai/math](https://github.com/openai/math) at commit `8213450` (Apache-2.0) contains the December 2026 formalisation behind [*The abc conjecture*](https://github.com/openai/math/blob/82134501e62799757b9ca899d24403885c3dd1bf/preprints/The-abc-conjecture-December-11-2026/paper.pdf). Andrew Sutherland (MIT) replayed it independently and wrote up his checks at [math.mit.edu/~drew/abc](https://math.mit.edu/~drew/abc/).

This blueprint covers **58 results in 6 chapters**, built from the Lean with no blueprint in the repository. The page is `index.html`.

## Three things worth knowing

**abc here is a corollary, not a standalone argument.** The integer statement is deduced from the impossibility of a configuration called the *finite obstruction*; the same obstruction, in list form, drives the higher-dimensional theorem. The release's own scope note says Lean proves abc over every number field, not only over ℚ. The last two chapters are what the method really gives; the first chapter is the special case everyone recognises.

**The constant is explicit, and it is enormous.** `cutoff δ` unfolds to 3 raised to 2 raised to a power of a power of 2^⌈64000/η⌉. Nothing is hidden and nothing is estimated — but nobody will compute with it. What is genuinely proved is sharper than the size suggests: the *least* valid multiplier exists, is attained by a triple below that cutoff, and for rational ε = p/q is an exact q-th root of a computed rational whose every binary digit a primitive recursive function returns.

**An independent check settles less than it sounds like.** Sutherland replayed exactly these eleven theorems through four kernels on a network-cut machine with Mathlib built from source; all passed, on Lean's three standard axioms and nothing else. He is explicit that whether the Lean statements say what the papers claim is a separate question — which is the question this page exists to help with. The challenge files themselves carry `sorry`: statements live there, proofs live in solution modules, and that split is what this blueprint reads.

## What is in each chapter

| Chapter | Nodes | What it covers |
|---|---:|---|
| What abc says | 5 | `radical`, `quality`, and the three classical statements |
| An explicit constant | 8 | η, Witt length, digit count, height threshold, cutoff; the radical bound |
| The least multiplier, and computing it | 10 | the optimum, its attainment, primitive recursive maximisers and digits |
| How the integer proof runs | 11 | the finite obstruction and the machinery that produces it |
| The smallest exceptional locus | 13 | four-term solutions, the genus/degree test, computable equations |
| abc over number fields, and in higher dimension | 11 | Theorem B, the Jacobian bounds, the uniform forms bound |

The eleven roots are exactly Sutherland's eleven theorems. Three of them live outside `OAI/NumberTheory/ABC/` — the higher-dimensional results are under `Vojta/Unbounded`, which is itself the finding that abc is a corollary here.

## Why the dependency graph works here (and didn't for BSD)

The companion example [`bsd-rank`](../bsd-rank/) had to stop at the statement surface: the closure under its main theorem was 28,739 declarations of machine-generated plumbing named `Join.C04.Company`, 17% documented. This one is the opposite case and shows what greenprint is actually for.

The closure under the eleven roots is **4,823 declarations**, 29% carrying docstrings, in modules named for what they do — `Rational`, `Polar`, `Decoder`, `Count`, `Cost`, `LinearForms`, `Four`. The docstrings cite the paper by section. `Main.lean` contains a readable tactic proof with comments. So the milestones come from the dominator tree, and the blueprint follows the argument down into the machinery rather than describing only its conclusions.

One structural finding fell out of that: `uniformFormsBound`, the engine of the higher-dimensional chapter, uses `Polar.polar` and `Cost.activation` — the same polarisation and cost machinery as the integer proof. The two results are not two proofs but two readings of one obstruction.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). Three Lean trees plus the four challenge files, 263,022 declarations scanned, 4,823 in the closure, 58 milestones by dominator weight plus pins, 6 chapters.
2. **Prose.** Each statement written from the Lean text. `--analyse-only` reports 58 of 58 declarations found and **no escape hatches** — no `sorry`, `admit`, `native_decide` or `axiom` anywhere in the 58.
3. **Back-check.** Separate model instances, which had not seen the statements being written, compared each one with its Lean declaration.
4. **Plain language.** `greenprint explain` wrote the reader-facing layers — a plain title and summary per result, an illustrated story, a glossary. All of it is in `explanations.json`, which is the file to edit.

## Running it again

```sh
# greenprint can now take the GitHub URL directly, and clone the subtree itself:
greenprint skeleton https://github.com/openai/math/tree/main/lean --main OAI.NumberTheory.ABC.abc

# this example pins the commit and the roots, so use its own script:
git clone https://github.com/openai/math ../../../math      # large: ~4.6 GB
git -C ../../../math fetch origin 82134501e62799757b9ca899d24403885c3dd1bf
git -C ../../../math checkout 82134501e62799757b9ca899d24403885c3dd1bf
python prepare.py --repo ../../../math
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint explain --answers model
greenprint build
```

With `--answers model` no model is called: the saved answers are used and any missing one is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. The scan takes about three minutes.
