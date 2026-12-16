"""A skeleton from an existing blueprint, so that `greenprint blueprint` can check it against the code.

The blueprint (leanblueprint LaTeX, a published leanblueprint site or a Verso site) gives the nodes,
their text, their `\\lean{...}` names, their `\\uses` and what they claim about the formalisation
(`\\leanok`, `\\mathlibok`). Each Lean name is looked up in the project and in the packages it was
built with (`.lake/packages`: Mathlib, Batteries, ...), by reading the source, to find its file and
line. The text is kept as written ("given"), the graph is the authors', and the claims are kept so
that the analysis can compare them with the code.
"""
from __future__ import annotations

import re
from pathlib import Path

from .leanscan import scan_file
from .parse import Blueprint

KIND = {"theorem": "theorem", "proposition": "proposition", "lemma": "lemma", "corollary": "corollary",
        "definition": "definition"}


def lean_files(root: Path) -> list[tuple[Path, str]]:
    """(path, path relative to root) of the project's Lean files and those of its packages."""
    out = []
    for p in sorted(root.rglob("*.lean")):
        parts = p.relative_to(root).parts
        if ".lake" in parts and not (len(parts) > 3 and parts[:2] == (".lake", "packages")):
            continue                                  # build outputs, not sources
        if any(x in ("build", ".git") for x in parts):
            continue
        out.append((p, p.relative_to(root).as_posix()))
    return out


def locate(root: Path, names: set[str], log=print) -> dict[str, dict]:
    """Where each full Lean name is declared: {"file", "line", "end", "package"}."""
    want_last: dict[str, set[str]] = {}
    for n in names:
        want_last.setdefault(n.split(".")[-1], set()).add(n)
    pat = re.compile(r"(?<![\w.'])(" + "|".join(sorted(map(re.escape, want_last), key=len, reverse=True)) +
                     r")(?![\w'₀-₉])") if want_last else None
    found: dict[str, dict] = {}
    files = lean_files(root)
    log(f"Looking up {len(names)} Lean names in {len(files)} files ...")
    for p, rel in files:
        if pat is None or len(found) == len(names):
            break
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not pat.search(text):
            continue
        for d in scan_file(p, rel):
            if d.name in names and d.name not in found:
                parts = rel.split("/")
                pkg = parts[2] if parts[:2] == [".lake", "packages"] else None
                found[d.name] = {"file": rel, "line": d.line, "end": d.end, "package": pkg}
    return found


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()[:40] or "chapter"


def skeleton_from_blueprint(bp: Blueprint, root: Path, out: Path, repo_url: str = "", commit: str = "",
                            log=print) -> tuple[dict, list[str]]:
    """The skeleton, and the Lean names that were not found."""
    import os
    nodes_in = sorted(bp.nodes.values(), key=lambda n: n.order)
    names = {nm for n in nodes_in for nm in n.lean}
    where = locate(root, names, log)
    chapters, ids = [], {}
    for n in nodes_in:
        t = n.chapter or "Results"
        if t not in ids:
            cid = slug(t)
            while cid in {c["id"] for c in chapters}:
                cid += "-2"
            ids[t] = cid
            chapters.append({"id": cid, "title": re.sub(r"\$[^$]*\$", "", t).strip() or t, "title_tex": t,
                             "intro": ""})           # given (empty): no model writes chapter introductions
    nodes, edges, missing = [], [], []
    for n in nodes_in:
        node = {"id": n.id, "chapter": ids[n.chapter or "Results"], "kind": KIND.get(n.kind, "lemma"),
                "given": {"source": "blueprint", "title": n.name or "", "statement": n.statement,
                          "proof": n.proof or ""},
                "claims": {"statement": n.stmt_ok, "proof": n.proof_ok, "mathlib": n.mathlib_ok}}
        decls = []
        for nm in n.lean:
            w = where.get(nm)
            if w is None:
                missing.append(nm)
                decls.append({"decl": nm})
            else:
                decls.append({"decl": nm, "file": w["file"], "line": w["line"], "end": w["end"],
                              "package": w["package"]})
        if decls:
            node.update(decls[0])
            if decls[0].get("package") == "mathlib":
                node["mathlib"] = True
            if decls[1:]:
                node["also"] = decls[1:]
        nodes.append(node)
        edges += [{"from": n.id, "to": t, "kind": "statement"} for t in n.uses if t in bp.nodes and t != n.id]
        edges += [{"from": n.id, "to": t, "kind": "proof"} for t in n.proof_uses
                  if t in bp.nodes and t != n.id and t not in n.uses]
    macro_lines = []
    for name, body in sorted(bp.macros.items()):
        args = max([int(k) for k in re.findall(r"#(\d)", body)] or [0])
        # \providecommand first, so that \renewcommand works whether or not LaTeX already has the name
        macro_lines.append(f"\\providecommand{{{name}}}{{}}\\renewcommand{{{name}}}" + (f"[{args}]" if args else "")
                           + "{" + body + "}")
    sk = {
        "schema": "greenprint-skeleton/1",
        "title": bp.title or "Blueprint",
        "home": bp.home or "",
        "graph": "authors",
        "from_blueprint": True,
        "macros": "\n% the blueprint's own macros\n" + "\n".join(macro_lines) + "\n" if macro_lines else "",
        "notice": "",
        "lean": {"root": os.path.relpath(Path(root).absolute(), Path(out).absolute().parent),
                 "repo_url": repo_url or (bp.github or ""), "commit": commit},
        "sources": [{"id": "blueprint", "title": "the project's blueprint", "authority": "author",
                     "licence": "", "reuse": "quote"}],
        "chapters": chapters,
        "nodes": nodes,
        "edges": edges,
        "fragments": [],
    }
    return sk, sorted(set(missing))
