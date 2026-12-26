# Making a blueprint, and checking one

## When a project has no blueprint

Some large formalisations ship without one. `greenprint blueprint` writes it, in leanblueprint's LaTeX, so the rest of greenprint — and leanblueprint itself — can use it.

The rule: **the structure comes from the Lean code, only the prose comes from a model.**

```sh
greenprint skeleton LEAN_DIR --main NAME -o skeleton.json
greenprint blueprint skeleton.json -o blueprint/src
greenprint init blueprint/src/web.tex
greenprint check && greenprint explain && greenprint build
```

### The skeleton

A *skeleton* is a JSON file listing the results that deserve a node, each tied to a Lean declaration by file and line. It also records the chapters, the known dependencies, and any text people have written about the proof.

Each text fragment carries its source, licence and authority: `author`, `community`, `community-ai` for a write-up produced with an AI assistant, or `machine`.

The format is documented at the top of `greenprint/blueprint.py`. Usually a short script builds it from whatever maps of the proof already exist — see `examples/riemann-hypothesis/prepare.py`.

### Choosing nodes from the code

When nobody has mapped the proof, `greenprint skeleton` picks the nodes itself:

```sh
greenprint skeleton path/to/lean-project --main My.Main.theorem --size 60 \
    --repo-url https://github.com/owner/project --commit <sha> --licence Apache-2.0 -o skeleton.json
```

It reads every `.lean` file — no build needed, and `--folder` narrows the scan — resolves the names each declaration mentions, and keeps what lies below the main theorems.

The project can also be a GitHub URL, including one that points inside the repository:

```sh
greenprint skeleton https://github.com/openai/math/tree/main/lean --main OAI.NumberTheory.ABC.abc
```

The clone is blobless and sparse, so a corner of a huge monorepo costs what the corner costs, and the repository URL and commit are filled in from it. When the URL names a subfolder, declarations used from elsewhere in the repository will not be found; `--folder` reaches them. `--cache` says where to clone.

Then it computes the **dominator tree** of that graph. A declaration dominates another when every path from the main theorems to the second passes through the first, so declarations that dominate many others are the proof's milestones. It picks roughly `--size` of them.

It also:

- skips wrappers that only pass a result along;
- always keeps definitions appearing in the main statements, declarations citing the paper in their docstrings, and anything named with `--pin`;
- requires an undocumented declaration to have at least `--undocumented` declarations below it (default 400);
- routes edges between chosen nodes through the ones left out, dropping redundant proof edges;
- turns docstrings into author fragments, quoted only if `--licence` allows.

The chapters it proposes follow the largest milestones. Rename and regroup them in the JSON, add sources such as a paper (see `examples/navier-stokes/prepare.py`), then run `greenprint blueprint`.

### What `greenprint blueprint` does with it

**Reads the Lean source.** Finds each declaration at its line, works out its full name from the enclosing namespaces, separates statement from proof, and looks for `sorry`, `admit`, `native_decide` and `axiom`. Anything with one of those gets no `\leanok`.

**Checks dependencies against the code.** Every result a declaration mentions is found in its text, following Lean's name resolution — namespaces, `open`, `_root_.`, projections like `h.1`. A bare name only counts where Lean would resolve it, so `Gm` in one namespace isn't mistaken for an unrelated `X.Gm`. Dependencies the skeleton missed get added. Links the skeleton claims but the code doesn't show are kept as *related* results: mentioned to the writer, not drawn as uses. Dot notation (`L.Gm` for a variable `L`) can't be resolved without types, so a claimed link counts when the code shows `.Gm`.

**Asks a model for the prose.** An informal statement that must say exactly what the Lean says, and a proof sketch following the Lean proof. The Lean is authoritative: the writer is told to follow it where a text disagrees, and to list every disagreement. Texts are paraphrased, never copied.

**Back-checks every statement.** A second call, seeing only the Lean statement and the informal one, says whether they match. The verdict goes into the blueprint and onto the card.

**Writes the LaTeX** — `web.tex`, `content.tex`, one file per chapter — with `\lean`, `\leanok` and `\uses`, a chapter introduction each, and two macros greenprint reads back: `\provenance{...}` on each node, shown as "Written from", and `\blueprintnotice{...}` at the top of the page, saying the blueprint is machine-written.

## Checking an existing blueprint against its code

`greenprint skeleton --from-blueprint` takes the nodes from a blueprint that already exists, so `greenprint blueprint` can check it:

```sh
greenprint skeleton path/to/project --from-blueprint blueprint/src/web.tex -o skeleton.json
greenprint blueprint skeleton.json --analyse-only      # no model
greenprint blueprint skeleton.json                     # also checks every statement
```

Each `\lean{...}` name is looked up in the project and in the packages under `.lake/packages`, by reading their source. No build needed. The analysis reports:

- names that aren't in the code, such as Lean 3 names left over from a port;
- `\leanok` or `\mathlibok` claims the code doesn't support — a missing declaration, or `sorry` in its text;
- results the code proves that the blueprint doesn't mark;
- `\uses` the code doesn't show, and dependencies the code shows that the blueprint lacks.

Without `--analyse-only`, a model also gives a verdict on every informal statement. `examples/flt-regular/check/` does this for flt-regular's own blueprint.

## Blueprints in other formats

Some projects have a blueprint greenprint can't read directly: a web page of their own design, a PDF, a paper with a table of Lean names. A short script can still turn it into a skeleton, and these skeleton fields then keep as much of it as possible:

| Field | Effect |
|---|---|
| `"given"` — `{source, title, statement, proof}` | Kept as written. No model writes that node; it is still checked against its Lean declarations. Provenance says "kept as written" and gives the verdict. A chapter's `"intro"` works the same way. |
| `"also"` — `[{decl, file, line}]` | Several Lean declarations for one node. All linked in `\lean{...}`, all read, checked together. `"end"` gives the last line of a range, for links starting at a docstring. |
| `"mathlib": true` with a `"url"` | Marked `\mathlibok` and not read. |
| no declaration, given text only | An informal step. Gets `\nolean`, and the page shows "no Lean statement of its own" rather than "not yet formalised". |
| `"graph": "authors"` | Keeps the skeleton's dependencies even where the code doesn't show them. Differences are still reported. |

`notation` declarations are found too, under the names Lean gives them — `termτ_` for `notation "τ_"`.

`examples/prime-gaps/` does this for Axiom Math's blueprint of the bounded-gaps proof. Their page was typeset by KaTeX ahead of time with no TeX left in it, so `greenprint/katex2tex.py` rebuilds the LaTeX from KaTeX's HTML; a check renders the result again and compares it with the page. All 6,617 formulas match.

## Working without a model

`greenprint blueprint` and `greenprint explain` both take `--answers DIR`. Each prompt is written to `DIR/prompts/<key>.md` and its answer read from `DIR/answers/<key>.json`. A prompt with no answer yet is reported and skipped, so a run collects what's missing instead of failing. Answer them by hand, or with a model you drive yourself, and run the same command again.

The keys say what each prompt is for:

- `explain`: `lay-<id>`, `role-<id>`, `intro-<chapter>`, `story`, `figure-<n>`, `glossary-<n>`
- `blueprint`: `node-<id>`, `check-<id>`

Answer files win over stored text on every run, so editing one and re-running is how you correct a single item.

`greenprint blueprint --analyse-only` stops after the Lean checks and prints what it found. Answers are kept in `blueprint-store.json` next to the output; a rerun only asks for what's missing, and `--force` rewrites answers whose prompt changed. The back-check can be given to a different model from the writer.
