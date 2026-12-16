# flt-regular's blueprint, checked against its Lean code

The page in the folder above shows flt-regular's own blueprint, written by its authors. This folder checks that blueprint against the Lean code it describes: the code at commit `8c3c5a9`, the last one that still had the blueprint, with Mathlib at the version its `lake-manifest.json` pins.

```sh
git clone https://github.com/leanprover-community/flt-regular ../../../../flt-regular
git -C ../../../../flt-regular checkout 8c3c5a908a632759f3a72f76f5e5ec1249e3db0d
# Mathlib's source at the pinned version (no build needed), as `lake` would put it:
mkdir -p ../../../../flt-regular/.lake/packages/mathlib && cd ../../../../flt-regular/.lake/packages/mathlib \
  && git init -q && git fetch -q --depth 1 https://github.com/leanprover-community/mathlib4 dbb8420388ea9f85c0469a3f77d7180ba624e50a \
  && git checkout -q FETCH_HEAD && cd -
greenprint skeleton ../../../../flt-regular --from-blueprint ../../../tests/fixtures/flt-regular/blueprint/src/web.tex \
  --repo-url https://github.com/leanprover-community/flt-regular --commit 8c3c5a908a632759f3a72f76f5e5ec1249e3db0d
greenprint blueprint skeleton.json --analyse-only                       # no model
greenprint blueprint skeleton.json --answers model --store blueprint/blueprint-store.json -o blueprint/src
```

The full output is in `analysis.txt`. In short, for the blueprint's 45 results:

- **Lean names.** The blueprint gives 36 of them Lean names. 29 were found, 17 of those in Mathlib. 7 were not found anywhere, and 5 of these are Lean 3 names left over from before the port (`ideal.exists_eq_pow_of_mul_eq_pow`, `is_primitive_root.zeta_pow_sub_eq_unit_zeta_sub_one`, ...). The Lean 4 version of the first is `exists_eq_pow_of_mul_eq_pow` in Mathlib.
- **Claims against the code.** There are 15 differences. 7 results are marked `\leanok` but their Lean name is not in the code. Another 8 are marked `\leanok` with no Lean name at all, so nothing links them to the code. No declaration that the blueprint names contains `sorry`.
- **Dependencies.** 18 `\uses` are not seen in the Lean text of the declaration. That is weaker than it sounds: the declaration may reach the result through a lemma that the blueprint doesn't list. In the other direction, 4 dependencies appear in the code but not in the blueprint.
- **Statements.** A model compared each of the 29 informal statements with its Lean statement: 23 match and 6 mismatch. Five of the six omit a hypothesis that the Lean statement has, and the checker gives a counterexample for three of them. *Case II* (`caseII`) omits xyz ≠ 0 and gcd = 1, so (0, 1, 1) is a solution as written. *Kummer's lemma* omits p ≠ 2. *Coprime ideals in case I* (`lem:flt_ideals_coprime`) omits the equation and p ∤ xyz. The other two omissions are separability (`lem:lin_indep_iff_disc_ne_zero`) and an odd prime degree (`lem:Hilbert92`). In the sixth (`lem:discr_of_cyclo`), the blueprint claims a second discriminant that the linked declaration doesn't state.

These are a model's verdicts and nobody has reviewed them. They are leads for the authors, not established errors. The verdicts are in `model/answers/check-*.json` and in `blueprint/blueprint-store.json`.

## The page with the check

`blueprint/src` holds the checked blueprint. It is the authors' text with three changes:
- `\leanok` is set from the code, not from the original claims;
- each result carries the check's verdict in its "Written from" note;
- the blueprint's own macros are kept.

To build the flt-regular page from it, keeping the existing explanations, run this from `examples/flt-regular`:

```sh
sed -i 's|^entry = .*|entry = "check/blueprint/src/web.tex"|' greenprint.toml
greenprint check            # 29 of 45 formalised: 17 in Mathlib, 12 in flt-regular
greenprint explain          # 0 model calls: the explanations still match the text
greenprint build
```
