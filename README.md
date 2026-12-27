# greenprint

**Plain-language guides to Lean blueprints, for readers who are green in the field.**

A blueprint, made with [leanblueprint](https://github.com/PatrickMassot/leanblueprint) or [Verso Blueprint](https://github.com/leanprover/verso-blueprint), explains a formalisation to mathematicians. greenprint reads one — usually just its web address — and builds a page for everyone else.

[![The story section of the flt-regular page](docs/story.png)](https://yannickmoy.github.io/greenprint/examples/flt-regular/)

Each page has four parts:

- **The story** — the whole proof in 5–12 steps, each with a small drawing.
- **The map** — the dependency graph. Hover a result to light up what it needs and what needs it.
- **Chapters** — each result opens in layers: plain words, why it's here, how the proof goes, then the blueprint's own statement and proof, then its Lean name linked to the source line.
- **A glossary** — technical words are dotted; hover or tap for a definition.

A language model drafts the plain-language layers, working **bottom-up through the dependency graph** so each explanation can build on the ones below it. The text lands in a JSON file you can edit. Anything you touch is never overwritten.

## See it

| Page | What it shows |
|---|---|
| [flt-regular](https://yannickmoy.github.io/greenprint/examples/flt-regular/) | Fermat's Last Theorem for regular primes, with its results explained by hand |
| [Riemann Hypothesis](https://yannickmoy.github.io/greenprint/examples/riemann-hypothesis/) | 107 results, from Lean code that had no blueprint at all |
| [ec-dlog-sqrt12](https://yannickmoy.github.io/greenprint/examples/ec-dlog-sqrt12/) | two releases on one claimed cryptographic bound, the elliptic nets under it, and the gap between them |
| [lean-openssl](https://yannickmoy.github.io/greenprint/examples/lean-openssl/) | Axiom Math's TLS 1.3 model, and the gap between the announcement and the released artifact |
| [bsd-rank](https://yannickmoy.github.io/greenprint/examples/bsd-rank/) | OpenAI's Birch and Swinnerton-Dyer proof: the rank half over $\mathbb{Q}$, the whole formula only over function fields |
| [abc](https://yannickmoy.github.io/greenprint/examples/abc/) | OpenAI's abc proof: an explicit but enormous constant, the best possible one, and what happens with four numbers or more |

[All the example pages](https://yannickmoy.github.io/greenprint/), built from [`examples/`](examples/) — described in [The example pages](docs/examples.md).

## Install

You need Python 3.9+ and [Graphviz](https://graphviz.org) (the `dot` command, for the map).

```sh
pip install "greenprint[llm] @ git+https://github.com/<you>/greenprint"
```

`[llm]` brings both API clients. Use `[claude]` or `[openai]` for one, or no extra at all if you'll only use the Claude Code or Codex command-line tools.

<details>
<summary>If an editable install fails with "build backend is missing the 'build_editable' hook"</summary>

pip is using an old setuptools, usually the system one on Debian or Ubuntu. Any of these works:

```sh
pip install '.[llm]'                                   # non-editable, works with any setuptools
python3 -m venv .venv && . .venv/bin/activate && pip install -U pip setuptools && pip install -e '.[llm]'
pip install --user -U setuptools                       # then retry
```
</details>

## Use

Point greenprint at a published blueprint:

```sh
mkdir flt-guide && cd flt-guide
greenprint init https://leanprover-community.github.io/flt-regular/blueprint/
greenprint check      # what it found: results, dependencies, chapters, Lean names, problems
greenprint explain    # drafts the layers; estimates the cost and asks first
greenprint build      # writes greenprint/index.html
```

`greenprint backends` shows which models it can reach and which it will pick. `greenprint --version` says what you have installed.

That's the whole normal path. Everything below is for when a project doesn't fit it.

## When the project has no blueprint

`greenprint blueprint` writes one from the Lean code. The structure comes from the code; only the prose comes from a model, and every statement it writes is checked back against its Lean statement.

```sh
greenprint skeleton LEAN_DIR --main NAME -o skeleton.json
greenprint blueprint skeleton.json -o blueprint/src
greenprint init blueprint/src/web.tex && greenprint explain && greenprint build
```

It can also check a blueprint that already exists against its code, and flag `\leanok` claims the code doesn't support. See [Making a blueprint, and checking one](docs/blueprints.md).

## Editing the text

`greenprint/explanations.json` holds all the plain-language text. Commit it, and edit any field you like — greenprint fingerprints what it wrote, so your changes survive every later run. See [Editing the text](docs/editing.md).

## Documentation

- [What greenprint reads](docs/inputs.md) — sites, LaTeX sources, Verso
- [Making a blueprint, and checking one](docs/blueprints.md)
- [Formalisation status](docs/status.md) — how the page shows what's finished
- [Choosing the model](docs/models.md) — backends, costs, refusals
- [Editing the text](docs/editing.md) — the explanations file, illustrations
- [Configuration and publishing](docs/config.md) — `greenprint.toml`, Lean links, GitHub Pages
- [The example pages](docs/examples.md) — what each one demonstrates

## Limitations

- Machine-drafted text simplifies on purpose, and can be wrong. The page says so, and the blueprint's own text sits under each explanation so a reader can check. Before publishing, have someone who knows the proof read the story, the chapter introductions and the main results.
- Where the blueprint gives no proof, the model is told to say so rather than invent one. The layers are only as good as the blueprint.
- Blueprints past 200 results give a big map. Use the chapter focus, or `chapters = "llm"` for a shorter reading path.
- The Verso reader follows that format's documentation and source, and is tested against files written to it. It hasn't met a full live Verso site yet, so please report anything odd.

## Development

```sh
pip install -e '.[test]'
pytest     # stand-in model, fake claude/codex executables, mocked APIs: no key or sign-in needed
```
