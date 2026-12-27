"""greenprint: layered, plain-language guides to Lean blueprints.

  greenprint init      write a greenprint.toml for the project in this folder
  greenprint check     parse the blueprint and report what was found
  greenprint backends  show which ways of calling a model are available here
  greenprint explain   draft the plain-language layers (Claude or Codex, API or CLI)
  greenprint links     save links from Lean names to their source lines (for builds without .lake)
  greenprint build     write the interactive HTML page
"""
from __future__ import annotations

import argparse
import re
import json
import os
import sys
try:
    import tomllib
except ImportError:          # Python < 3.11
    import tomli as tomllib
from pathlib import Path

from .explain import DryRunBackend, Explainer
from .llm import BackendError, NAMES, availability, choose, make_backend, DEFAULT_MODELS
from .lean import LeanIndex, git_head, web_url
from .parse import parse_blueprint
from .status import ORDER, SHORT, summary
from . import __version__
from .explain import PARTS, PURPOSE
from .sites import SiteError, project_from_links, read_site
from .render import build_page

DEFAULT_CONFIG = """# greenprint configuration. Paths are relative to this file.

[blueprint]
# The blueprint to explain, one of:
#  - a published blueprint, online or in a folder: its main page, e.g.
#    "https://leanprover-community.github.io/flt-regular/blueprint/" (leanblueprint)
#    or "https://ejgallego.github.io/verso-sphere-packing/" (Verso Blueprint)
#  - the LaTeX sources of a leanblueprint project: "blueprint/src/web.tex"
entry = "{entry}"
# bib = "blueprint/src/references.bib"   # found automatically if omitted

[project]
# title = "..."              # defaults to the blueprint's \\title
# main = "label"             # the main result; by default the final result with the most below it
{repo_dir_line}
{repo_url_line}
{commit_line}
# lean_links = "greenprint/lean-links.json"   # saved links (greenprint links writes it), for builds without .lake

[explain]
audience = "a curious reader with high-school mathematics and no university mathematics"
# purpose = "..."            # opens every prompt: what the work is (default: mathematical exposition, see README)
language = "English"
provider = "auto"            # "claude", "codex", or "auto" (Claude first)
via = "auto"                 # "api", "cli", or "auto": an API when its key is set, else a signed-in CLI
chapters = "sections"        # "sections" keeps the blueprint's chapters; "llm" regroups them in reading order
figures = true               # draw a small illustration for each step of the story
# workers = 4                # parallel calls; defaults to 4 for APIs and 2 for CLIs

[models]                     # leave a CLI model empty to use that CLI's own default
claude_api = "claude-sonnet-5-5"
openai_api = "gpt-6.3-astra"
claude_cli = ""
codex_cli = ""

[cli]                        # commands to run, if they are not simply `claude` and `codex` on PATH
claude = "claude"
codex = "codex"
timeout = 600                # seconds per call

[output]
explanations = "greenprint/explanations.json"   # commit this file: it is where people edit the text
page = "greenprint/index.html"
"""


def is_site_url(entry) -> bool:
    return bool(re.match(r"https?://", str(entry)))


def is_site(entry) -> bool:
    """A published blueprint (URL, folder or .html file) rather than LaTeX sources."""
    if is_site_url(entry):
        return True
    p = Path(entry)
    return p.is_dir() or p.suffix == ".html"


def load_links(path: Path) -> dict:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            sys.exit(f"{path} is not valid JSON")
    return {}


