# greenprint

**Layered, plain-language guides to Lean blueprints, for readers who are green in the field.**

A blueprint, made with [leanblueprint](https://github.com/PatrickMassot/leanblueprint) or [Verso Blueprint](https://github.com/leanprover/verso-blueprint), explains a formalisation to mathematicians. greenprint starts from a blueprint, usually just its web address, and produces one interactive page for everyone else:

- **The story:** 5–9 short steps that explain the whole proof in plain words, each with a small illustration (a worked example, or the mechanism drawn out).
- **The map:** the blueprint's dependency graph. Hovering over a result lights up what it relies on and what relies on it, and a chapter focus helps with large blueprints.
- **Chapters**, in reading order. Each result opens layer by layer: *in plain words*, then *why it's here*, then *how the proof goes*, then *the mathematician's version* (the blueprint's own statement and proof, rendered with KaTeX), and finally its Lean name, linked to the source line.
- **A glossary.** Technical words in the text are dotted, and hovering or tapping one shows its definition.

The plain-language layers are drafted by a language model (Claude or Codex), **bottom-up through the dependency graph**, so each explanation can build on the summaries of what it uses. They're saved in a JSON file you can edit by hand. Anything a person has edited is never overwritten.

**See it:** [example pages](https://yannickmoy.github.io/greenprint/), made from the folders in [`examples/`](examples/).

## Install

Requirements: Python 3.9 or later, and [Graphviz](https://graphviz.org) (the `dot` command, used to lay out the map).

```sh
pip install "greenprint[llm] @ git+https://github.com/<you>/greenprint"   # or: pip install -e '.[llm]' from a checkout
```

If an editable install (`pip install -e .`) fails with *"build backend is missing the 'build_editable' hook"*, pip is using an old setuptools, typically the system one on Debian or Ubuntu. Any of these fixes it:

```sh
pip install '.[llm]'                                   # a normal, non-editable install works with any setuptools
python3 -m venv .venv && . .venv/bin/activate && pip install -U pip setuptools && pip install -e '.[llm]'
pip install --user -U setuptools                       # then retry the editable install
```

The `[llm]` extra installs both API clients. Use `[claude]` or `[openai]` for just one, or no extra at all if you'll only use the Claude Code or Codex command-line tools.

## Use

Point greenprint at a blueprint. The simplest way is the address of a published one:

```sh
mkdir flt-guide && cd flt-guide
greenprint init https://leanprover-community.github.io/flt-regular/blueprint/
greenprint check              # what it found: results, dependencies, chapters, Lean names, problems
greenprint backends           # which models it can reach here, and which one it will use
greenprint --version          # (or -v) which version of greenprint is installed
greenprint explain            # drafts the layers; shows an estimate and asks first
greenprint build              # writes greenprint/index.html
```

## What greenprint reads

A blueprint exists in two forms: its **sources** in the project's repository, and the **website** built from them. greenprint accepts either.

| `entry` (in `greenprint.toml`, or the argument of `greenprint init`) | What it is |
|---|---|
| `https://…/blueprint/`, or a folder holding the same files | A published **leanblueprint** site: the page with the table of contents, chapter pages such as `sect0001.html` or `chap-loops.html`, and `dep_graph_document.html`. |
| `https://…/`, or a folder | A published **Verso Blueprint** site: its root, which contains `-verso-data/blueprint-manifest.json`. |
| `blueprint/src/web.tex` | The **LaTeX sources** of a leanblueprint project, inside its repository. |

greenprint tells the formats apart by itself. The LaTeX sources and the website are easily confused, because they're named alike:

- `blueprint/src/web.tex` is a file in the project's **repository**. It is the LaTeX that `leanblueprint web` (through plasTeX) compiles into the website, which the project's CI then publishes, typically under `https://<owner>.github.io/<project>/blueprint/`. You won't find `web.tex` on the website itself: the address `…/Sphere-Packing-Lean/blueprint/index.html`, for example, is the generated HTML. That is exactly what greenprint reads when you give it that address.
- Point at the blueprint's own page, not the project's home page. Many projects have a home page at `https://<owner>.github.io/<project>/` with a "Blueprint" button. If you give greenprint the home page, it says so and asks for the blueprint's address.

**Which input to use.** A published site is the easiest: there's nothing to clone, and it's the blueprint exactly as its authors published it, dependency graph included. The LaTeX sources add a little: full bibliography entries for `\cite` (a site shows only the short key) and the repair of a few `\uses{}` typos. Either way, linking Lean names to their exact source lines needs a local checkout of the project (`repo_dir`); see "Links to the Lean code". Without one, greenprint uses the links the published blueprint gives, when there are any.

**About Verso Blueprint sites.** greenprint reads the data files that Verso Blueprint publishes with every site: the manifest of nodes, dependencies and Lean declarations, and the HTML of each statement and proof. Verso Blueprint documents these files as private to each build, so greenprint checks their schema version. It reads versions 11 (sites built from late October to November 2026, such as [verso-flt](https://leanprover.github.io/verso-blueprint/reference-blueprints/v4.35.0/verso-flt/)) and 31 (such as [verso-sphere-packing](https://ejgallego.github.io/verso-sphere-packing/)), and `greenprint check` says when a site uses a version it hasn't seen. A dependency that Verso itself could not resolve (drawn as an unknown reference on the site's own graph) is reported as a problem in the blueprint. From a Verso site, greenprint also takes each result's formalisation status: the site's captured assessment of the statement, implementation and proof, falling back to the recorded proof status of its Lean declarations when no assessment was captured (see [Formalisation status](#formalisation-status)). It also takes the links Verso gives to the declarations' source, and the chapter titles from the site's contents list. Labels are shown as their authors wrote them (Lean's `«…»` quoting is removed), a dependency on a Lean declaration rather than on another result is listed as such instead of being reported as a problem, and results stated in Lean only (Verso's "bodyless" nodes) appear with a note that the blueprint gives no written statement.

Everything taken from a website is cleaned before it goes on the page: scripts, event handlers, styles, images, embedded frames and outside resources are removed, and only plain text formatting, maths and links remain.

## A blueprint for a Lean project that has none

Some large formalisations come without a blueprint. `greenprint blueprint` writes one, in leanblueprint's LaTeX, so that the rest of greenprint (and leanblueprint itself) can use it. Its rule is that the structure comes from the Lean code and only the prose comes from a model:

```sh
greenprint skeleton LEAN_DIR --main NAME -o skeleton.json  # or write the skeleton yourself
greenprint blueprint skeleton.json -o blueprint/src     # Lean analysis, model calls, LaTeX
greenprint init blueprint/src/web.tex                   # then as usual
greenprint check && greenprint explain && greenprint build
```

The input is a *skeleton*, a JSON file that says which results deserve a node (each tied to a Lean declaration by file and line), how they group into chapters, which dependencies are known, and fragments of text that people have written about the proof, each with its source, licence and authority (`author`, `community`, `community-ai` for a write-up produced with an AI assistant, or `machine`). The format is described at the top of `greenprint/blueprint.py`; a skeleton is usually made by a short script from whatever maps of the proof exist (see `examples/riemann-hypothesis/prepare.py`).

When nobody has mapped the proof, `greenprint skeleton` chooses the nodes from the code alone:

```sh
greenprint skeleton path/to/lean-project --main My.Main.theorem --size 60 \
    --repo-url https://github.com/owner/project --commit <sha> --licence Apache-2.0 -o skeleton.json
```

It reads every `.lean` file (no build needed; `--folder` limits the scan), resolves the names each declaration mentions, and keeps what lies below the main theorems. It then computes the *dominator tree* of that dependency graph: a declaration dominates another when every path from the main theorems to the second goes through the first, so the declarations that dominate many others are the milestones of the proof. It picks about `--size` of them. It skips wrappers that only pass a result along, and it always keeps the definitions that appear in the main statements, the declarations that cite the paper in their docstrings, and anything given with `--pin`. An undocumented declaration needs at least `--undocumented` declarations below it (default 400) before it is picked. Edges go between chosen nodes through the declarations left out, with redundant proof edges removed, and the docstrings become author fragments, quoted only when `--licence` says they may be. The chapters it proposes follow the largest milestones; rename and regroup them in the JSON, add sources such as a paper (see `examples/navier-stokes/prepare.py`), then run `greenprint blueprint`.

What greenprint does with it:

- **Reads the Lean source** (no build needed): finds each declaration at its line, works out its full name from the enclosing namespaces, separates its statement from its proof, and looks for `sorry`, `admit`, `native_decide` and `axiom`. A declaration with any of these gets no `\leanok`.
- **Checks the dependencies against the code.** Every result a declaration mentions is found in its text, following Lean's name resolution (namespaces, `open`, `_root_.`, projections such as `h.1`); a bare name only counts where Lean would resolve it, so `Gm` in one namespace is not taken for an unrelated `X.Gm`. Dependencies the skeleton missed are added. Links the skeleton claims but the code does not show are kept as *related* results, mentioned to the writer but not drawn as uses. Dot notation (`L.Gm` for a variable `L`) cannot be resolved without types, so a claimed link is confirmed when the code shows `.Gm`.
- **Asks a model for the prose** of each node: an informal statement that must say exactly what the Lean statement says, and a proof sketch that follows the Lean proof, from the Lean text and the fragments about it. The Lean is authoritative: the writer is told to follow it where a text disagrees, and to list each disagreement. Texts are paraphrased, never copied.
- **Back-checks every statement.** A second call, which sees only the Lean statement and the informal one, says whether they match. The verdict goes into the blueprint.
- **Writes leanblueprint LaTeX** (`web.tex`, `content.tex`, one file per chapter), with `\lean`, `\leanok` and `\uses`, an introduction for each chapter, and two macros greenprint reads: `\provenance{...}` on each node (the sources its text came from, the back-check verdict, and any verification evidence the skeleton records), shown on its card as "Written from", and `\blueprintnotice{...}`, shown at the top of the page, which says that the blueprint is machine-written.

### Checking an existing blueprint against its code

`greenprint skeleton --from-blueprint` takes the nodes from an existing blueprint (leanblueprint LaTeX, a published leanblueprint site or a Verso site), so that `greenprint blueprint` can check it against the code:

```sh
greenprint skeleton path/to/project --from-blueprint blueprint/src/web.tex -o skeleton.json
greenprint blueprint skeleton.json --analyse-only      # no model
greenprint blueprint skeleton.json                     # also checks every statement with a model
```

Each `\lean{...}` name is looked up in the project and in the packages under `.lake/packages`, by reading their source; no build is needed. The analysis then reports:
- names that are not in the code, such as Lean 3 names left over from a port;
- `\leanok` or `\mathlibok` claims that the code does not support: a missing declaration, or `sorry` in its text;
- results the code proves that the blueprint does not mark;
- `\uses` that the code does not show, and dependencies the code shows that the blueprint lacks.

Without `--analyse-only`, a model also gives a verdict on every informal statement against its Lean statement. `examples/flt-regular/check/` does this for flt-regular's blueprint.

### When the proof already has a blueprint in another format

Some projects come with a blueprint that greenprint can't read directly: a web page of their own, a PDF, a paper with a table of Lean names. A short script can still turn it into a skeleton, and greenprint then uses as much of it as possible:

- **`"given"` text on a node** (`{"source", "title", "statement", "proof"}`) is kept as written: no model writes that node, and it is still checked against its Lean declarations. Its provenance says "kept as written" and gives the check's verdict. A chapter's `"intro"` is kept the same way.
- **Several Lean declarations per node** (`"also": [{"decl", "file", "line"}]`) are all linked in `\lean{...}`, all read, and checked together. `"end"` gives the last line of a source range, for links that start at a docstring.
- **Declarations in Mathlib** (`"mathlib": true`, with a `"url"` to its documentation) are marked `\mathlibok` and not read.
- **A node with no Lean declaration** (given text only) is an informal step. It gets greenprint's `\nolean`, and the page shows it as "no Lean statement of its own" instead of "not yet formalised".
- **`"graph": "authors"`** keeps the skeleton's dependencies even where the code does not show them. The differences are still reported.
- `notation` declarations are found too, under the names Lean gives them (`termτ_` for `notation "τ_"`).

`examples/prime-gaps/` does this for Axiom Math's blueprint of the bounded-gaps-between-primes proof. That page was typeset by KaTeX ahead of time, with no TeX left in it, so `greenprint/katex2tex.py` rebuilds the LaTeX from KaTeX's HTML. A check renders the result again and compares it with the page: all 6,617 formulas match.

### Working without a model, or with one used by hand

Both `greenprint blueprint` and `greenprint explain` take `--answers DIR`. Every prompt is written to `DIR/prompts/<key>.md` and its answer read back from `DIR/answers/<key>.json`; a prompt with no answer yet is reported and skipped, so a run collects what is missing and stops rather than failing. Answer the prompts by hand, or with a model you drive yourself, and run the same command again. The keys say what each prompt is for: `lay-<id>` and `role-<id>` for a result's plain summary and its purpose, `intro-<chapter>`, `story`, `figure-<n>`, `glossary-<n>` for `explain`; `node-<id>` and `check-<id>` for `blueprint`.

Answer files win over the stored text on every run, so editing one and re-running is the way to correct a single item.

`greenprint blueprint --analyse-only` stops after the Lean checks and prints what it found. The model is chosen as for `explain` (`--provider`, `--via`, `--model`). With `--answers FOLDER`, no model is called: each prompt is written to `FOLDER/prompts/<name>.md` and its answer read from `FOLDER/answers/<name>.json`, so the prompts can be answered by hand or by a model used elsewhere, and the back-check can be given to a different model from the writer. Answers are kept in `blueprint-store.json` next to the output; a rerun only asks for what is missing (`--force` rewrites answers whose prompt changed).

## Formalisation status

A large formalisation is rarely finished, so the page shows where it stands, in plain words, wherever a reader might look:

- **In the header**, "X of N formalised in Lean" and a bar split by status.
- **On the map**, each box's border shows whether the statement is in Lean and its fill whether the proof is, with a legend. A "Show" menu picks out what's left to formalise, or what's fully formalised, and works together with the chapter focus.
- **On each card**, a status line under the title, and a "Formalisation" section that says what the status means and lists the unfinished results it relies on directly (with links), and how many unfinished results lie below it in all.
- **In the story**, the model is given the counts, the status of the main results, each chapter's progress and the most important unfinished results, and the last step says where the formalisation stands. It is told never to claim that something is checked in Lean unless the blueprint says so.

Every result gets one of these states:

| State | From leanblueprint | From Verso Blueprint (current sites) | From older Verso sites (schema 11) |
|---|---|---|---|
| In Mathlib | `\mathlibok` | | statement `mathlib` |
| Formalised in Lean | `\leanok` on the statement and on the proof (or on a definition) | statement and proof (or implementation, for a definition) `complete` or `linked` | proof `formalizedWithAncestors` |
| Proof done in Lean, waiting on prerequisites | | proof `waiting`: its own Lean checks pass but some results it uses are not finished | proof `formalized` |
| Statement formalised, proof not finished | `\leanok` on the statement only | statement done, proof `unfinished`, `stub` or `missing` | statement `formalized`, proof `incomplete`, `ready` or `none` |
| Not started | no `\leanok` | statement `missing`, `stub` or `unfinished` | statement `ready` or `blocked` |
| Status unknown | | the site records nothing for it (`unassessed`, `awaiting-review`, `review-out-of-date` are described in words on the card) | |

`greenprint check` prints the same breakdown. When the formalisation moves on, running `greenprint explain` again rewrites the story (and its illustrations) so that its last step stays true, unless you edited the story yourself; the explanations of individual results are kept. To rewrite one part on purpose, use `--redo PART`, for example `greenprint explain --redo story` (parts: `nodes`, `roles`, `glossary`, `chapters`, `story`, `figures`; repeat for several). As with `--force`, your own edits are kept.

## Choosing the model: Claude or Codex, API or CLI

greenprint works with four backends. By default (`provider = "auto"`, `via = "auto"`) it uses the first one available, in this order:

| order | backend | used when | model (configurable) |
|---|---|---|---|
| 1 | Claude API | `ANTHROPIC_API_KEY` is set | `claude-sonnet-5-5` |
| 2 | OpenAI API | `OPENAI_API_KEY` is set | `gpt-6.3-astra` |
| 3 | Claude Code CLI | `claude` is on your PATH | Claude Code's own default |
| 4 | Codex CLI | `codex` is on your PATH | Codex's own default |

So any API key wins over any CLI, and Claude is tried before Codex at each step. To narrow the choice:

```sh
greenprint explain --provider codex          # Codex only: the OpenAI API if OPENAI_API_KEY is set, else `codex exec`
greenprint explain --provider claude --via cli    # force Claude Code even if an API key is set
greenprint explain --via api --model claude-opus-5-5
```

The same settings can go in `greenprint.toml` (`provider`, `via`, and per-backend models under `[models]`).

**Using the CLIs.** If you have no API key, greenprint calls the tool you already use and are signed in to. It does this as a plain question and answer: each prompt goes in on stdin, the run happens in an empty temporary folder, and no session is kept.
- Claude Code runs as `claude -p --output-format json --system-prompt … --tools "" --no-session-persistence`, so all tools are off.
- Codex runs as `codex exec - --sandbox read-only --ephemeral --skip-git-repo-check -o …`.

CLI calls count against your Claude or ChatGPT plan's usage. They're also slower than API calls, so greenprint runs 2 in parallel instead of 4 (change this with `--workers`). If a CLI isn't signed in, greenprint stops at the first call with the CLI's own message. Progress is saved, so run the same command again once you've signed in.

**Failures.** Temporary errors (overloaded servers, dropped connections) are retried, waiting a bit longer each time. Sign-in errors, unknown models and missing tools stop the run straight away.

`greenprint explain --dry-run prompts/` writes the prompts to a folder instead of calling the model, so you can read exactly what would be sent.

A full run makes about two model calls per result, plus one per chapter, a story call and a few glossary calls. For example, a 45-result blueprint takes about 100 calls and PFR's 219 results take about 470. Re-runs are incremental: only results whose blueprint text changed are redone.

### When the model's provider declines a request

Providers run safety filters, and mathematics about primes or L-functions can be mistaken for something else (for example an attack on cryptography). Two things limit the damage:

- **Every prompt starts by saying what the work is**: mathematical exposition of a published proof, by someone doing research in mathematics, with no software exploitation, security or cryptographic attack, or computation on real data. You can change this text with `purpose = "..."` under `[explain]` in `greenprint.toml` (an empty string removes it). It is an accurate description of the task, which can help a model understand the request; it does not switch off a provider's filter, and it should not be used to describe anything other than what you are doing.
- **A declined request is skipped, not fatal.** greenprint tries it once more (such filters are sometimes inconsistent), then leaves that one item out, carries on with the rest, and lists what was skipped at the end. Running the same command again retries only what is missing. If a request is declined every time, try another model (`--model`, for example `claude-sonnet-5-5`), or write that item yourself (by editing the explanations file, or with `greenprint blueprint --answers`). If you think a refusal was a mistake, Claude Code and claude.ai let you send feedback about it.

## Editing the text

`greenprint/explanations.json` is the source of truth for the plain-language text, so commit it. You can edit any field directly:

| field | where it appears |
|---|---|
| `nodes.<label>.t` | short plain title (map boxes, card headings) |
| `nodes.<label>.lay` | "in plain words" |
| `nodes.<label>.why` | "why it's here" |
| `nodes.<label>.idea` | "how the proof goes" (`null` hides it) |
| `chapters[]` | title, intro and the order of results; move labels between chapters freely |
| `story` | `intro` (header paragraph) and `steps` (`[heading, text]` pairs) |
| `story.figures` | one SVG per step (or `null`); see "Illustrations" below |
| `glossary.<key>` | `name` and definition `d` |

In the text, `$...$` is maths, `{{key|words}}` links words to a glossary entry, and `<em>` and `<b>` are allowed.

### Illustrations

After the story is written, greenprint asks the model to draw one small SVG per step (8 or so extra calls; turn this off with `figures = false` or `--no-figures`). The model is asked for a concrete picture, such as a small worked example or the mechanism at work, and to label any simplified example as one.

You can also draw or replace figures yourself in `story.figures`. Use `viewBox="0 0 320 180"`, and give colours as palette names (`ink`, `mute`, `teal`, `acc` for the one accent, `soft`, `card`, `bg`, `none`) so the figure follows the page's light and dark themes. Write maths in labels as Unicode (ζ, x², √5), since KaTeX doesn't render inside SVG. A figure you edit is never redrawn, and it also keeps its story step from being rewritten.

Every figure passes through a strict sanitizer before it reaches the page. Only plain drawing elements and attributes are kept, and scripts, event handlers, links, images, styles and outside references are removed. So a malformed or malicious figure can't run anything; at worst it shows without its offending parts, or not at all. The flt-regular example ships eight hand-drawn figures.

**Edits are protected automatically.** Every machine-written field stores a fingerprint of its text. If the text no longer matches its fingerprint, greenprint treats it as written by a person and keeps it, even with `--force`. You can also set `"by": "human"` on a record to protect it explicitly.

## Configuration (`greenprint.toml`)

```toml
[blueprint]
entry = "https://leanprover-community.github.io/flt-regular/blueprint/"
# or a folder with a published site, or LaTeX sources: "blueprint/src/web.tex" (\input files are followed)

[project]
repo_dir = "."                        # used to find Lean declarations and link to their source lines
# repo_url = "https://github.com/owner/project"     # only to override the blueprint's \github{...}
# lean_links = "greenprint/lean-links.json"        # saved links, see "Links to the Lean code"
# title, intro, commit: optional overrides

[explain]
audience = "a curious reader with high-school mathematics and no university mathematics"
language = "English"
provider = "auto"                     # "claude", "codex" or "auto"
via = "auto"                          # "api", "cli" or "auto" (an API when its key is set)
chapters = "sections"                 # or "llm": regroup into a reading order chosen by the model

[models]                              # leave a CLI model empty to use that tool's default
claude_api = "claude-sonnet-5-5"
openai_api = "gpt-6.3-astra"
claude_cli = ""
codex_cli = ""

[cli]
claude = "claude"                     # path or name of each command
codex = "codex"
timeout = 600                         # seconds per call

[output]
explanations = "greenprint/explanations.json"
page = "greenprint/index.html"
```

Changing `audience` (for example to "an undergraduate who knows linear algebra") or `language` changes the register of everything greenprint writes. Run with `--force` afterwards to redo the machine-written text.

## Project URLs

For LaTeX sources, greenprint reads the URLs the blueprint itself declares with leanblueprint's configuration macros (normally in `web.tex`): `\github{...}` for the repository, `\home{...}` for the project's home page and `\dochome{...}` for its API documentation. The repository is used for the Lean source links, and all three are linked from the page. Set `repo_url`, `home` or `dochome` under `[project]` only to override them. If the blueprint has no `\github`, `greenprint init` falls back to the git remote. `greenprint check` shows which URL is used and where it came from. For a published site, greenprint takes the repository and commit from the site's own links to its Lean source (the repository most of them point into, leaving out Mathlib and its dependencies): `greenprint init` writes them into `greenprint.toml`, and `check`, `links` and `build` find them the same way when the file has no `repo_url`. A site's configuration has no `repo_dir`, since the folder greenprint runs in is not the Lean project; set it to a local checkout to link declarations the site doesn't link itself.

## Links to the Lean code

Each Lean name in "the mathematician's version" links to the line where it's declared, at a fixed commit, so links don't go stale:

- **Project declarations** link into your repository at the current commit (or `commit` in the config).
- **Dependencies** such as Mathlib, Batteries or Aesop are searched in `.lake/packages/`, which any built Lean project has. They link to the source at the exact revision pinned in `lake-manifest.json`. Run `lake build` or `lake exe cache get` first if `.lake` is missing.
- **Lean 3-style names** in the blueprint (`ideal.foo`, `is_primitive_root.bar`) are retried in their Lean 4 spelling.
- **A name found nowhere** is shown without a link and marked "not found", rather than given a link that may lead to a 404. These are usually `\lean{}` tags in the blueprint that have fallen out of date, and `greenprint check` lists them.

`greenprint links` saves all the resolved links to `greenprint/lean-links.json`. Commit that file, and pages built where there's no `.lake` (in CI, say) keep their links. You can also edit the file by hand to add a link or fix one.

## Publishing with the blueprint

The page is a single HTML file. It loads KaTeX and fonts from public CDNs. Copy it next to the blueprint in your docs build, for example in the GitHub Actions workflow that already builds the blueprint:

```yaml
- run: pip install greenprint && sudo apt-get install -y graphviz
- run: greenprint build -o home_page/greenprint/index.html   # uses the committed explanations.json; no API key needed
```

## What the LaTeX reader understands

Theorem-like environments (`theorem`, `lemma`, `proposition`, `corollary`, `definition`, `conjecture`, `claim`, `remark`, `example`), along with `\label`, `\lean{a, b}`, `\leanok`, `\mathlibok`, `\notready`, greenprint's `\nolean`, and `\uses{...}` in both statements and proofs. It also follows `\ref`/`\cref`/`\eqref` inside proofs, which count as dependencies too, and handles `\input`/`\include`, `\chapter`/`\section`, macros from the preamble (passed to KaTeX), and BibTeX entries for `\cite`.

`greenprint check` reports markup problems such as unlabelled statements, `\uses` targets that don't exist, and duplicate labels. A `\uses` that names a Lean declaration instead of a label is resolved to the statement carrying that `\lean{}`.

## Example

`examples/flt-regular/` contains the blueprint of [flt-regular](https://github.com/leanprover-community/flt-regular) (Fermat's Last Theorem for regular primes), with explanations written and checked by hand. Run `greenprint build` there to produce the page; it is [published online](https://yannickmoy.github.io/greenprint/examples/flt-regular/). Its `entry` can also be set to the published blueprint, `https://leanprover-community.github.io/flt-regular/blueprint/`: the explanations are keyed by the blueprint's labels, so they work with either input.

The test fixtures hold the same blueprint in both forms: its LaTeX sources (`tests/fixtures/flt-regular`, from that project, Apache 2.0, at the last commit before its blueprint folder was removed) and the website leanblueprint builds from them (`tests/fixtures/flt-regular-site`). A test checks that both give the same results, dependencies, Lean names and formalisation status.

`examples/riemann-hypothesis/` is a blueprint written by `greenprint blueprint` for the Lean code of the proof of the Riemann Hypothesis announced on 20 November 2026, which has none: 107 results in 14 chapters, every statement checked against its Lean statement, with the page built from it ([online](https://yannickmoy.github.io/greenprint/examples/riemann-hypothesis/)). Its README says how it was made and from which sources.

`examples/ec-dlog-sqrt12/` maps the Lean supplements of a preprint claiming an $L_q[1/2,\sqrt{12}]$ bound for elliptic curve discrete logarithms ([kzoacn/math](https://github.com/kzoacn/math/releases/tag/ec-dlog-sqrt12-v1)). It is an example of greenprint used to pin down scope: the 30 statements all match their Lean declarations, and the page says plainly that they are implications whose hypotheses the Lean never discharges, so the headline bound is not formalised.

`examples/prime-gaps/` keeps Axiom Math's own blueprint of their Lean proof that prime gaps of at most 246 occur infinitely often (conditional on Bombieri–Vinogradov), read back from their web page and checked against the code: 255 entries, 135 of the 155 linked statements matching their Lean declarations, the other 20 flagged on their cards.

`examples/navier-stokes/` does the same for OpenAI's Lean proof of finite-time blow-up for the forced Navier–Stokes equations ([openai/NavierStokesAndEuler](https://github.com/openai/NavierStokesAndEuler)), which comes with a paper but no blueprint. Its skeleton was chosen from the code by the dominator tree: 54 results in 6 chapters out of the 18,000 declarations below the two main theorems, every statement checked against its Lean statement.

### Example pages on GitHub Pages

Every folder of `examples/` with a generated page is published on the project's GitHub Pages, at `https://yannickmoy.github.io/greenprint/examples/<folder>/`, with a [landing page](https://yannickmoy.github.io/greenprint/) listing them all (title, opening of the story, formalisation progress). To add one, copy a project folder made with `greenprint init` and `greenprint explain` into `examples/<name>/`, with its `greenprint.toml` and explanations file, and push. The workflow `.github/workflows/pages.yml` rebuilds every example whose explanations are committed with the current greenprint (no model calls, so it costs nothing), and publishes the committed page for the others (a folder may also hold just an `index.html`). If `index.html` and `explanations.json` sit at the top of the folder rather than where its `greenprint.toml` says (`greenprint/` by default), they are used anyway, with a note in the workflow's log. It runs on every push that touches `examples/`, `greenprint/` or the workflow, or by hand from the Actions tab. One-time setup: in the repository's **Settings > Pages**, set **Source** to **GitHub Actions**. To preview the site locally: `python tools/pages.py --rebuild` then open `_site/index.html`.

## Limitations

- Machine-drafted text simplifies on purpose and can be wrong. The page says so, and the blueprint text sits right under each explanation so a reader can check it. For a public page, have someone who knows the proof read the story, the chapter introductions and the main results first.
- When the blueprint gives no proof, the model is told to say so rather than reconstruct one. The quality of the layers follows the quality of the blueprint.
- Very large blueprints (200+ results) give a large map. Use the chapter focus, and consider `chapters = "llm"` for a shorter reading path.
- The Verso Blueprint reader follows that format's documentation and source code, and is tested on files written to that format. It hasn't been run against a full live Verso site yet, so please report anything that comes out wrong.
- Reading a Verso Blueprint project from its Lean sources isn't supported. Point greenprint at the built site instead.

## Development

```sh
pip install -e '.[test]'
pytest                # stand-in model, fake `claude`/`codex` executables and mocked APIs: no key or sign-in needed
```
