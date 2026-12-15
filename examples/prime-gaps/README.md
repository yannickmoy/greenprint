# Bounded gaps between primes: Axiom Math's blueprint, read by greenprint

Axiom Math has formalised in Lean the proof that infinitely many pairs of primes differ by at most 246, conditional on the Bombieri–Vinogradov theorem. The code is [PrimeGapsLib](https://github.com/AxiomMath/PrimeGapsLib) (Apache-2.0), and the authors wrote an [interactive blueprint](https://primegaps.axiommath.ai/paper/) for it. Their blueprint is a web page of their own design, not a leanblueprint or Verso site, so greenprint can't read it as it reads those. This folder turns it into a leanblueprint blueprint that keeps the authors' text as written, checks it against the Lean code, and builds the greenprint page (`index.html`).

## How it was made

1. **Reading the page** (`prepare.py` → `skeleton.json`).
   - **The formulas.** The page is pandoc output in which KaTeX has already typeset every formula to HTML, and none of the TeX source survives. `greenprint/katex2tex.py` rebuilds the LaTeX from KaTeX's boxes: scripts and fractions from their vertical offsets, operators with limits, accents, roots, arrays, cases, `\text`, fonts, and Unicode symbols.
   - **Checking the formulas.** `check_math.py` renders each rebuilt formula again with KaTeX and compares it with the page. All 6,617 formulas come out the same.
   - **The entries.** Each of the 255 entries becomes a node, with its number, title, statement, proof, "Uses" lists and links to Lean declarations. Their text is kept as written ("given" text), so no model writes any of it.
   - **Lean declarations.** An entry with several declarations keeps them all. The three that live in Mathlib are marked as such.
   - **The main theorem.** Axiom's page links no declaration to it, so its three Lean versions are taken from `PrimeGaps/Bounded246.lean`, which the repository's `formalization.yaml` names as its main results. This is the only link added by hand.
   - **The other 97 entries** have no Lean declaration on Axiom's page. They are shown as "no Lean statement of their own": steps that the formalisation does not state separately.
   - **Chapters.** The chapters are the blueprint's sections, and their prose becomes the chapter introductions. The introduction and overview become the preface. The 50-tuple chapter has no prose of its own, so it got a three-sentence introduction from the model (`model/answers/chapter-sec-tuple.json`).
   - **Dependencies.** The graph is the authors' (`"graph": "authors"`). greenprint found every one of the 190 linked declarations in the code at commit `1faa7b1`. It reports 90 dependencies that the Lean code shows and the authors' lists don't, and 358 the other way round. Such differences are normal between a blueprint and its code; the graph keeps the authors' edges.
2. **Back-check.** Separate model instances compared each of the 155 statements that have Lean declarations with those declarations. They saw only the statements, the Lean repository and the authors' other definitions. The result: **135 match, 19 mismatch, 1 unclear.** Each verdict and its note are shown on the card concerned ("Written from: …"). The verdicts are a model's reading and have not been reviewed by a person; they are leads to check, not established errors. Most are differences of scope between an entry and the declarations linked to it:

   | Entry | What the check found |
   |---|---|
   | Theorem 1 (Bombieri–Vinogradov) | The Lean theorem takes Bombieri–Vinogradov as a hypothesis; the entry states it outright, while its proof calls it an external input. |
   | Definitions 3.29, 5.3, 5.4 | The linked declarations cover a different scope: an extra predicate belonging to another entry, or only the ε = 0 case of a family. |
   | Lemma 4.19, Lemma 7.1, Sublemma 6.15, Lemma 9.2 | The entry claims a little more than its declarations state: the residue class of n, that a maximum is attained, absolute convergence, a "consequently" step. |
   | Lemma 6.1, Sublemma 9.4 | The Lean statement has a hypothesis the entry lacks: d·e squarefree, or the cross-coprimality (dᵢ, eⱼ) = 1. The checker notes that Sublemma 9.4 is false without the latter. |
   | Lemmas 8.22, 8.25 | The entry says the constant depends only on k, ϑ, δ; in Lean it may also depend on F and H. |
   | Lemma 8.23 | The first sum has ∏ φ(uᵢ) where Lean, and the entry's own proof, have 1/∏ φ(uᵢ). This is on Axiom's page as written, not an error in reading it back. |
   | Lemmas 8.8, 9.15, 9.16; Sublemmas 6.4, 6.5, 9.7 | The Lean declaration proves a variant: other hypotheses, an identity summed rather than termwise, a more general statement, or only one half of a bijection. |
   | Notation 8.3 | Unclear: the linked declaration is one instance of the notation rather than the notation itself. |

The answers are in `model/answers`: 155 check verdicts and one chapter introduction. The prompts that produced them are written again by the commands below.

## Running it again

```sh
wget --mirror --no-parent --page-requisites -P primegaps https://primegaps.axiommath.ai/paper/
git clone https://github.com/AxiomMath/PrimeGapsLib ../../../PrimeGapsLib
git -C ../../../PrimeGapsLib checkout 1faa7b14e82ddebc2772dfb9153922f01b106477
pip install lxml                   # for prepare.py
python prepare.py --page primegaps/primegaps.axiommath.ai/paper/index.html --lean ../../../PrimeGapsLib
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint build
```

`npm install katex && python check_math.py primegaps/primegaps.axiommath.ai/paper/index.html` repeats the formula check.

`greenprint explain` would add the plain-language layers and the story. It has not been run for this page, which shows the blueprint's own text.