def load_config(path: Path) -> dict:
    if not path.exists():
        sys.exit(f"No {path.name} here. Run 'greenprint init' first.")
    cfg = tomllib.loads(path.read_text())
    base = path.parent.resolve()
    bp, pr, ex, out = (cfg.get(k, {}) for k in ("blueprint", "project", "explain", "output"))
    md, cl = cfg.get("models", {}), cfg.get("cli", {})
    models = {k: (md.get(k.replace("-", "_")) or DEFAULT_MODELS[k]) for k in DEFAULT_MODELS}
    if ex.get("model"):          # older configs: one model for the Claude API
        models["claude-api"] = ex["model"]
    e = str(bp.get("entry", ""))
    site_entry = bool(e) and (is_site_url(e) or is_site(str(base / e)))
    # a published site needs no checkout; the folder greenprint runs in is not the Lean project
    repo_dir = (base / pr["repo_dir"]).resolve() if "repo_dir" in pr else (None if site_entry else base.resolve())
    return dict(
        entry=(bp.get("entry", "blueprint/src/web.tex") if is_site_url(bp.get("entry", ""))
               else base / bp.get("entry", "blueprint/src/web.tex")),
        bib=(base / bp["bib"]) if bp.get("bib") else None,
        title=pr.get("title"), main=pr.get("main"), repo_dir=repo_dir, repo_url=web_url(pr.get("repo_url")) or None,
        home=pr.get("home"), dochome=pr.get("dochome"),
        commit=pr.get("commit") or (git_head(repo_dir) if repo_dir else None), commit_set=bool(pr.get("commit")),
        lean_overrides=load_links(base / pr.get("lean_links", "greenprint/lean-links.json")),
        lean_links_path=base / pr.get("lean_links", "greenprint/lean-links.json"),
        intro=pr.get("intro"),
        audience=ex.get("audience", "a curious reader with high-school mathematics"),
        purpose=ex.get("purpose", PURPOSE),
        language=ex.get("language", "English"), models=models,
        provider=ex.get("provider", "auto"), via=ex.get("via", "auto"),
        exes={"claude-cli": cl.get("claude", "claude"), "codex-cli": cl.get("codex", "codex")},
        timeout=int(cl.get("timeout", 600)),
        chapters=ex.get("chapters", "sections"), figures=bool(ex.get("figures", True)), workers=int(ex["workers"]) if ex.get("workers") else None,
        explanations=base / out.get("explanations", "greenprint/explanations.json"),
        page=base / out.get("page", "greenprint/index.html"),
        source_label=str(bp.get("entry", "")))


LATEX_REPO_DIR = 'repo_dir = "."               # local checkout, used to find Lean declarations'
SITE_REPO_DIR = ('# repo_dir = "path/to/checkout"   # a local checkout of the Lean project, '
                 'to link declarations the site does not')
COMMIT_LINE = '# commit = "..."             # defaults to the checkout\'s current commit'


def cmd_init(a):
    p = Path(a.config)
    if p.exists() and not a.force:
        sys.exit(f"{p} already exists (use --force to overwrite).")
    entry = a.entry
    if entry and is_site(entry):
        try:
            bp = read_site(entry)
        except SiteError as e:
            sys.exit(f"Could not read the blueprint: {e}")
        kind = "Verso Blueprint" if bp.source_kind == "verso" else "leanblueprint"
        found = project_from_links(bp)
        commit_line = COMMIT_LINE
        if bp.github:
            url_line = f'# repo_url = "..."         # taken from the blueprint\'s \\github: {bp.github}'
        elif found:
            url_line = f'repo_url = "{found[0]}"   # from the site\'s links to its Lean source'
            commit_line = f'commit = "{found[1]}"   # the commit those links point to'
        else:
            url_line = ('# repo_url = "https://github.com/OWNER/REPO"   # not found in the blueprint: '
                        'set it to link Lean names to their source')
        p.write_text(DEFAULT_CONFIG.format(entry=entry, repo_dir_line=SITE_REPO_DIR, repo_url_line=url_line,
                                           commit_line=commit_line))
        print(f"Found a published {kind} site with {len(bp.nodes)} results. Wrote {p}. Next: greenprint check")
        return
    if not entry:
        for cand in ("blueprint/src/web.tex", "blueprint/src/content.tex", "blueprint/web.tex"):
            if (p.parent / cand).is_file():
                entry = cand
                break
        else:
            sys.exit("Could not find blueprint/src/web.tex; pass the blueprint's entry file: greenprint init path/to/web.tex")
    url = ""
    try:
        import subprocess
        url = subprocess.run(["git", "-C", str(p.parent), "remote", "get-url", "origin"], capture_output=True,
                             text=True).stdout.strip().removesuffix(".git")
        if url.startswith("git@github.com:"):
            url = "https://github.com/" + url.split(":", 1)[1]
    except FileNotFoundError:
        pass
    try:
        bp = parse_blueprint(p.parent / entry)
    except (OSError, ValueError):
        bp = None
    if bp is not None and bp.github:
        line = f'# repo_url = "..."         # taken from the blueprint\'s \\github: {bp.github}'
    elif url:
        line = f'repo_url = "{url}"   # the blueprint has no \\github{{}}: taken from the git remote'
    else:
        line = '# repo_url = "https://github.com/OWNER/REPO"   # add \\github{...} to web.tex, or set it here'
    p.write_text(DEFAULT_CONFIG.format(entry=entry, repo_dir_line=LATEX_REPO_DIR, repo_url_line=line,
                                       commit_line=COMMIT_LINE))
    print(f"Wrote {p}. Next: greenprint check")


