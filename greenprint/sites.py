"""Read a *published* blueprint (a website, online or in a local folder) into a Blueprint.

Two formats are understood:

* leanblueprint / plasTeX (PatrickMassot/leanblueprint): ``index.html`` with a table of
  contents, one HTML page per chapter or section, theorem-like blocks
  (``<div class="lemma_thmwrapper" id="label">``) and ``dep_graph_document.html``, whose
  embedded Graphviz source holds every dependency and the formalisation colours.
* Verso Blueprint (leanprover/verso-blueprint): the site's ``-verso-data/blueprint-manifest.json``
  (labels, kinds, titles, statement/proof uses, Lean declarations, links) and
  ``-verso-data/blueprint-html-cache.json`` (rendered statement and proof bodies).
  Verso documents these files as private to each build, so the reader checks the schema
  version and says so when it meets one it hasn't been tested with.
"""
from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .htmlfrag import El, parse_html, sanitize, to_text
from .parse import Blueprint, Node

USER_AGENT = "greenprint (https://github.com/; blueprint explainer)"
VERSO_TESTED_SCHEMAS = {11, 31}


# --------------------------------------------------------------- fetching
class Site:
    """A published blueprint at a URL or in a local folder."""

    def __init__(self, where: str | Path, timeout: int = 60):
        self.timeout = timeout
        w = str(where)
        self.remote = bool(re.match(r"https?://", w))
        if self.remote:
            if w.endswith(".html"):
                w = w.rsplit("/", 1)[0] + "/"
            self.base = w if w.endswith("/") else w + "/"
        else:
            p = Path(w)
            self.base = p.parent if p.suffix == ".html" else p
        self._cache: dict[str, str | None] = {}

    def __str__(self):
        return str(self.base)

    def url(self, rel: str) -> str:
        return urllib.parse.urljoin(self.base, rel) if self.remote else str(Path(self.base) / rel)

    def get(self, rel: str, required: bool = True) -> str | None:
        if rel in self._cache:
            text = self._cache[rel]
        else:
            text = self._fetch(rel)
            self._cache[rel] = text
        if text is None and required:
            raise SiteError(f"could not read {self.url(rel)}")
        return text

    def _fetch(self, rel: str) -> str | None:
        if not self.remote:
            f = Path(self.base) / rel.split("#")[0]
            if f.is_dir():
                f = f / "index.html"
            return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None
        req = urllib.request.Request(self.url(rel), headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ssl.create_default_context()) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise SiteError(f"{self.url(rel)}: HTTP {e.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SiteError(f"{self.url(rel)}: {getattr(e, 'reason', e)}")


class SiteError(RuntimeError):
    pass


def detect(site: Site) -> str:
    """'verso' or 'plastex' (raises SiteError if neither)."""
    if site.get("-verso-data/blueprint-manifest.json", required=False):
        return "verso"
    index = site.get("index.html", required=False) or site.get("", required=False)
    if index and ("_thmwrapper" in index or "dep_graph" in index or 'class="toc"' in index):
        return "plastex"
    if index is None:
        raise SiteError(f"nothing at {site.url('index.html')}")
    raise SiteError(f"{site} doesn't look like a leanblueprint or Verso Blueprint site. "
                    "Point at the blueprint's own page (often …/blueprint/), not the project home page.")


def read_site(where: str | Path) -> Blueprint:
    site = Site(where)
    kind = detect(site)
    bp = read_verso(site) if kind == "verso" else read_plastex(site)
    bp.source_kind, bp.source = kind, str(site)
    return bp


def _finish(nodes: dict[str, Node], problems: list) -> None:
    missing: dict[str, list] = {}
    for n in nodes.values():
        for key in ("uses", "proof_uses"):
            kept = []
            for u in getattr(n, key):
                if u in nodes and u != n.id:
                    kept.append(u)
                elif u not in nodes:
                    missing.setdefault(u, []).append(n.id)
            setattr(n, key, list(dict.fromkeys(kept)))
        n.deps = sorted(set(n.uses) | set(n.proof_uses), key=lambda k: nodes[k].order)
    for u, users in missing.items():
        users = list(dict.fromkeys(users))
        problems.append(f"{u} is used by {len(users)} result{'s' if len(users) > 1 else ''} "
                        f"({', '.join(users[:3])}{', …' if len(users) > 3 else ''}) but is not a result of this blueprint")
    for n in nodes.values():
        n.used_by = sorted((m.id for m in nodes.values() if n.id in m.deps), key=lambda k: nodes[k].order)


# ---------------------------------------------------------- leanblueprint
_ID = r'(?:"((?:[^"\\]|\\.)+)"|([A-Za-z_\x80-\uffff][\w.\x80-\uffff]*|-?\d+(?:\.\d+)?))'   # DOT: quoted or bare
DOT_NODE = re.compile(r'(?:^|[;{\s])' + _ID + r'\s*\[([^\]]*)\]')
DOT_EDGE = re.compile(_ID + r'\s*->\s*' + _ID + r'\s*(\[[^\]]*\])?')


def _dot_attr(attrs: str, name: str) -> str | None:
    m = re.search(r'(?:^|[,\s])' + name + r'\s*=\s*("([^"]*)"|[^,\s\]]+)', attrs)
    if not m:
        return None
    return m.group(2) if m.group(2) is not None else m.group(1)


def read_plastex(site: Site) -> Blueprint:
    problems: list[str] = []
    index = parse_html(site.get("index.html", required=False) or site.get(""))
    h1 = index.find(tag="h1")
    title_el = index.find(tag="title")
    title = (h1.text() if h1 else title_el.text() if title_el else "").strip() or None

    # table of contents: chapter / section of every page, in reading order
    toc = index.find(tag="nav", cls="toc") or index
    pages: list[str] = []
    where: dict[str, tuple[str | None, str | None]] = {}
    graphs: list[str] = []

    def walk(ul, chapter=None, depth=0):
        for li in [c for c in ul.children if isinstance(c, El) and c.tag == "li"]:
            a = next((c for c in li.children if isinstance(c, El) and c.tag == "a"), None)
            if a is None:
                continue
            href = (a.attrs.get("href") or "").split("#")[0]
            entry = a.find(cls="toc_entry")
            name = re.sub(r"\s+", " ", (entry or a).text()).strip()
            if "dep_graph" in href:
                graphs.append(href)
                continue
            if not href or re.match(r"https?:", href):
                continue
            ch = name if depth == 0 else chapter
            sec = None if depth == 0 else name
            if href not in where:
                pages.append(href)
                where[href] = (ch, sec)
            sub = next((c for c in li.children if isinstance(c, El) and c.tag == "ul"), None)
            if sub is not None:
                walk(sub, ch, depth + 1)
    top = toc.find(tag="ul")
    if top is not None:
        walk(top)
    if not pages:                                   # single-page blueprint
        pages, where = ["index.html"], {"index.html": (title, None)}
    for a in index.find_all(tag="a"):
        href = (a.attrs.get("href") or "").split("#")[0]
        if "dep_graph" in href and href not in graphs:
            graphs.append(href)

    # dependency graph(s): edges and formalisation colours
    statement_edges, proof_edges, colours = {}, {}, {}
    for g in graphs or ["dep_graph_document.html"]:
        text = site.get(g, required=False)
        if not text:
            continue
        m = re.search(r"renderDot\(\s*`(.*?)`\s*\)", text, re.S)
        dot = m.group(1) if m else ""
        for qa, ba, qb, bb, attrs in DOT_EDGE.findall(dot):
            a, b = qa or ba, qb or bb
            target = statement_edges if attrs and "dashed" in attrs else proof_edges
            target.setdefault(b, []).append(a)
        for qn, bn, attrs in DOT_NODE.findall(DOT_EDGE.sub(" ", dot)):
            name = qn or bn
            if name in ("graph", "node", "edge"):
                continue
            colours[name] = dict(color=_dot_attr(attrs, "color"), fill=_dot_attr(attrs, "fillcolor"),
                                 shape=_dot_attr(attrs, "shape"))
    if not graphs:
        problems.append("no dependency graph page found; dependencies come from each result's 'Uses' list only")

    def label_of(href: str) -> str | None:
        if "#" not in href or re.match(r"https?:", href):
            return None
        return urllib.parse.unquote(href.split("#", 1)[1]) or None

    nodes: dict[str, Node] = {}
    raw_refs: dict[str, tuple[El, El | None]] = {}
    order = 0
    dochome = None
    for page in pages:
        text = site.get(page, required=False)
        if text is None:
            problems.append(f"page {page} listed in the table of contents could not be read")
            continue
        doc = parse_html(text)
        chapter, section = where[page]
        for w in doc.find_all(cls_re=r"[A-Za-z]+_thmwrapper"):
            label = w.attrs.get("id")
            kind = next(c[:-len("_thmwrapper")] for c in w.classes if c.endswith("_thmwrapper"))
            if not label or label in nodes:
                continue
            head = w.find(cls_re=r"\w+_thmheading")
            name_el = w.find(cls_re=r"\w+_thmtitle")
            extras = w.find(cls="thm_header_extras")
            uses, lean, lean_urls = [], [], {}
            for modal in w.find_all(cls="modal-content"):
                h = modal.find(tag="h1")
                heading = h.text().strip().lower() if h else ""
                if heading == "uses":
                    uses += [x for x in (label_of(a.attrs.get("href", "")) for a in modal.find_all(tag="a")) if x]
                elif heading.startswith("lean"):
                    for a in modal.find_all(tag="a"):
                        lean.append(a.text().strip())
                        href = a.attrs.get("href", "")
                        if re.match(r"https?://", href):
                            lean_urls[a.text().strip()] = href
                        hm = re.match(r"(https?://.*?)/+find/", a.attrs.get("href", ""))
                        if hm and not dochome:
                            dochome = hm.group(1) + "/"
            content = w.find(cls_re=r"\w+_thmcontent")
            proof = w.next_element()
            proof = proof if proof is not None and "proof_wrapper" in proof.classes else None
            proof_uses = []
            if proof is not None:
                for modal in proof.find_all(cls="modal-content"):
                    h = modal.find(tag="h1")
                    if h and h.text().strip().lower() == "uses":
                        proof_uses += [x for x in (label_of(a.attrs.get("href", "")) for a in modal.find_all(tag="a")) if x]
            col = colours.get(label, {})
            border, fill = (col.get("color") or "").lower(), (col.get("fill") or "").upper()
            check = bool(extras and "✓" in extras.text())
            nodes[label] = Node(
                id=label, kind=kind, name=(name_el.text().strip() if name_el else None),
                chapter=chapter, section=section, order=order, statement="", proof=None, lean=lean,
                stmt_ok=check or border in ("green", "darkgreen"),
                proof_ok=fill in ("#9CEC8B", "#1CAC78") or border == "darkgreen",
                mathlib_ok=border == "darkgreen", not_ready=border in ("orange", "#ffaa33", "#ffa500"),
                uses=uses + statement_edges.get(label, []), proof_uses=proof_uses + proof_edges.get(label, []),
                proof_refs=[])
            nodes[label].number = head.find(cls_re=r"\w+_thmlabel").text().strip() if head and head.find(cls_re=r"\w+_thmlabel") else None
            nodes[label].lean_urls = lean_urls
            raw_refs[label] = (content, proof)
            order += 1

    # statement/proof HTML: sanitized, links to other results kept as references
    def ref_of(href):
        lab = label_of(href)
        return lab if lab in nodes else None
    for label, (content, proof) in raw_refs.items():
        n = nodes[label]
        n.statement_html = sanitize(content, ref_of) if content is not None else ""
        n.statement = to_text(n.statement_html)
        if proof is not None:
            body = proof.find(cls="proof_content") or proof
            n.proof_html = sanitize(body, ref_of)
            n.proof = to_text(n.proof_html)
            # results the proof refers to (\\ref) count as dependencies, as with the LaTeX source
            n.proof_refs = [x for x in re.findall(r'data-ref="([^"]*)"', n.proof_html) if x != label]
            n.proof_uses += n.proof_refs
    _finish(nodes, problems)
    if not nodes:
        problems.append("no theorem-like blocks found in the pages listed by the table of contents")
    return Blueprint(title=title, nodes=nodes, macros={}, bib={}, github=None, dochome=dochome, home=None,
                     problems=problems)


# ------------------------------------------------------------ Verso Blueprint
def _verso_math(el: El) -> None:
    """Turn Verso's <code class="… math inline|display">TeX</code> into \\(TeX\\) / \\[TeX\\]."""
    for c in list(el.iter()):
        if c.tag == "code" and any("math" in k for k in c.classes):
            tex = c.text()
            display = "display" in c.classes or "block" in c.classes
            c.tag, c.attrs = "span", {}
            c.children = [("\\[" + tex + "\\]") if display else ("\\(" + tex + "\\)")]


def _label(x) -> str:
    """A Lean Name as JSON -> plain text: «lemma:foo-bar» -> lemma:foo-bar (Lean quotes unusual names)."""
    if isinstance(x, dict):                         # defensive: some Name encodings
        x = x.get("name") or x.get("label") or json.dumps(x)
    return str(x).replace("«", "").replace("»", "")


def _use_labels(uses) -> list[str]:
    out = []
    for u in uses or []:
        out.append(_label(u.get("label") if isinstance(u, dict) else u))
    return out


def _decls(code) -> list[dict]:
    """Lean declarations attached to a Verso node: {name, url, status} with status
    'proved' | 'missing' | 'axiomLike' | 'incomplete' | None (not recorded)."""
    out = []
    if not isinstance(code, dict):
        return out

    def status(v):
        if isinstance(v, str):
            return v
        if isinstance(v, dict) and v:
            return next(iter(v))
        return None
    for d in code.get("externalDecls") or []:
        if isinstance(d, dict) and (d.get("canonical") or d.get("written")):
            st = status(d.get("provedStatus"))
            if d.get("present") is False:
                st = "missing"
            out.append(dict(name=_label(d.get("canonical") or d.get("written")),
                            url=d.get("sourceHref?") or d.get("sourceHref"), status=st))
    lit = code.get("literateDeclarations") or {}
    for d in (lit.get("definedDefs") or []) + (lit.get("definedTheorems") or []):
        if isinstance(d, dict) and d.get("name"):
            loc = ((d.get("sourceLocation") or {}).get("location") or {})
            out.append(dict(name=_label(d["name"]), url=loc.get("href"), status=status(d.get("provedStatus"))))
    seen, uniq = set(), []
    for d in out:
        if d["name"] not in seen:
            seen.add(d["name"])
            uniq.append(d)
    return uniq


FORMALISED = {"waiting", "linked", "complete"}     # Verso standings: local Lean checks pass


def _standing_ok(v):
    """A Verso Validation.Standing -> True (formalised) / False / None (no realization for this role)."""
    if v is None:
        return None
    return str(v) in FORMALISED


def read_verso(site: Site) -> Blueprint:
    problems: list[str] = []
    try:
        manifest = json.loads(site.get("-verso-data/blueprint-manifest.json"))
    except ValueError as e:
        raise SiteError(f"the Verso manifest is not valid JSON: {e}")
    if "manifest" in manifest and "previews" not in manifest:      # test-fixture wrapper
        manifest = manifest["manifest"]
    version = manifest.get("vbpInternalSchemaVersion")
    if version not in VERSO_TESTED_SCHEMAS:
        problems.append(f"Verso Blueprint data schema {version} (greenprint was written against "
                        f"{sorted(VERSO_TESTED_SCHEMAS)}); if anything looks wrong, please report it")
    cache_text = site.get("-verso-data/blueprint-html-cache.json", required=False)
    cache = {}
    if cache_text:
        try:
            cache = {e["key"]: e.get("html", "") for e in json.loads(cache_text).get("entries", []) if "key" in e}
        except (ValueError, AttributeError, TypeError):
            problems.append("the Verso HTML cache could not be read; statements will be missing")
    else:
        problems.append("no -verso-data/blueprint-html-cache.json; statements will be missing")

    blocks: dict[str, dict] = {}
    order_of: dict[str, int] = {}
    authored: dict[str, str] = {}          # Lean-name spelling of a label -> label as written
    lean_targets: set[str] = set()         # labels of Lean declaration previews
    for e in manifest.get("previews", []):
        if e.get("targetKind") == "leanDecl":
            lean_targets.add(_label(e.get("label")))
        if e.get("targetKind") != "block":
            continue
        lab = e.get("authoredLabel") or _label(e.get("label"))
        authored[_label(e.get("label"))] = lab
        facet = e.get("facet", "statement")
        blocks.setdefault(lab, {})[facet] = e
        order_of.setdefault(lab, len(order_of))

    # chapter titles: from the site's table of contents (every Verso page starts with the same
    # document heading, so a page's own <h1> is not its chapter title)
    def page_key(href: str) -> str:
        if site.remote and href.startswith(site.base):
            href = href[len(site.base):]
        href = href.split("#")[0].split("?")[0]
        href = re.sub(r"^(\./|/)+", "", href).replace("index.html", "")
        return href.strip("/")

    idx = site.get("index.html", required=False) or site.get("", required=False) or ""
    index_doc = parse_html(idx)
    toc_titles: dict[str, str] = {}
    for a in index_doc.find_all(tag="a"):
        href = a.attrs.get("href") or ""
        if site.remote and re.match(r"https?://", href) and not href.startswith(site.base):
            continue
        key = page_key(href)
        text = re.sub(r"\s+", " ", a.text()).strip()
        text = re.sub(r"^\d+(\.\d+)*\.?\s+", "", text)          # "2. Sphere Packings" -> "Sphere Packings"
        if key and text and key not in toc_titles:
            toc_titles[key] = text

    def chapter_of(href: str | None) -> str | None:
        if not href:
            return None
        key = page_key(href)
        if not key:
            return None
        return toc_titles.get(key) or key.split("/")[-1].replace("-", " ").replace("_", " ")

    def ref_of(href: str):
        frag = href.split("#", 1)[1] if "#" in href else ""
        lab = re.sub(r"--(statement|proof)$", "", urllib.parse.unquote(frag))
        lab = authored.get(lab, lab)
        return lab if lab in blocks else None

    # manifest.nodes: one row per included label, with its captured assessment; a "bodyless"
    # row is a node that has no written statement (stated in Lean only)
    assessments: dict[str, dict] = {}
    bodyless: dict[str, dict] = {}
    for row in manifest.get("nodes", []) or []:
        if not isinstance(row, dict) or "label" not in row:
            continue
        meta = row.get("bodyless") if isinstance(row.get("bodyless"), dict) else None
        lab = (meta or {}).get("authoredLabel") or authored.get(_label(row["label"])) or _label(row["label"])
        authored.setdefault(_label(row["label"]), lab)
        if isinstance(row.get("assessment"), dict):
            assessments[lab] = row["assessment"]
        if lab not in blocks:
            bodyless[lab] = meta or {"label": row["label"]}
            order_of.setdefault(lab, len(order_of))

    # older sites (schema 11, before Verso's captured assessments) record each result's status on
    # the dependency graph instead: statementStatus blocked|ready|formalized|mathlib and proofStatus
    # none|ready|incomplete|formalized|formalizedWithAncestors. A graph node marked unknownRef is
    # a reference Verso could not resolve either, so it is not a result.
    graph_nodes: dict[str, dict] = {}
    on_edges: set[str] = set()
    for g in manifest.get("graphs") or []:
        for e in (g.get("edges") or []) if isinstance(g, dict) else []:
            if isinstance(e, dict):
                on_edges.update(_label(e.get(k)) for k in ("source", "target") if e.get(k) is not None)
    stray: list[str] = []
    for g in manifest.get("graphs") or []:
        for gn in (g.get("nodes") or []) if isinstance(g, dict) else []:
            if not isinstance(gn, dict) or "label" not in gn or (gn.get("warnings") or {}).get("unknownRef"):
                continue
            lab = authored.get(_label(gn["label"])) or _label(gn["label"])
            graph_nodes.setdefault(lab, gn)
            if not assessments and lab not in blocks and lab not in bodyless:
                lean_only = bool((gn.get("warnings") or {}).get("leanOnlyNoStatement"))
                if not (lean_only or gn.get("statementUses") or gn.get("proofUses") or _label(gn["label"]) in on_edges):
                    if lab not in stray:      # no text, no page, no Lean, no dependencies: nothing to show
                        stray.append(lab)
                    continue
                bodyless[lab] = {"label": gn["label"], "kind": gn.get("kind"), "title": gn.get("title"),
                                 "href": gn.get("href"), "statementUses": gn.get("statementUses"),
                                 "proofUses": gn.get("proofUses"),
                                 "leanOnly": bool((gn.get("warnings") or {}).get("leanOnlyNoStatement"))}
                order_of.setdefault(lab, len(order_of))

    if stray:
        problems.append(f"left out {len(stray)} label(s) that appear on the site's graph with no text, page, Lean "
                        f"code or dependencies: {', '.join(stray)}")

    def graph_status(lab: str, n: Node) -> None:
        gn = graph_nodes.get(lab)
        if lab in assessments or not gn or not isinstance(gn.get("statementStatus"), str):
            return
        s, p = gn["statementStatus"], gn.get("proofStatus")
        n.stmt_ok = s in ("formalized", "mathlib")
        n.mathlib_ok = s == "mathlib"
        n.proof_ok = p in ("formalized", "formalizedWithAncestors")
        n.standings = {"graph_statement": s, "graph_proof": p}

    def node_uses(uses, lean_refs):
        out = []
        for u in _use_labels(uses):
            target = authored.get(u, u)
            if target in blocks or target in bodyless:
                out.append(target)
            elif u in lean_targets:
                lean_refs.append(u)          # a dependency on a Lean declaration, not on a node
            else:
                out.append(target)           # reported by _finish
        return out

    nodes: dict[str, Node] = {}
    for lab, facets in sorted(blocks.items(), key=lambda kv: order_of[kv[0]]):
        st, pf = facets.get("statement"), facets.get("proof")
        head = st or pf
        kind = head.get("kind")
        kind = (kind if isinstance(kind, str) else (next(iter(kind)) if isinstance(kind, dict) and kind else "theorem"))
        name = head.get("title")
        caption = " ".join(x for x in (head.get("displayCaption"), head.get("displayLabel")) if x)
        decls = _decls(head.get("codeData")) + (_decls(pf.get("codeData")) if pf else [])
        decls = list({d["name"]: d for d in reversed(decls)}.values())[::-1]
        lean_refs: list[str] = []
        uses = node_uses(head.get("statementUses"), lean_refs)
        proof_uses = node_uses(head.get("proofUses"), lean_refs) + (node_uses(pf.get("proofUses"), lean_refs) if pf else [])
        names = [d["name"] for d in decls]
        # formalisation status, from the declarations' recorded proof status
        stmt_ok = bool(decls) and all(d["status"] != "missing" for d in decls)
        proof_ok = stmt_ok and all(d["status"] == "proved" for d in decls)
        if decls and any(d["status"] is None for d in decls):
            proof_ok = None if stmt_ok else False
        if lab in assessments:                 # the captured assessment is authoritative
            a = assessments[lab]
            stmt_ok = bool(_standing_ok(a.get("statement")))
            proof_ok = _standing_ok(a.get("proof"))
            if proof_ok is None:
                proof_ok = _standing_ok(a.get("implementation"))
        n = Node(id=lab, kind=kind.lower(), name=None if not name or name == caption else name,
                 chapter=chapter_of(head.get("href")), section=head.get("parentTitle"), order=order_of[lab],
                 statement="", proof=None, lean=names,
                 stmt_ok=stmt_ok, proof_ok=proof_ok, mathlib_ok=False, not_ready=False,
                 uses=uses, proof_uses=proof_uses, proof_refs=[])
        n.standings = {k: assessments[lab].get(k) for k in ("statement", "implementation", "proof")} if lab in assessments else {}
        graph_status(lab, n)
        n.lean_urls = {d["name"]: d["url"] for d in decls if d.get("url") and re.match(r"https?://", d["url"])}
        n.lean_refs = list(dict.fromkeys(lean_refs))
        n.number = head.get("displayLabel")
        for facet, e in (("statement", st), ("proof", pf)):
            html_text = cache.get(f"{lab}--{facet}")
            if html_text is None:
                continue
            frag = parse_html(html_text)
            _verso_math(frag)
            clean = sanitize(frag, ref_of)
            if facet == "statement":
                n.statement_html, n.statement = clean, to_text(clean)
            else:
                n.proof_html, n.proof = clean, to_text(clean)
        nodes[lab] = n
    for lab, meta in bodyless.items():
        lean_refs: list[str] = []
        kind = meta.get("kind")
        kind = (kind if isinstance(kind, str) else (next(iter(kind)) if isinstance(kind, dict) and kind else "definition"))
        a = assessments.get(lab, {})
        proof_ok = _standing_ok(a.get("proof"))
        if proof_ok is None:
            proof_ok = _standing_ok(a.get("implementation"))
        n = Node(id=lab, kind=kind.lower(), name=meta.get("title") if meta.get("title") not in (None, lab) else None,
                 chapter=chapter_of(meta.get("href")), section=meta.get("parentTitle"), order=order_of[lab],
                 statement="", proof=None, lean=[_label(meta.get("label", lab))] if _label(meta.get("label", lab)) in lean_targets else [],
                 stmt_ok=bool(_standing_ok(a.get("statement"))) if a else None, proof_ok=proof_ok if a else None,
                 mathlib_ok=False, not_ready=False,
                 uses=node_uses(meta.get("statementUses"), lean_refs), proof_uses=node_uses(meta.get("proofUses"), lean_refs),
                 proof_refs=[])
        n.lean_refs = lean_refs
        n.standings = {k: a.get(k) for k in ("statement", "implementation", "proof")} if a else {}
        graph_status(lab, n)
        if meta.get("leanOnly", True):
            n.statement_html = ('<p><em>The blueprint gives no written statement for this one: '
                                'it is stated in Lean only.</em></p>')
            n.statement = "(no written statement in the blueprint: stated in Lean only)"
        else:
            n.statement_html = '<p><em>The published blueprint has no text for this one.</em></p>'
            n.statement = "(no text in the published blueprint)"
        nodes[lab] = n
    nodes = dict(sorted(nodes.items(), key=lambda kv: kv[1].order))
    _finish(nodes, problems)
    # a node without a page of its own (often a bodyless one) goes in the chapter of its first user
    for n in nodes.values():
        if n.chapter is None:
            users = [nodes[u] for u in n.used_by if nodes[u].chapter]
            if users:
                n.chapter = min(users, key=lambda m: m.order).chapter

    h = index_doc.find(tag="title") or index_doc.find(tag="h1")
    title = re.sub(r"\s+", " ", h.text()).strip() if h else None
    bp = Blueprint(title=title, nodes=nodes, macros={}, bib={}, github=None, dochome=None, home=None,
                   problems=problems)
    prelude = manifest.get("texPrelude") or ""
    if prelude:
        from .parse import parse_macros
        bp.macros = parse_macros(prelude)
    return bp


GITHUB_BLOB = re.compile(r"^(https://github\.com/[^/]+/[^/]+)/blob/([^/]+)/")
LIBRARIES = {"leanprover-community/mathlib4", "leanprover-community/batteries", "leanprover/lean4",
             "leanprover-community/aesop", "leanprover-community/plausible", "leanprover-community/ProofWidgets4"}


def project_from_links(bp: Blueprint) -> tuple[str, str] | None:
    """(repository URL, commit) of the project, read from the site's links to Lean source: the
    repository most links point into, leaving out Mathlib and the libraries it depends on."""
    seen: dict[tuple[str, str], int] = {}
    for n in bp.nodes.values():
        for url in (n.lean_urls or {}).values():
            m = GITHUB_BLOB.match(url)
            if m and m.group(1).split("github.com/", 1)[1] not in LIBRARIES:
                seen[(m.group(1), m.group(2))] = seen.get((m.group(1), m.group(2)), 0) + 1
    return max(seen, key=seen.get) if seen else None
