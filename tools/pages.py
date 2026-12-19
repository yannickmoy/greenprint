#!/usr/bin/env python3
"""Assemble the GitHub Pages site: one page per folder of examples/, plus a landing page.

    python tools/pages.py [--examples examples] [--out _site] [--repo OWNER/NAME] [--rebuild]

An example is a folder examples/<name>/ holding a generated page: the page named in its
greenprint.toml ([output] page, by default greenprint/index.html), or else index.html. With
--rebuild, an example that has a greenprint.toml and its explanations file is built afresh
with the installed greenprint (no model calls), so the published page matches the current
version; if that fails, the committed page is used. Each page goes to
<out>/examples/<name>/index.html, so the site mirrors the repository's layout. The landing page <out>/index.html lists them, with the title, the opening
of the story and the formalisation progress read from each page's own data. Standard library
only; the GitHub workflow in .github/workflows/pages.yml runs it.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TAGS = re.compile(r"<[^>]+>|\{\{([^|}]*)\|([^}]*)\}\}")
MATH = re.compile(r"\$[^$]*\$")


def plain(s: str, limit: int = 320) -> str:
    """Page text without markup or glossary braces, shortened at a word boundary.

    `$...$` spans are left in place for KaTeX to render on the landing page, so the shortening
    has to step around them: cutting inside one would leave an unclosed delimiter, which renders
    as the raw source.
    """
    s = TAGS.sub(lambda m: m.group(2) or "", s or "")
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= limit:
        return s
    spans = [m.span() for m in MATH.finditer(s)]
    inside = lambda i: any(a <= i < b for a, b in spans)
    cut = limit
    for a, b in spans:                         # never end in the middle of a formula
        if a < cut < b:
            cut = a
            break
    while cut > 0 and not (s[cut - 1] == " " and not inside(cut - 1)):
        cut -= 1
    return (s[:cut].rstrip().rstrip(",;:") or s[:limit]) + "…"


def page_data(path: Path) -> dict | None:
    m = re.search(r"const DATA=(.*?);</script>", path.read_text(encoding="utf-8"), re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1).replace("<\\/", "</"))
    except ValueError:
        return None


def card(name: str, d: dict | None) -> str:
    href = f"examples/{name}/"
    if not d:
        return f'<li class="card"><h2><a href="{href}">{html.escape(name)}</a></h2></li>'
    p = d.get("progress") or {}
    meta = d.get("meta") or {}
    facts = [f"{meta.get('total', len(d.get('nodes', {})))} results", f"{len(d.get('chapters', []))} chapters"]
    bar = ""
    if p.get("known") and p.get("total"):
        facts.append(f"{p['done']} of {p['total']} formalised in Lean")
        pct = 100 * p["done"] / p["total"]
        bar = (f'<div class="bar" role="img" aria-label="{p["done"]} of {p["total"]} formalised">'
               f'<i style="width:{pct:.1f}%"></i></div>')
    src = meta.get("source_url") or ""
    if re.match(r"https?://", src):
        src_link = f' · <a href="{html.escape(src)}">original blueprint</a>'
    else:
        proj = next((u for u in (meta.get("home"), meta.get("repo_url")) if u and re.match(r"https?://", u)), None)
        src_link = f' · <a href="{html.escape(proj)}">the project</a>' if proj else ""
    intro = plain(d.get("intro", ""))
    macros = json.dumps(d.get("macros") or {})
    body = (f'<p class="intro" data-macros="{html.escape(macros)}">'
            f'{html.escape(intro)}</p>') if intro else ""
    return (f'<li class="card"><h2><a href="{href}">{html.escape(d.get("title") or name)}</a></h2>'
            + body + f'{bar}'
            f'<p class="facts">{" · ".join(facts)}{src_link}</p></li>')


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css">
<title>greenprint examples</title>
<meta name="description" content="Plain-language, layered guides to Lean blueprints, made with greenprint.">
<meta name="color-scheme" content="light dark">
<style>
:root{--bg:light-dark(#f5f7f6,#101617);--card:light-dark(#fff,#172022);--ink:light-dark(#16201f,#e6eeec);
--mute:light-dark(#56635f,#9fb0ab);--teal:light-dark(#0e5c63,#5cc4c9);--line:light-dark(#dbe3e0,#2a3638);--ok:#3fbf6a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
header{background:#0e5c63;color:#fff;padding:56px 24px 44px}header div,main{max-width:980px;margin:0 auto}
h1{font:700 clamp(32px,5vw,48px)/1.1 Georgia,serif;margin:0 0 12px}header p{margin:0;max-width:62ch;color:#d5ecec}
header a{color:#fff}main{padding:32px 24px 64px}ul{list-style:none;margin:0;padding:0;display:grid;gap:18px;
grid-template-columns:repeat(auto-fill,minmax(min(100%,420px),1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px}
.card h2{font:700 22px/1.25 Georgia,serif;margin:0 0 8px}.card h2 a{color:var(--ink);text-decoration:none}
.card h2 a:hover{text-decoration:underline}.card p{margin:0 0 10px}.facts{color:var(--mute);font-size:14.5px}
.facts a{color:var(--teal)}.bar{height:8px;border-radius:4px;background:var(--line);overflow:hidden;margin:4px 0 10px}
.bar i{display:block;height:100%;background:var(--ok)}footer{color:var(--mute);font-size:14.5px;margin-top:36px}
footer a{color:var(--teal)}
</style></head><body>
<header><div><h1>greenprint examples</h1>
<p>Each page retells a Lean blueprint for someone without expertise in the field: a short story of the proof,
a map of its results, and every result explained in layers, down to the original statement and its Lean code.
Made with <a href="REPO">greenprint</a>.</p></div></header>
<main><ul>CARDS</ul>
<footer>Pages are built from <code>examples/</code> in the <a href="REPO">greenprint repository</a>.</footer></main>
<script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/contrib/auto-render.min.js"></script>
<script>
// The card text keeps its `$...$` as written in the blueprint, and each example brings its own
// macros, so every card is rendered separately rather than the page at once.
document.querySelectorAll('p.intro').forEach(function(el){
  if(!window.renderMathInElement) return;
  var macros = {};
  try { macros = JSON.parse(el.dataset.macros || '{}'); } catch (e) {}
  renderMathInElement(el, {delimiters:[{left:'\\[',right:'\\]',display:true},
                                       {left:'\\(',right:'\\)',display:false},
                                       {left:'$',right:'$',display:false}],
                           macros: macros, throwOnError: false});
});
</script>
</body></html>
"""