def parsed(cfg):
    """Parse the blueprint, and fill in the project URLs it declares (\\home, \\github, \\dochome)."""
    if is_site(cfg["entry"]):
        try:
            bp = read_site(cfg["entry"])
        except SiteError as e:
            sys.exit(f"Could not read the blueprint: {e}")
    else:
        if not Path(cfg["entry"]).is_file():
            sys.exit(f"Blueprint entry file not found: {cfg['entry']}")
        bp = parse_blueprint(cfg["entry"], bib=cfg["bib"])
    cfg["url_source"] = "greenprint.toml" if cfg["repo_url"] else None
    if cfg.get("main"):
        if cfg["main"] in bp.nodes:
            bp.main = cfg["main"]
        else:
            bp.problems.append(f"main = {cfg['main']!r} in greenprint.toml is not a label of this blueprint")
    if not cfg["repo_url"] and bp.github:
        cfg["repo_url"], cfg["url_source"] = web_url(bp.github), "the blueprint's \\github"
    elif not cfg["repo_url"] and bp.source_kind != "latex":
        found = project_from_links(bp)
        if found:
            cfg["repo_url"], cfg["url_source"] = found[0], "the site's links to its Lean source"
            if not cfg.get("commit_set"):
                cfg["commit"] = found[1]
    cfg.setdefault("home", None)
    cfg["home"] = cfg["home"] or bp.home
    cfg["dochome"] = cfg.get("dochome") or bp.dochome
    return bp


def plural(word: str) -> str:
    return word[:-1] + "ies" if word.endswith("y") else word + "s"


def cmd_check(a):
    cfg = load_config(Path(a.config))
    bp = parsed(cfg)
    n = bp.nodes.values()
    kinds = {}
    for x in n:
        kinds[x.kind] = kinds.get(x.kind, 0) + 1
    src = {"latex": "LaTeX sources", "plastex": "published leanblueprint site", "verso": "published Verso Blueprint site"}
    print(f"Source: {src.get(bp.source_kind, bp.source_kind)} ({cfg['entry']})")
    print(f"{bp.title or 'Untitled blueprint'}: {len(bp.nodes)} results "
          f"({', '.join(f'{v} {plural(k)}' for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]))}), "
          f"{sum(len(x.deps) for x in n)} dependencies, {len({x.chapter for x in n})} chapters, "
          f"{len(bp.macros)} macros, {len(bp.bib)} references.")
    print(f"Final results: {', '.join(bp.roots())}")
    unknown = ("unknown (set repo_url in greenprint.toml to link Lean names to their source)" if bp.source_kind != "latex"
               else "unknown (add \\github{...} to web.tex, or repo_url to greenprint.toml)")
    print(f"Repository: {cfg['repo_url'] or unknown}"
          + (f" (from {cfg['url_source']})" if cfg.get("url_source") else "")
          + (f"; home page {cfg['home']}" if cfg.get("home") else "")
          + (f"; API docs {cfg['dochome']}" if cfg.get("dochome") else ""))
    prog = summary(bp)
    if prog["known"]:
        parts = ", ".join(f"{prog['counts'][s]} {SHORT[s]}" for s in ORDER if prog["counts"][s])
        print(f"Formalised in Lean: {prog['done']} of {prog['total']} ({parts}).")
    else:
        print("Formalisation status: not recorded by this source.")
    print(f"With Lean names: {sum(1 for x in n if x.lean)}.")
    index = LeanIndex(cfg["repo_dir"], cfg["repo_url"], cfg["commit"], overrides=cfg["lean_overrides"])
    res = []
    for x in n:
        for nm in x.lean:
            r = index.resolve(nm)
            if not r["url"] and not r.get("saved") and x.lean_urls.get(nm):
                r = dict(r, url=x.lean_urls[nm], from_site=True)
            res.append(r)
    linked = [r for r in res if r["url"]]
    from_site = sum(1 for r in res if r.get("from_site"))
    print(f"Lean names: {len(linked)} of {len(res)} linked"
          f"{f' ({from_site} with links given by the published blueprint)' if from_site else ''}"
          f" (searched: {', '.join(s.label for s in index.sources) or 'nothing: no Lean project at repo_dir'}"
          f"{'; plus saved links' if cfg['lean_overrides'] else ''}).")
    missing = [r["name"] for r in res if not r["url"]]
    if missing:
        print("  without a link: " + ", ".join(missing[:12]) + (" …" if len(missing) > 12 else ""))
        if not any(s.label != "project" for s in index.sources):
            print("  (no .lake/packages here: run 'lake build' or 'lake exe cache get' so Mathlib's sources can be searched)")
    if cfg["explanations"].exists():
        st = json.loads(cfg["explanations"].read_text())
        done = sum(1 for k in bp.nodes if st.get("nodes", {}).get(k, {}).get("lay"))
        print(f"Explained so far: {done} of {len(bp.nodes)}.")
    if bp.problems:
        print(f"\n{len(bp.problems)} issue(s) in the blueprint markup:")
        for p in bp.problems:
            print("  -", p)
    if a.json:
        Path(a.json).write_text(json.dumps(bp.to_dict(), indent=1, ensure_ascii=False))
        print(f"\nFull graph written to {a.json}")


