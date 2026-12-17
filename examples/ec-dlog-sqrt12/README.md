# Two releases, one claimed $L_q[1/2,\sqrt{12}]$ bound

`kzoacn/math` lists two elliptic-curve discrete logarithm results side by side in its table, each with a paper and a proof guide. This blueprint covers both, because neither on its own supports the headline. Both trees are present at the tag [`ec-dlog-sqrt12-v1`](https://github.com/kzoacn/math/releases/tag/ec-dlog-sqrt12-v1), so one checkout builds the page.

| In the table | Tree | What it establishes |
|---|---|---|
| Elliptic curves · machine-checked search | `lean/ec-dlog-lean` | the algorithm is correct and runs in $L_q[1/2,c]$ — **for an unnamed $c$** |
| Elliptic curves · single-tape algorithm | `lean/ec-dlog-sqrt12` | $c=\sqrt{12}$ — **from premises it never proves** |

Neither release has a blueprint, so this one was built from the Lean code. The page is `index.html`.

**Read the scope before the mathematics.** The correctness of the algorithm is established with an unspecified constant, and the constant is derived from assumptions that are not established. No result in either tree proves an $L_q[1/2,\sqrt{12}]$ bound. The repository says this itself: its table notes that the Lean theorem leaves $c>0$ unspecified and that the $\sqrt{12}$ bound awaits full formal verification. Both releases state that the work is primarily AI-generated and awaits human review, and `ec-dlog-lean-v1` adds that no part of it has been both checked and understood by a human as of that version.

## What the search tree establishes

This half is finished work, with no hypotheses left over. `ECSolve.single_tape` is the statement in full: there are a constant $c>0$, a `TM0` machine $M$ and a clock $t$ such that

- $\log t(q)/\sqrt{\log q\,\log\log q}\to c$, and $t(q)\le\exp((c+\varepsilon)\sqrt{\log q\,\log\log q})$ eventually, for every $\varepsilon>0$;
- $t(q)/q^{\varepsilon}\to 0$ for every $\varepsilon>0$, so the clock is subexponential;
- for **every** `CurveInput` there is a $z$ that is `none` exactly when no $n$ has $n\cdot P=Q$, and `some n` exactly when $n$ is least with $n\cdot P=Q$, with $M$ halting on the input word with `output z` within $t(q)$ steps.

Two things are worth reading off it. The quantifiers run the right way: $M$ and $t$ are chosen *before* the field and the curve, so one finite transition table serves them all, with no advice depending on $q$. And the input word contains the prime, the modulus, the five Weierstrass coefficients and the two points — no group order, no factorisation of one, no oracle.

What it does not fix is $c$. The constant comes out of the complexity compiler and appears only existentially, so the theorem says *some* positive constant works, not which. For a cryptographic claim that distinction is the whole of it.

`order_and_logarithm` adds the exact order of $P$ at the same rate, and `all_finite_fields` transports the result from presented fields to every finite field — with the caveat the source states, that producing the presentation is not priced.

## What the $\sqrt{12}$ tree establishes

Every result there is an implication whose hypotheses the Lean never discharges:

- **The tape lemmas** (`LocalTape.lean`): a run confined to a window of addresses and ending where it started is unaffected by the tape outside that window. **Assumed:** that the algorithm's run stays inside such a window.
- **The rate calculation** (`RateSqrtTwelve.lean`): *if* a run's stage costs obey the `Schedule` record, *then* a clock dominating its step count has normalised logarithm tending to exactly $\sqrt{12}$. **Assumed:** the `Schedule`, for any particular machine.
- **The interface** (`AgainstV1.lean`): the clock satisfies the published `rate` predicate and the halting predicate matches the published one — agreements of definitions, by `exact_clock` and `Iff.rfl`. As its docstring says, neither correctness nor running time of a concrete solver follows from a definitional equality.

So the chain "algorithm → stage costs → exponent $\sqrt{12}$" has its middle link formalised and its first link in prose.

The page header reads "56 of 56 formalised in Lean". That counts declarations, all of which compile with no `sorry` and no extra axiom. It does not mean the $\sqrt{12}$ bound is formalised.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). greenprint read both trees, followed the uses from the eight top-level results, and kept 56 milestones from the dominator tree. The 30 declarations this example carried when it covered the $\sqrt{12}$ tree alone are pinned in `KEPT`, so widening the roots cannot drop one and silently discard the explanation written for it. Two names collide across the trees, so `IDS` spells out the ids rather than letting them be numbered — otherwise `LocalTape.run` would move to `run-2` and hand its explanation to the solver's `run`.

2. **Prose.** Each statement and proof sketch was written from the Lean text. No `sorry`, `admit`, `native_decide` or `axiom` appears in any of the 56.

3. **Back-check.** Separate model instances compared each informal statement with its Lean declaration. Of the 26 new ones, 22 matched; four reached past their declaration and were corrected: `CurveInput` attributed to the record facts belonging to `Presentation`, and a remark about input-tape cells taken from a different module's docstring; `solve` credited the cutoff to a body that does not mention it; `io` said the rest of the machine's memory went unmentioned, where the Lean fixes it to be empty; and `time` asserted an identification of `scalePower` with $\sqrt{\log q\log\log q}$ that the declaration does not unfold. **All 56 now match.**

4. **Plain language.** `greenprint explain` wrote the reader-facing layers: a plain title and summary for each of the 56 results, a story in 8 illustrated steps, and a 35-term glossary. All of it lives in `explanations.json`, which is the file to edit.

   The story's last two steps carry the weight. Step 7 puts the two releases beside each other and says that neither, nor the two combined, gives a checked $L_q[1/2,\sqrt{12}]$ bound. Step 8 separates what is unconditional — the algorithm and its $L_q[1/2,c]$ bound — from everything concerning $\sqrt{12}$, which is an implication from premises supplied by prose.

## Running it again

```sh
git clone https://github.com/kzoacn/math ../../../math
git -C ../../../math checkout 90fe9f2b74a83b6138af0063688356711ea81b78   # tag ec-dlog-sqrt12-v1
python prepare.py --repo ../../../math
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint explain --answers model
greenprint build
```

With `--answers model` no model is called: the saved answers are used and any missing one is written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh. `greenprint blueprint skeleton.json --analyse-only` runs the Lean side alone, with no model at all.