def example_files(folder: Path) -> tuple[Path | None, Path | None]:
    """(page, explanations): as greenprint.toml names them, or else index.html and
    explanations.json at the top of the folder (where people often move them)."""
    page, expl = folder / "index.html", folder / "explanations.json"
    toml = folder / "greenprint.toml"
    if not toml.exists():
        return page, None
    try:
        import tomllib
    except ImportError:                       # Python < 3.11
        import tomli as tomllib
    out = tomllib.loads(toml.read_text(encoding="utf-8")).get("output", {})
    named_page = folder / out.get("page", "greenprint/index.html")
    named_expl = folder / out.get("explanations", "greenprint/explanations.json")
    for named, found, what in ((named_page, page, "page"), (named_expl, expl, "explanations")):
        if not named.exists() and found.exists():
            print(f"  {folder.name}: greenprint.toml names {named.relative_to(folder)} as its {what}, "
                  f"which is missing; using {found.name}", file=sys.stderr)
    return (named_page if named_page.exists() or not page.exists() else page,
            named_expl if named_expl.exists() or not expl.exists() else expl)


def rebuild(folder: Path, dest: Path, expl: Path) -> bool:
    r = subprocess.run(["greenprint", "build", "-o", str(dest.resolve()), "--explanations", str(expl.resolve())],
                       cwd=folder, capture_output=True, text=True)
    if r.returncode:
        print(f"  could not rebuild {folder.name}, using its committed page:\n{r.stderr.strip()}", file=sys.stderr)
    return r.returncode == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--examples", default="examples")
    ap.add_argument("--out", default="_site")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                    help="OWNER/NAME on GitHub, for the links back (default: $GITHUB_REPOSITORY)")
    ap.add_argument("--rebuild", action="store_true",
                    help="build examples that have a greenprint.toml and explanations with the installed greenprint")
    a = ap.parse_args(argv)
    examples, out = Path(a.examples), Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    cards = []
    for folder in sorted(p for p in examples.iterdir() if p.is_dir()):
        page, expl = example_files(folder)
        dest = out / "examples" / folder.name / "index.html"
        dest.parent.mkdir(parents=True)
        how = "rebuilt"
        if not (a.rebuild and expl is not None and expl.exists() and rebuild(folder, dest, expl)):
            if page is None or not page.exists():
                print(f"examples/{folder.name}/: no page to publish (build it, or use --rebuild)", file=sys.stderr)
                shutil.rmtree(dest.parent)
                continue
            shutil.copy2(page, dest)
            how = "copied"
        cards.append(card(folder.name, page_data(dest)))
        print(f"examples/{folder.name}/ ({how})")
    if not cards:
        print(f"no example pages found under {examples}", file=sys.stderr)
        return 1
    repo = f"https://github.com/{a.repo}" if a.repo else "https://github.com/"
    (out / "index.html").write_text(PAGE.replace("REPO", html.escape(repo)).replace("CARDS", "".join(cards)),
                                    encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"wrote {out}/index.html with {len(cards)} example(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