def pick_backend(cfg, a):
    provider = getattr(a, "provider", None) or cfg["provider"]
    via = getattr(a, "via", None) or cfg["via"]
    try:
        ch = choose(provider, via, exes=cfg["exes"])
    except BackendError as e:
        sys.exit(str(e))
    model = getattr(a, "model", None) or cfg["models"][ch.kind]
    try:
        backend = make_backend(ch.kind, model, exes=cfg["exes"], timeout=cfg["timeout"])
    except ImportError as e:
        sys.exit(f"{NAMES[ch.kind]} needs a Python package that is missing: {e}")
    return ch, backend


def cmd_backends(a):
    cfg = load_config(Path(a.config)) if Path(a.config).exists() else dict(
        exes={}, provider="auto", via="auto", models=dict(DEFAULT_MODELS), timeout=600)
    print("Ways of calling a model, in the order greenprint tries them:")
    for k in ("claude-api", "openai-api", "claude-cli", "codex-cli"):
        ok, why = availability(k, exes=cfg["exes"])
        m = cfg["models"].get(k) or "the CLI's default model"
        print(f"  {'yes' if ok else ' no'}  {NAMES[k]:<16} {why}  [model: {m}]")
    try:
        ch = choose(getattr(a, "provider", None) or cfg["provider"], getattr(a, "via", None) or cfg["via"], exes=cfg["exes"])
        print(f"\nWith provider={getattr(a, 'provider', None) or cfg['provider']}, via={getattr(a, 'via', None) or cfg['via']}: "
              f"greenprint explain would use the {NAMES[ch.kind]}.")
        if ch.kind.endswith("cli"):
            print("A CLI being installed doesn't prove it is signed in; the first call will tell.")
    except BackendError as e:
        print("\n" + str(e))


def cmd_explain(a):
    cfg = load_config(Path(a.config))
    bp = parsed(cfg)
    if a.dry_run:
        backend, kind = DryRunBackend(Path(a.dry_run)), "dry-run"
    elif a.answers:
        from .llm import FolderBackend
        backend, kind = FolderBackend(a.answers), "answers"
        backend.label = f"answers in {a.answers}"
        print(f"Working from {a.answers}: prompts are written there, answers are read back from it.")
    else:
        ch, backend = pick_backend(cfg, a)
        kind = ch.kind
        print(f"Using the {NAMES[kind]} ({ch.reason}): {backend.label}.")
    workers = a.workers or cfg["workers"] or getattr(backend, "default_workers", 4)
    ex = Explainer(bp, cfg["explanations"], backend, audience=cfg["audience"], language=cfg["language"],
                   purpose=cfg["purpose"],
                   workers=workers, force=a.force, figures=cfg["figures"] and not a.no_figures,
                   redo=[p for group in (a.redo or ()) for p in group])
    if not a.dry_run and not a.answers and not a.yes:
        todo = sum(1 for k, n in bp.nodes.items() if ex.again("nodes") or ex.store["nodes"].get(k, {}).get("src") != n.digest())
        print(f"{todo} of {len(bp.nodes)} results need (re)writing; a full run from scratch makes about "
              f"{ex.estimate()} calls{' (each CLI call takes several seconds)' if kind.endswith('cli') else ''}.")
        if input("Go ahead? [y/N] ").strip().lower() not in ("y", "yes"):
            sys.exit("Stopped.")
    try:
        ex.run(chapters=a.chapters or cfg["chapters"])
    except BackendError:
        sys.exit(1)
    if not a.dry_run:
        print(f"Explanations saved to {cfg['explanations']}. Edit them freely: edited text is never overwritten.")


