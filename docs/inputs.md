# What greenprint reads

A blueprint exists in two forms: the **sources** in the project's repository, and the **website** built from them. greenprint takes either, and works out which is which.

| `entry` in `greenprint.toml` | What it is |
|---|---|
| `https://…/blueprint/`, or a folder of the same files | A published **leanblueprint** site: the contents page, chapter pages (`sect0001.html`, `chap-loops.html`), and `dep_graph_document.html`. |
| `https://…/`, or a folder | A published **Verso Blueprint** site: its root, holding `-verso-data/blueprint-manifest.json`. |
| `blueprint/src/web.tex` | The **LaTeX sources** of a leanblueprint project. |

## Which one to give it

Use a published site. There is nothing to clone, and you get the blueprint as its authors published it, dependency graph included.

The LaTeX sources add two small things: full bibliography entries for `\cite`, where a site shows only the short key, and the repair of a few `\uses{}` typos.

Either way, linking Lean names to exact source lines needs a local checkout (`repo_dir`) — see [Lean links](config.md#links-to-the-lean-code). Without one, greenprint uses whatever links the site provides.

## Two things that trip people up

`web.tex` lives in the repository; the site is what it compiles to. Give greenprint either, but don't go looking for `web.tex` on the website.

Point at the blueprint's page, not the project's home page. Many projects have a home page with a "Blueprint" button. Hand greenprint the home page and it will say so and ask for the real address.

## Verso Blueprint sites

greenprint reads the data files Verso publishes alongside each site: the manifest of nodes, dependencies and Lean declarations, plus the HTML of each statement and proof.

Verso documents those files as private to each build, so greenprint checks their schema version and `greenprint check` tells you when a site uses one it hasn't seen. It currently reads:

- **version 11** — sites built from late October to November 2026, such as [verso-flt](https://leanprover.github.io/verso-blueprint/reference-blueprints/v4.35.0/verso-flt/)
- **version 31** — such as [verso-sphere-packing](https://ejgallego.github.io/verso-sphere-packing/)

<details>
<summary>What else it takes from a Verso site</summary>

- **Formalisation status:** the captured assessment of statement, implementation and proof. When nothing was captured, it falls back to the recorded proof status of the Lean declarations. See [Formalisation status](status.md).
- **Lean links** to each declaration's source, and **chapter titles** from the contents list.
- **Labels** as their authors wrote them; Lean's `«…»` quoting is stripped.
- A dependency on a Lean declaration rather than on another result is listed as such, not reported as a problem.
- Results stated in Lean only (Verso's "bodyless" nodes) appear with a note that the blueprint gives no written statement.
- A dependency Verso itself could not resolve is reported as a problem in the blueprint.

</details>

Reading a Verso project from its Lean sources is not supported. Point at the built site.

## Safety

Everything taken from a website is cleaned before it reaches the page: scripts, event handlers, styles, images, frames and outside resources are removed. Plain text formatting, maths and links survive.

## What the LaTeX reader understands

Theorem-like environments — `theorem`, `lemma`, `proposition`, `corollary`, `definition`, `conjecture`, `claim`, `remark`, `example` — with `\label`, `\lean{a, b}`, `\leanok`, `\mathlibok`, `\notready`, greenprint's `\nolean`, and `\uses{...}` in both statements and proofs.

It also follows `\ref`/`\cref`/`\eqref` inside proofs, which count as dependencies, and handles `\input`/`\include`, `\chapter`/`\section`, preamble macros (passed to KaTeX) and BibTeX entries for `\cite`.

`greenprint check` reports unlabelled statements, `\uses` targets that don't exist and duplicate labels. A `\uses` naming a Lean declaration instead of a label is resolved to the statement carrying that `\lean{}`.
