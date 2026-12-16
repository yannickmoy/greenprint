# The Lean checks behind an $L_q[1/2,\sqrt{12}]$ claim

The release [ec-dlog-sqrt12-v1](https://github.com/kzoacn/math/releases/tag/ec-dlog-sqrt12-v1) of `kzoacn/math` is a preprint by Kaiyi Zhang, with Lean supplements, claiming that elliptic curve discrete logarithms can be found in $L_q[1/2,\sqrt{12}]$ time on a single-tape Turing machine. It has no blueprint, so this one was built from the Lean code with `greenprint skeleton` and `greenprint blueprint`, and the page is `index.html`.

**Read the scope before the mathematics.** These modules do *not* prove the headline bound. The project says so itself: its README states that the checked implications do not establish the $\sqrt{12}$ result, and its proof guide points at the three places where the formal checks stop. What the modules do is check two implications used in Section 10 of the paper and compare two definitions with the earlier release (`ec-dlog-lean-v1`, Theorem 1.1), whose own time constant is unspecified. The release also states that the work is primarily AI-generated and awaits human review. Nobody — not the author, not greenprint — has published a human review of the mathematics, and this blueprint is not one.

## What the Lean actually establishes

Every result here is an implication with hypotheses the Lean never discharges:

- **The tape lemmas** (`LocalTape.lean`) prove that a Turing machine run confined to a window of addresses, and ending where it started, is unaffected by the tape outside that window — in its states, its head movements, its step count and its halting. **Assumed:** that the algorithm's own run stays inside such a window. That is the "bound on the addresses visited" the project's README asks for.
- **The rate calculation** (`RateSqrtTwelve.lean`) proves that *if* a run's stage costs obey the `Schedule` record — five size and operation bounds plus a scan inequality — *then* a clock dominating its step count has normalised logarithm tending to exactly $\sqrt{12}$. **Assumed:** the `Schedule` itself, for any particular machine.
- **The interface** (`AgainstV1.lean`) proves that the clock satisfies the published `rate` predicate and that the halting predicate matches the published one. Both are agreements of definitions, by `exact_clock` and by `Iff.rfl`. As the module's docstring says, neither the correctness nor the running time of a concrete solver follows from a definitional equality.

So the chain "algorithm → stage costs → exponent $\sqrt{12}$" has its middle link formalised and its first link in prose. The page's header reads "30 of 30 formalised in Lean", which counts the 30 declarations of these modules, every one of which compiles with no `sorry` and no extra axiom. It does not mean the $\sqrt{12}$ bound is formalised.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). greenprint read the Lean sources, followed the uses from the four top-level results, found 103 declarations below them, and kept 30 milestones from the dominator tree. The chapters were named by hand after the modules. The two sources are the module docstrings (MIT) and the project's proof guide and READMEs (CC BY 4.0, © Kaiyi Zhang), both quotable with attribution.
2. **Prose.** Each statement and proof sketch was written from the Lean text. No `sorry`, `admit`, `native_decide` or `axiom` appears in any of the 30.
3. **Back-check.** Separate model instances compared each of the 30 informal statements with its Lean statement, seeing only those two and the repository. The first pass returned 28 match and flagged 2 places where the prose claimed slightly more than the Lean: `local_run` was described as giving per-step agreement, which is a separate lemma of the module, and `Frame` was described as requiring a relation between its configurations, which the definition does not. Both were corrected and rechecked. **All 30 now match.**

The answers are in `model/answers/`; the prompts are written again by the commands below.

## Running it again

```sh
git clone https://github.com/kzoacn/math ../../../math
git -C ../../../math checkout 90fe9f2b74a83b6138af0063688356711ea81b78   # tag ec-dlog-sqrt12-v1
python prepare.py --repo ../../../math
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint explain
greenprint build
```

With `--answers model` no model is called: the saved answers are used and any missing one is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. `greenprint blueprint skeleton.json --analyse-only` runs the Lean side alone, with no model at all.

4. **Plain language.** `greenprint explain` wrote the layers a non-specialist reads, using Claude Code (claude-opus-5): a one-line title and a plain summary for each of the 30 results, what each result is there for, a story of the whole project in 8 illustrated steps, and a 35-term glossary. They are in `explanations.json`, which is the file to edit to change the wording - edited text is never overwritten on a later run.

   The story's last step is the one that matters here. The page header reads "30 of 30 formalised in Lean", which is true of the statements and easy to misread, so that step says in plain words that every one of them is conditional, that neither assumption is proved in the code, and that the project's own README says the checked implications do not establish the bound. `greenprint explain` is given the blueprint's notice for exactly this reason: the formalisation count it is shown cannot see hypotheses that the Lean leaves undischarged.