def cmd_links(a):
    cfg = load_config(Path(a.config))
    bp = parsed(cfg)
    index = LeanIndex(cfg["repo_dir"], cfg["repo_url"], cfg["commit"], overrides={} if a.refresh else cfg["lean_overrides"])
    names = sorted({nm for x in bp.nodes.values() for nm in x.lean})
    out = {nm: {k: v for k, v in index.resolve(nm).items() if k not in ("name", "saved") and v} for nm in names}
    for nm in names:
        out[nm].setdefault("url", None)
    path = Path(a.output) if a.output else cfg["lean_links_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    ok = sum(1 for v in out.values() if v["url"])
    print(f"Wrote {path}: {ok} of {len(names)} Lean names linked. Edit it to fix or add links "
          f"(\"url\": null shows the name without a link); commit it so builds without .lake keep the links.")


def cmd_build(a):
    cfg = load_config(Path(a.config))
    bp = parsed(cfg)
    expl = Path(a.explanations) if getattr(a, "explanations", None) else cfg["explanations"]
    if expl.exists():
        store = json.loads(expl.read_text())
    else:
        store = {}
        print(f"Note: no explanations at {expl}, so the page will show the blueprint's own text only "
              "(run greenprint explain, or point [output] explanations in greenprint.toml at the file).")
    out = Path(a.output) if a.output else cfg["page"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_page(bp, store, cfg), encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB). Open it in a browser, or publish it with the blueprint.")


def cmd_blueprint(a):
    from .blueprint import SkeletonError, Writer, analyse, load_skeleton, write_latex
    from .llm import FolderBackend
    try:
        sk = load_skeleton(Path(a.skeleton))
        if a.lean_root:
            sk["root"] = Path(a.lean_root).resolve()
        decls, deps, rep = analyse(sk)
    except (SkeletonError, OSError, ValueError, KeyError) as e:
        raise SystemExit(f"Could not read the skeleton: {e}")
    out = Path(a.output)
    if a.analyse_only:
        print("\n".join(rep.lines()))
        return
    purpose = (load_config(Path(a.config)).get("purpose", PURPOSE) if Path(a.config).exists() else PURPOSE)
    if a.answers:
        backend = checker = FolderBackend(a.answers)
        print(f"Answers are read from {a.answers}/answers; missing prompts are written to {a.answers}/prompts.")
    else:
        cfg = load_config(Path(a.config)) if Path(a.config).exists() else {"provider": "auto", "via": "auto",
                                                                           "models": {}, "cli": {}}
        choice = choose(a.provider or cfg["provider"], a.via or cfg["via"], exes=cfg["cli"])
        backend = checker = make_backend(choice.kind, a.model or cfg["models"].get(choice.kind), exes=cfg["cli"])
        print(f"Using {NAMES[choice.kind]} ({choice.reason}).")
    store = Path(a.store) if a.store else out.parent / "blueprint-store.json"
    w = Writer(sk, store, backend, checker, force=a.force, purpose=purpose)
    try:
        w.run(decls, deps, rep)
    except SkeletonError as e:
        raise SystemExit(str(e))
    if w.pending:
        print(f"{len(w.pending)} prompt(s) are waiting for an answer in {a.answers}/prompts "
              f"(answer each in {a.answers}/answers/<same name>.json, then run this again).")
        return
    files = write_latex(sk, decls, deps, w.store, out)
    print("\n".join(rep.lines()))
    if w.refused:
        print(f"The provider declined {len(w.refused)} request(s), left out of the blueprint: {', '.join(w.refused)}. "
              "Run again to retry them (perhaps with --model), or answer them by hand with --answers.")
    if w.unusable:
        print(f"{len(w.unusable)} answer(s) could not be read, left out: {', '.join(w.unusable)}. Run again to retry them.")
    print(f"Wrote {len(files)} files under {out}. Next: greenprint init {out / 'web.tex'}")


def cmd_skeleton(a):
    import json as _json
    from .leanscan import Project
    from .fetch import FetchError, resolve
    from .skeleton import build as build_skeleton
    try:
        root, url, commit, sub = resolve(a.lean_root, a.cache)
    except FetchError as e:
        raise SystemExit(str(e))
    root = Path(root)
    if url and not a.repo_url:
        a.repo_url = url
    if commit and not a.commit:
        a.commit = commit
    if sub and not a.folder:
        print(f"Reading {sub} of {url} at {commit[:9]}. Declarations used from elsewhere in the "
              f"repository will not be found; name wider folders with --folder to reach them.")
    if a.from_blueprint:
        from .frombp import skeleton_from_blueprint
        if is_site(a.from_blueprint):
            try:
                bp = read_site(a.from_blueprint)
            except SiteError as e:
                raise SystemExit(f"Could not read the blueprint: {e}")
        elif Path(a.from_blueprint).is_file():
            bp = parse_blueprint(Path(a.from_blueprint))
        else:
            raise SystemExit(f"Blueprint entry file not found: {a.from_blueprint}")
        sk, missing = skeleton_from_blueprint(bp, root, Path(a.output), a.repo_url or "", a.commit or "")
        Path(a.output).write_text(_json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        n = sk["nodes"]
        print(f"{len(n)} nodes in {len(sk['chapters'])} chapter(s), {len(sk['edges'])} edges; "
              f"{sum(1 for x in n if x.get('decl'))} with Lean names, "
              f"{sum(1 for x in n if x.get('mathlib'))} in Mathlib.")
        if missing:
            print(f"{len(missing)} Lean name(s) not found in {root} or its .lake/packages: {', '.join(missing)}")
        print(f"Wrote {a.output}. Next: greenprint blueprint {a.output} --analyse-only  (no model), "
              f"then without --analyse-only to check every statement.")
        return
    if not a.main:
        raise SystemExit("Name the main theorem(s) with --main, or give an existing blueprint with --from-blueprint")
    print(f"Scanning the Lean files under {root} ...")
    project = Project(root, a.folder or None)
    try:
        sk = build_skeleton(project, a.main, size=a.size, pins=a.pin or (), title=a.title or "",
                            doc_source="docstrings", undocumented=a.undocumented,
                            lean={"root": os.path.relpath(root.resolve(), Path(a.output).resolve().parent),
                                  "repo_url": a.repo_url or "", "commit": a.commit or ""})
    except ValueError as e:
        raise SystemExit(str(e))
    sk["sources"] = [{"id": "docstrings", "title": "docstrings of the Lean code", "authority": "author",
                      "licence": a.licence or "", "reuse": "quote" if a.licence else "paraphrase"}]
    Path(a.output).write_text(_json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(project.decls)} declarations, {sk['stats']['closure']} below the main theorem(s); "
          f"chose {len(sk['nodes'])} nodes in {len(sk['chapters'])} chapter(s), {len(sk['edges'])} edges.")
    print(f"Wrote {a.output}. Edit chapters, titles and sources if you like, then: greenprint blueprint {a.output}")


def _parts(value: str) -> list[str]:
    """One part of the explanations, or several separated by commas."""
    out = [v.strip() for v in value.split(",") if v.strip()]
    bad = [v for v in out if v not in PARTS]
    if bad or not out:
        raise argparse.ArgumentTypeError(
            f"invalid choice: {', '.join(bad) or value!r} (choose from {', '.join(PARTS)})")
    return out


def build_parser():
    ap = argparse.ArgumentParser(prog="greenprint", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", "--version", action="version", version=f"greenprint {__version__}",
                    help="print greenprint's version and exit")
    ap.add_argument("-c", "--config", default="greenprint.toml", help="config file (default: greenprint.toml)")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-c", "--config", default=argparse.SUPPRESS, help="config file (default: greenprint.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", parents=[common], help="write a greenprint.toml")
    p.add_argument("entry", nargs="?", help="the blueprint: a published site (URL or folder), or LaTeX like blueprint/src/web.tex")
    p.add_argument("--force", action="store_true")
    p.set_defaults(f=cmd_init)
    p = sub.add_parser("check", parents=[common], help="parse the blueprint and report")
    p.add_argument("--json", help="also write the parsed graph to this file")
    p.set_defaults(f=cmd_check)
    p = sub.add_parser("backends", parents=[common], help="show which ways of calling a model are available")
    p.add_argument("--provider", choices=["auto", "claude", "codex"])
    p.add_argument("--via", choices=["auto", "api", "cli"])
    p.set_defaults(f=cmd_backends)
    p = sub.add_parser("explain", parents=[common], help="draft the plain-language layers with Claude or Codex")
    p.add_argument("--force", action="store_true", help="redo machine-written text too (human edits are still kept)")
    p.add_argument("--redo", action="append", type=_parts, metavar="PART",
                   help="rewrite only this part's machine-written text, e.g. --redo story "
                        f"(one of {', '.join(PARTS)}; repeat, or separate with commas; "
                        "human edits are still kept)")
    p.add_argument("--dry-run", metavar="DIR", help="write the prompts to DIR instead of calling the model")
    p.add_argument("--answers", metavar="DIR",
                   help="work from a folder instead of a model: each prompt is written to DIR/prompts/<key>.md "
                        "and its answer read from DIR/answers/<key>.json, as for 'greenprint blueprint'")
    p.add_argument("--provider", choices=["auto", "claude", "codex"], help="which model family (default from config: auto)")
    p.add_argument("--via", choices=["auto", "api", "cli"], help="API or local CLI (default: API if a key is set)")
    p.add_argument("--model", help="model for the chosen backend")
    p.add_argument("--workers", type=int, help="parallel calls (default: 4 for APIs, 2 for CLIs)")
    p.add_argument("--chapters", choices=["sections", "llm"])
    p.add_argument("--no-figures", action="store_true", help="don't draw illustrations for the story")
    p.add_argument("-y", "--yes", action="store_true", help="don't ask before calling the model")
    p.set_defaults(f=cmd_explain)
    p = sub.add_parser("links", parents=[common], help="save the source links of the blueprint's Lean names to a file")
    p.add_argument("-o", "--output")
    p.add_argument("--refresh", action="store_true", help="ignore the existing links file and search again")
    p.set_defaults(f=cmd_links)
    p = sub.add_parser("skeleton", help="choose the milestones of a Lean project and write a skeleton for 'blueprint'")
    p.add_argument("lean_root", help="the Lean project: a folder, or a GitHub URL (which may point inside the repository)")
    p.add_argument("--main", action="append", metavar="NAME",
                   help="full name of a main theorem (repeat for several)")
    p.add_argument("--from-blueprint", metavar="ENTRY",
                   help="take the nodes from an existing blueprint (web.tex, or a published site) instead, "
                        "to check it against the code")
    p.add_argument("--folder", action="append", help="only scan this subfolder (repeat for several)")
    p.add_argument("--size", type=int, default=60, help="about how many nodes (default 60)")
    p.add_argument("--pin", action="append", metavar="NAME", help="always include this declaration")
    p.add_argument("--undocumented", type=int, default=400,
                   help="an undocumented declaration needs this many declarations below it to be chosen")
    p.add_argument("--title")
    p.add_argument("--repo-url")
    p.add_argument("--commit")
    p.add_argument("--licence", help="licence of the code (its docstrings are quoted only if one is given)")
    p.add_argument("--cache", default=".greenprint-cache",
                   help="where to clone, when the Lean project is given as a GitHub URL")
    p.add_argument("-o", "--output", default="skeleton.json")
    p.set_defaults(f=cmd_skeleton)
    p = sub.add_parser("blueprint", help="write a leanblueprint blueprint for a Lean project, from a skeleton")
    p.add_argument("skeleton", help="skeleton JSON: nodes tied to Lean declarations, edges, texts (see README)")
    p.add_argument("-o", "--output", default="blueprint/src", help="folder for the LaTeX (default blueprint/src)")
    p.add_argument("--lean-root", help="the Lean project's folder, if not the one the skeleton names")
    p.add_argument("--store", help="where to keep the model's answers (default: next to the output)")
    p.add_argument("--answers", help="read answers from this folder instead of calling a model; "
                                     "missing prompts are written to its prompts/ subfolder")
    p.add_argument("--analyse-only", action="store_true", help="only check the skeleton against the Lean code")
    p.add_argument("--provider", choices=["auto", "claude", "codex"])
    p.add_argument("--via", choices=["auto", "api", "cli"])
    p.add_argument("--model")
    p.add_argument("--force", action="store_true", help="rewrite answers whose prompt changed")
    p.set_defaults(f=cmd_blueprint)

    p = sub.add_parser("build", parents=[common], help="write the HTML page")
    p.add_argument("-o", "--output")
    p.add_argument("--explanations", help="explanations file to use instead of the one greenprint.toml names")
    p.set_defaults(f=cmd_build)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
