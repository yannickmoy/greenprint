# A blueprint for the announced proof of the Riemann Hypothesis

On 20 November 2026 Levent Alpöge announced a proof of the Riemann Hypothesis, and of the Generalized Riemann Hypothesis for Dirichlet L-functions, as Lean 4 code (about 175,000 files, with no comments and no blueprint). The proof has not been refereed. This folder holds a blueprint of that code written with `greenprint blueprint`, and the greenprint page built from it (`index.html`).

**What this is not.** It is not a proof, a review or an endorsement of the claim. It is a map of what the Lean code states, written by a language model, so that a reader can find their way into the code. Each statement says what the corresponding Lean statement says, and was checked for that; whether the Lean statements mean what the announcement claims, and whether the code builds, are separate questions.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). The choice of 107 results, their 14 chapters and the known dependencies come from the [riemann-rev atlas](https://github.com/nasqret/riemann-rev) (B. Naskręcki, BSD Zero Clause), which is pinned to the same release archive (SHA-256 `9631b4f0…`) as [tamnd/riemann-lean](https://github.com/tamnd/riemann-lean), the byte-for-byte copy of the release used for the source links.
2. **Lean analysis.** greenprint found all 107 declarations at their lines, found no `sorry`, `admit`, `native_decide` or `axiom` in them, added 14 dependencies that the code shows and the atlas does not record, and kept 10 links that the atlas records but the code does not show as *related* rather than as uses.
3. **Prose.** Each node's statement and proof sketch were written from its Lean text, with the atlas's notes and, for 30 declarations, the step pages of [tamnd/riemann](https://github.com/tamnd/riemann) (CC BY 4.0) as context. Both of those texts say they were produced with an AI assistant. Chapter introductions also paraphrase the author's note ([remark.pdf](https://alpo.ge/remark.pdf); it has no licence, so nothing from it is quoted). Every node says which of these it drew on.
4. **Back-check.** Each informal statement was compared with its Lean statement by separate model instances that saw only the two statements and the Lean source, not the writer's sources. The first pass found 6 mismatches out of 107 (a missing integrability hypothesis, a special case at ℓ = 2, a constant presented as part of a statement, and similar); they were corrected and checked again until all 107 matched.

The answers are in `model/answers/` (node texts, check verdicts and chapter introductions). The prompts that produced them are not kept here, because they quote the Lean code, whose copyright stays with its author; they are written again by the command below.

## Running it again

```sh
git clone https://github.com/tamnd/riemann-lean ../../../riemann-lean   # the release (1.8 GB)
git clone https://github.com/nasqret/riemann-rev ../../../riemann-rev
git clone https://github.com/tamnd/riemann ../../../riemann
python prepare.py --lean ../../../riemann-lean --atlas ../../../riemann-rev --steps ../../../riemann
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint build
```

With `--answers model` no model is called: the saved answers are used, and any missing one is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. `greenprint explain` then adds the plain-language layers and the story; it has not been run for this page, which shows the blueprint's own text.
