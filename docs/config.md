# Configuration and publishing

## `greenprint.toml`

```toml
[blueprint]
entry = "https://leanprover-community.github.io/flt-regular/blueprint/"
# or a folder with a published site, or LaTeX sources: "blueprint/src/web.tex" (\input is followed)

[project]
repo_dir = "."                        # used to find Lean declarations and link to their source lines
# repo_url = "https://github.com/owner/project"   # only to override the blueprint's \github{...}
# lean_links = "greenprint/lean-links.json"       # saved links, see below
# title, intro, commit: optional overrides

[explain]
audience = "a curious reader with high-school mathematics and no university mathematics"
language = "English"
provider = "auto"                     # "claude", "codex" or "auto"
via = "auto"                          # "api", "cli" or "auto"
chapters = "sections"                 # or "llm": a reading order chosen by the model

[models]                              # leave a CLI model empty to use that tool's default
claude_api = "claude-sonnet-5-5"
openai_api = "gpt-6.3-astra"
claude_cli = ""
codex_cli = ""

[cli]
claude = "claude"
codex = "codex"
timeout = 600                         # seconds per call

[output]
explanations = "greenprint/explanations.json"
page = "greenprint/index.html"
```

Changing `audience` — say to "an undergraduate who knows linear algebra" — or `language` changes the register of everything greenprint writes. Run with `--force` afterwards to redo the machine-written text.

## Project URLs

From LaTeX sources, greenprint reads the URLs the blueprint declares itself, normally in `web.tex`: `\github{...}` for the repository, `\home{...}` for the home page, `\dochome{...}` for API documentation. The repository drives the Lean source links; all three are linked from the page.

Set `repo_url`, `home` or `dochome` under `[project]` only to override them. With no `\github`, `greenprint init` falls back to the git remote. `greenprint check` shows which URL is in use and where it came from.

From a published site, greenprint takes the repository and commit from the site's own Lean source links — the repository most of them point into, ignoring Mathlib and its dependencies. `greenprint init` writes them into `greenprint.toml`.

A site's configuration has no `repo_dir`, since the folder greenprint runs in isn't the Lean project. Set it to a local checkout to link declarations the site doesn't link itself.

## Links to the Lean code

Each Lean name in "the mathematician's version" links to the line where it's declared, at a fixed commit, so links don't go stale.

- **Project declarations** link into your repository at the current commit, or `commit` in the config.
- **Dependencies** — Mathlib, Batteries, Aesop — are searched in `.lake/packages/`, which any built project has, and link to the revision pinned in `lake-manifest.json`. Run `lake build` or `lake exe cache get` first if `.lake` is missing.
- **Lean 3-style names** (`ideal.foo`, `is_primitive_root.bar`) are retried in their Lean 4 spelling.
- **A name found nowhere** is shown without a link, marked "not found", rather than given one that may 404. These are usually stale `\lean{}` tags, and `greenprint check` lists them.

`greenprint links` saves every resolved link to `greenprint/lean-links.json`. Commit it, and pages built where there's no `.lake` — in CI, say — keep their links. Edit it by hand to add or fix one.

## Publishing alongside the blueprint

The page is a single HTML file that loads KaTeX and fonts from public CDNs. Copy it next to the blueprint in your docs build:

```yaml
- run: pip install greenprint && sudo apt-get install -y graphviz
- run: greenprint build -o home_page/greenprint/index.html   # uses the committed explanations.json; no API key needed
```

## Example pages on GitHub Pages

Every `examples/` folder with a generated page is published at `https://yannickmoy.github.io/greenprint/examples/<folder>/`, with a [landing page](https://yannickmoy.github.io/greenprint/) listing them all.

To add one, copy a project folder made with `greenprint init` and `greenprint explain` into `examples/<name>/`, with its `greenprint.toml` and explanations file, and push.

`.github/workflows/pages.yml` rebuilds every example whose explanations are committed, using the current greenprint — no model calls, so it costs nothing — and publishes the committed page for the rest. A folder may also hold just an `index.html`. If `index.html` and `explanations.json` sit at the top of the folder rather than where `greenprint.toml` says, they're used anyway, with a note in the log.

It runs on every push touching `examples/`, `greenprint/` or the workflow, or by hand from the Actions tab.

**One-time setup:** in **Settings > Pages**, set **Source** to **GitHub Actions**.

To preview locally: `python tools/pages.py --rebuild`, then open `_site/index.html`.
