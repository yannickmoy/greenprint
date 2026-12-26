# The example pages

Each folder in [`examples/`](../examples/) is a complete greenprint project — `greenprint.toml`, the explanations file, the built page — and each is [published](https://yannickmoy.github.io/greenprint/). Together they cover the three ways greenprint can get at a proof.

## From a blueprint its authors wrote

**[flt-regular](https://yannickmoy.github.io/greenprint/examples/flt-regular/)** — [Fermat's Last Theorem for regular primes](https://github.com/leanprover-community/flt-regular), with explanations written and checked by hand, and eight hand-drawn figures. Run `greenprint build` in the folder to rebuild it.

Its `entry` can point either at the LaTeX sources or at the [published blueprint](https://leanprover-community.github.io/flt-regular/blueprint/). The explanations are keyed by the blueprint's labels, so they work with both.

`examples/flt-regular/check/` runs the other direction: it checks that blueprint against its Lean code. Of 45 results, 7 name declarations that no longer exist (mostly Lean 3 names left from the port), 15 `\leanok` claims aren't backed by the code, and 6 of 29 statements don't match their Lean statement — several omitting a hypothesis the Lean has.

## From Lean code with no blueprint at all

**[Riemann Hypothesis](https://yannickmoy.github.io/greenprint/examples/riemann-hypothesis/)** — the proof announced on 20 November 2026. 107 results in 14 chapters, every statement checked against its Lean statement. Its README says how it was built and from which sources.

**[Navier–Stokes](https://yannickmoy.github.io/greenprint/examples/navier-stokes/)** — OpenAI's proof of finite-time blow-up for the forced equations ([openai/NavierStokesAndEuler](https://github.com/openai/NavierStokesAndEuler)), which ships a paper but no blueprint. The dominator tree picked 54 results in 6 chapters out of the 18,000 declarations below the two main theorems.

**[ec-dlog-sqrt12](https://yannickmoy.github.io/greenprint/examples/ec-dlog-sqrt12/)** — the two elliptic-curve discrete logarithm developments of [kzoacn/math](https://github.com/kzoacn/math), which its table lists side by side. 74 results in 9 chapters, from both Lean trees at one tag.

This one is greenprint used to pin down scope, and it needs both halves to do it. `ec-dlog-lean` proves the algorithm correct and subexponential, with no hypotheses left over — but its constant $c$ is existential, so the theorem never says which $c$. `ec-dlog-sqrt12` derives $c=\sqrt{12}$, but every statement in it is an implication whose premises the Lean never discharges. So neither tree, nor the two together, gives a checked $L_q[1/2,\sqrt{12}]$ bound. All 74 statements match their Lean declarations, and the story's last two steps exist so that a header reading "74 of 74 formalised" cannot be mistaken for that bound. It also carries the mathematics the algorithm rests on — the elliptic nets of Stange (2011), Section 3 of the paper — which needs roots of its own, because nothing above it in the dependency graph refers to it.

**[lean-openssl](https://yannickmoy.github.io/greenprint/examples/lean-openssl/)** — Axiom Math and the OpenSSL Foundation's Lean 4 model of the OpenSSL TLS 1.3 client ([AxiomMath/lean-openssl](https://github.com/AxiomMath/lean-openssl)), released beside their December 2026 announcement of a formal proof of its correctness. 48 milestones in 8 chapters, out of 4,986 declarations.

Not mathematics, so it sets its own `[explain] purpose`. Its job is the gap between an announcement and an artifact: the repository defines what a correct client is, and the proof that OpenSSL's WebAssembly meets that definition is not in it. The one program carrying the correctness stamp is the model compared with itself, its obligation discharged by the identity function. What the model does give a reader is 260 marked departures from the RFCs — the places where reading the standard predicts the wrong behaviour.

**[bsd-rank](https://yannickmoy.github.io/greenprint/examples/bsd-rank/)** — OpenAI's December 2026 Birch and Swinnerton-Dyer formalisation ([openai/math](https://github.com/openai/math)), independently rechecked by [Andrew Sutherland](https://math.mit.edu/~drew/openai-bsd/). 44 results in 5 chapters.

The page exists for one distinction: over $\mathbb{Q}$ only the *rank* half is proved, while the full formula, leading coefficient included, is proved over function fields instead. It is also the example where following the dependency graph fails — the 28,700 declarations under the main theorem are machine-generated, almost undocumented and named `Join.C04.Company`, so the blueprint is rooted at the statements instead, out of eleven named files rather than a directory.

**[abc](https://yannickmoy.github.io/greenprint/examples/abc/)** — OpenAI's December 2026 abc formalisation ([openai/math](https://github.com/openai/math)), independently replayed by [Andrew Sutherland](https://math.mit.edu/~drew/abc/). 58 results in 6 chapters.

The counterpart to `bsd-rank`: there the dependency graph was unusable and the blueprint had to stop at the statements, here it works, so this one follows the argument down into the machinery. The page is built around two things the headline hides — that the explicit constant is a tower of exponentials nobody will compute with, though the *least* multiplier is pinned down exactly and its digits are computable; and that abc is a corollary of a general height inequality, proved over every number field, not a standalone argument about integers.

## From a blueprint in a format greenprint can't read

**[prime-gaps](https://yannickmoy.github.io/greenprint/examples/prime-gaps/)** — Axiom Math's blueprint of their proof that prime gaps of at most 246 occur infinitely often, conditional on Bombieri–Vinogradov. Their page is their own design, with every formula already typeset by KaTeX and no TeX left in it, so `greenprint/katex2tex.py` reconstructs the LaTeX from the HTML.

255 entries kept as the authors wrote them. Of the 155 statements with Lean declarations, 135 match; the other 20 are flagged on their cards.

## Test fixtures

`tests/fixtures/` holds the flt-regular blueprint in both forms: its LaTeX sources (`flt-regular`, from that project, Apache 2.0, at the last commit before the blueprint folder was removed) and the website leanblueprint builds from them (`flt-regular-site`). A test checks that both give the same results, dependencies, Lean names and formalisation status.
