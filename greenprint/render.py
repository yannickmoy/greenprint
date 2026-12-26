"""Turn a parsed blueprint plus its explanations into one self-contained HTML page."""
from __future__ import annotations

import html
import json
import re
import subprocess
import textwrap
from importlib import resources

from .figures import sanitize_svg
from .lean import LeanIndex, lean_links, web_url
from .parse import Blueprint, is_formalised
from .status import SHORT, summary

PALETTE = [("#0b5d63", "#4fc0c6"), ("#e0400f", "#ff6a3d"), ("#1d6fd1", "#71aaf5"), ("#b0307f", "#ec74bd"),
           ("#5b41b8", "#a796f2"), ("#8a6a00", "#e0b84a"), ("#2f7d32", "#79c77c"), ("#6c737c", "#a2abb4")]

MATH_ENVS = ("equation", "align", "gather", "multline", "eqnarray", "flalign")


def slug(nid: str) -> str:
    return "n-" + (re.sub(r"[^A-Za-z0-9]+", "-", nid).strip("-") or "x")


def tex2html(s: str | None, titles: dict, bib: dict, aliases: dict | None = None) -> str:
    """Blueprint LaTeX prose -> HTML that KaTeX auto-render can finish."""
    if not s:
        return ""
    s = html.escape(s, quote=False)
    for env in MATH_ENVS:
        inner = "gathered" if env in ("gather", "multline") else "aligned"
        s = re.sub(r"\\begin\{" + env + r"\*?\}(.*?)\\end\{" + env + r"\*?\}",
                   lambda m: "\\[\\begin{%s}%s\\end{%s}\\]" % (inner, m.group(1), inner), s, flags=re.S)
    s = re.sub(r"\\(label\s*\{[^}]*\}|nonumber|notag)", "", s)
    s = s.replace("$$", "\\[", 1) if s.count("$$") == 1 else re.sub(r"\$\$(.*?)\$\$", r"\\[\1\\]", s, flags=re.S)

    aliases = aliases or {}
    # the text-mode rewrites below (\\# -> #, ~, quotes, \\textbf...) must not touch the formulas
    maths: list[str] = []

    def keep(m):
        maths.append(m.group(0))
        return f"\x00{len(maths) - 1}\x00"
    s = re.sub(r"\\\[.*?\\\]|\\\(.*?\\\)|(?<!\\)\$(?:\\.|[^$\\])+?\$", keep, s, flags=re.S)

    def eqref(m):
        k = m.group(1).strip()
        tgt = k if k in titles else aliases.get(k)
        if tgt:
            return f'<a class="ref" href="#{slug(tgt)}">({html.escape(k)})</a>'
        return f"({html.escape(k)})"
    s = re.sub(r"\\eqref\s*\{([^}]*)\}", eqref, s)

    def ref(m):
        ks = [aliases.get(k.strip(), k.strip()) for k in m.group(1).split(",")]
        return ", ".join(f'<a class="ref" href="#{slug(k)}">{html.escape(titles[k])}</a>' if k in titles else
                         html.escape(k) for k in ks)
    s = re.sub(r"(?:(?:Lemma|Lemmas|lemma|lemmas|Proposition|Theorem|Corollary|Definition|Remark|Claim)\s*~?\s*)?"
               r"\\(?:ref|cref|Cref|autoref|nameref)\s*\{([^}]*)\}", ref, s)
    s = re.sub(r"\\cite[pt]?\s*(?:\[([^\]]*)\])?\s*\{([^}]*)\}",
               lambda m: "(" + "; ".join(html.escape(bib.get(k.strip(), k.strip())) for k in m.group(2).split(","))
               + (", " + m.group(1) if m.group(1) else "") + ")", s)
    s = re.sub(r"\\(?:url)\s*\{([^}]*)\}", r'<a href="\1">\1</a>', s)
    s = re.sub(r"\\href\s*\{([^}]*)\}\s*\{([^}]*)\}", r'<a href="\1">\2</a>', s)
    for cmd, tag in (("emph", "em"), ("textit", "em"), ("textbf", "b"), ("textsc", "span"), ("texttt", "code")):
        s = re.sub(r"\\" + cmd + r"\s*\{([^{}]*)\}", rf"<{tag}>\1</{tag}>", s)
    s = re.sub(r"\\footnote\s*\{([^{}]*)\}", r" (\1)", s)
    s = re.sub(r"\\begin\{(itemize|enumerate|description)\}(\[[^\]]*\])?",
               lambda m: "<ol>" if m.group(1) == "enumerate" else "<ul>", s)
    s = re.sub(r"\\end\{(itemize|enumerate|description)\}", lambda m: "</ol>" if m.group(1) == "enumerate" else "</ul>", s)
    s = re.sub(r"\\item\s*(?:\[([^\]]*)\])?\s*", lambda m: "<li>" + (f"<b>{m.group(1)}</b> " if m.group(1) else ""), s)
    s = re.sub(r"\\(?:begin|end)\{(?:center|quote|quotation)\}", "", s)
    # Spacing and layout commands have no meaning in HTML; left in, they print as their own source,
    # which is what a reader sees on the page. Paragraph breaks already come from blank lines.
    s = re.sub(r"\\(?:medskip|bigskip|smallskip|noindent|indent|par|newpage|clearpage|"
               r"newline|linebreak|pagebreak|centering|raggedright|raggedleft|hfill|vfill)\b\s*", "", s)
    s = re.sub(r"\\(?:vspace|hspace)\*?\s*\{[^{}]*\}\s*", "", s)
    s = s.replace("~", "&nbsp;").replace("``", "“").replace("''", "”")
    # LaTeX dashes. Left alone they print as their own source, as `---` in the middle of a sentence.
    # Code spans are left out of this: `--answers` is a flag, not a dash.
    s = re.sub(r"(<code>.*?</code>)|---", lambda m: m.group(1) or "—", s, flags=re.S)
    s = re.sub(r"(<code>.*?</code>)|--", lambda m: m.group(1) or "–", s, flags=re.S)
    s = re.sub(r"\\([%&#_])", r"\1", s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: maths[int(m.group(1))], s)
    paras = [p.strip() for p in re.split(r"\n\s*\n", s) if p.strip()]
    return "".join(p if p.startswith(("<ul>", "<ol>")) else f"<p>{p}</p>" for p in paras)


def site_html(fragment: str, titles: dict) -> str:
    """HTML read from a published blueprint (already sanitized): point its references at our cards."""
    def ref(m):
        k = html.unescape(m.group(1))
        if k not in titles:
            return f"<span>{m.group(2)}</span>"
        return f'<a class="ref" href="#{slug(k)}">{html.escape(titles[k])}</a>'
    return re.sub(r'<a class="ref" data-ref="([^"]*)">(.*?)</a>', ref, fragment, flags=re.S)


SUP = str.maketrans("0123456789+-=()nikm", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵏᵐ")
SUB = str.maketrans("0123456789+-=()aeijkmnoprstx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢⱼₖₘₙₒₚᵣₛₜₓ")
BB = {"N": "ℕ", "Z": "ℤ", "Q": "ℚ", "R": "ℝ", "C": "ℂ", "P": "ℙ"}


def tex_plain(s: str) -> str:
    """A title with a little LaTeX in it, as plain text for places that can't typeset (the map)."""
    if "$" not in s and "\\" not in s:
        return s
    from .katex2tex import SYM
    names = {v.lstrip("\\"): k for k, v in SYM.items() if v.startswith("\\") and re.fullmatch(r"\\[A-Za-z]+", v)}
    t = s.replace("$", "")
    t = re.sub(r"\\mathbb\s*\{(\w)\}", lambda m: BB.get(m.group(1), m.group(1)), t)
    t = re.sub(r"\\(?:mathcal|mathbf|mathrm|mathfrak|mathsf|boldsymbol|operatorname\*?|text|textbf|emph)\s*\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\(?:left|right|big|Big|bigl|bigr|Bigl|Bigr|displaystyle|limits|nolimits)\b", "", t)

    def script(m, table):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        conv = body.translate(table)
        return conv if all(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ{}\\" for c in conv) \
            else ("^" if table is SUP else "_") + body
    for _ in range(2):
        t = re.sub(r"\^\{([^{}]*)\}|\^(\w)", lambda m: script(m, SUP), t)
        t = re.sub(r"_\{([^{}]*)\}|_(\w)", lambda m: script(m, SUB), t)
    t = re.sub(r"\\([A-Za-z]+)", lambda m: names.get(m.group(1), m.group(1)), t)
    t = t.replace("{", "").replace("}", "").replace("\\,", " ").replace("\\", "")
    return re.sub(r"\s+", " ", t).strip()


def layout(bp: Blueprint, titles: dict, chap_of: dict | None = None, cluster: bool = False):
    """Graphviz layout: final results at the top, arrows from a result to its users."""
    def lines(t):
        return textwrap.wrap(tex_plain(t), 19)[:4] or ["?"]
    dot = ['digraph G { rankdir=BT; nodesep=0.18; ranksep=0.42; '
           'node [shape=box, fontname="Helvetica", fontsize=12, margin="0.08,0.04"];']
    names = {k: f"n{i}" for i, k in enumerate(bp.nodes)}
    groups: dict = {}
    for k in bp.nodes:
        groups.setdefault(chap_of.get(k) if (cluster and chap_of) else None, []).append(k)
    for gi, (g, ks) in enumerate(groups.items()):
        if g is not None:
            dot.append(f'subgraph cluster_{gi} {{ style=invis; margin=10;')
        for k in ks:
            lab = "\\n".join(x.replace('"', "'") for x in lines(titles[k]))
            dot.append(f'{names[k]} [label="{lab}"];')
        if g is not None:
            dot.append("}")
    for n in bp.nodes.values():
        for d in n.deps:
            dot.append(f"{names[d]} -> {names[n.id]};")
    dot.append("}")
    try:
        res = subprocess.run(["dot", "-Tjson"], input="\n".join(dot), capture_output=True, text=True, check=True)
    except FileNotFoundError:
        raise SystemExit("Graphviz is needed for the map: install it (the 'dot' command), e.g. apt install graphviz")
    lay = json.loads(res.stdout)
    inv = {v: k for k, v in names.items()}
    x0, y0, x1, y1 = (float(v) for v in lay["bb"].split(","))
    pos = {}
    objs = [o for o in lay.get("objects", []) if o.get("name") in inv and "pos" in o]
    for o in objs:
        x, y = (float(v) for v in o["pos"].split(","))
        pos[inv[o["name"]]] = dict(x=round(x, 1), y=round(y1 - y, 1), w=round(float(o["width"]) * 72, 1),
                                   h=round(float(o["height"]) * 72, 1), lines=lines(titles[inv[o["name"]]]))
    gid = {o["_gvid"]: inv[o["name"]] for o in objs}
    edges = []
    for e in lay.get("edges", []):
        pts, end = [], None
        for tok in e["pos"].split():
            if tok.startswith("e,"):
                x, y = (float(v) for v in tok[2:].split(","))
                end = (round(x, 1), round(y1 - y, 1))
            elif not tok.startswith("s,"):
                x, y = (float(v) for v in tok.split(","))
                pts.append((round(x, 1), round(y1 - y, 1)))
        d = f"M{pts[0][0]},{pts[0][1]}" + "".join(
            f" C{pts[i][0]},{pts[i][1]} {pts[i+1][0]},{pts[i+1][1]} {pts[i+2][0]},{pts[i+2][1]}"
            for i in range(1, len(pts) - 2, 3))
        if end:
            d += f" L{end[0]},{end[1]}"
        edges.append(dict(s=gid[e["tail"]], t=gid[e["head"]], d=d))
    return pos, edges, round(x1, 1), round(y1, 1)


def build_page(bp: Blueprint, store: dict, cfg: dict) -> str:
    recs = store.get("nodes", {})
    def fallback_title(n):
        # before any explanation: the blueprint's own heading ("Hilbert 90", "Lemma 3.7"), else the label
        if n.name:
            return n.name
        if n.number:
            return f"{n.kind.capitalize()} {n.number}"
        return n.id
    titles = {k: (recs.get(k, {}).get("t") or fallback_title(n)) for k, n in bp.nodes.items()}

    chapters = [c for c in store.get("chapters", []) if c.get("nodes")]
    placed = {k for c in chapters for k in c["nodes"]}
    if not chapters or placed != set(bp.nodes):
        # no (or stale) chapter plan: fall back to blueprint sections, appending anything missing
        by_sec: dict = {}
        for k, n in sorted(bp.nodes.items(), key=lambda kv: kv[1].order):
            if k not in placed:
                by_sec.setdefault(n.chapter or "Results", []).append(k)
        chapters = [dict(c, nodes=[k for k in c["nodes"] if k in bp.nodes]) for c in chapters] + [
            dict(id=re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:40] or "results", title=t, intro="", nodes=ks)
            for t, ks in by_sec.items()]
    seen = set()
    for i, c in enumerate(chapters):
        cid = re.sub(r"[^a-z0-9-]+", "-", str(c.get("id") or f"ch{i}").lower()).strip("-") or f"ch{i}"
        while cid in seen:
            cid += "-x"
        seen.add(cid)
        c["id"], c["color"] = cid, PALETTE[i % len(PALETTE)]
    chap_of = {k: c["id"] for c in chapters for k in c["nodes"]}
    pos, edges, gw, gh = layout(bp, titles, chap_of, cluster=bool(cfg.get("cluster_map", False)))

    prog = summary(bp)
    index = cfg.get("_lean_index") or LeanIndex(cfg.get("repo_dir"), cfg.get("repo_url") or web_url(bp.github), cfg.get("commit"),
                                                 overrides=cfg.get("lean_overrides"))
    nodes = {}
    for k, n in bp.nodes.items():
        r = recs.get(k, {})
        nodes[k] = dict(
            slug=slug(k), ch=chap_of[k], kind=n.kind + (f" ({n.name})" if n.name and n.name != titles[k] else ""), label=k,
            t=titles[k], lay=r.get("lay"), why=r.get("why"), idea=r.get("idea"),
            human=r.get("by") == "human",
            stmt=site_html(n.statement_html, titles) if n.statement_html is not None else tex2html(n.statement, titles, bp.bib, bp.aliases),
            proof=site_html(n.proof_html, titles) if n.proof_html is not None else tex2html(n.proof, titles, bp.bib, bp.aliases),
            has_proof=n.proof is not None, stmt_ok=n.stmt_ok, proof_ok=n.proof_ok,
            mathlib_ok=n.mathlib_ok, not_ready=n.not_ready,
            lean=[l if l["url"] or l.get("saved") or nm not in n.lean_urls else
                  dict(l, url=n.lean_urls[nm], where="", note="link given by the published blueprint")
                  for nm, l in zip(n.lean, lean_links(n.lean, index))],
            lean_refs=n.lean_refs, deps=n.deps, used_by=n.used_by,
            sources=tex2html(n.sources, titles, bp.bib, bp.aliases) if n.sources else "",
            st=prog["nodes"][k]["state"], st_label=prog["nodes"][k]["label"], st_detail=prog["nodes"][k]["detail"],
            open_deps=prog["nodes"][k]["open_deps"], open_below=prog["nodes"][k]["open_below"], **pos[k])

    roots = bp.main_results()
    story = store.get("story") or {}
    steps = [list(s[:2]) for s in story.get("steps", [])]
    raw_figs = list(story.get("figures") or [])
    for i, s in enumerate(story.get("steps", [])):      # a figure may also be written as a step's third item
        if len(s) > 2 and s[2]:
            raw_figs += [None] * (i + 1 - len(raw_figs))
            raw_figs[i] = s[2]
    figs = [sanitize_svg(raw_figs[i], f"fig{i}") if i < len(raw_figs) else None for i in range(len(steps))]
    explained = sum(1 for k in bp.nodes if recs.get(k, {}).get("lay"))
    data = dict(
        title=cfg.get("title") or bp.title or "Blueprint",
        intro=cfg.get("intro") or story.get("intro") or "",
        main=roots[0] if roots else None,
        steps=steps, figs=figs, chapters=chapters,
        progress=dict(counts=prog["counts"], done=prog["done"], total=prog["total"], known=prog["known"], short=SHORT), nodes=nodes, edges=edges, gw=gw, gh=gh,
        glossary={k: dict(name=v["name"], d=v["d"]) for k, v in store.get("glossary", {}).items()},
        macros=bp.macros, problems=bp.problems,
        notice=tex2html(bp.notice, {}, bp.bib, bp.aliases) if bp.notice else "",
        meta=dict(source=cfg.get("source_label"), repo_url=cfg.get("repo_url") or web_url(bp.github),
                  commit=cfg.get("commit"), home=cfg.get("home") or bp.home, dochome=cfg.get("dochome") or bp.dochome,
                  model=store.get("meta", {}).get("model"), audience=store.get("meta", {}).get("audience"),
                  explained=explained, total=len(bp.nodes),
                  human=sum(1 for k in bp.nodes if recs.get(k, {}).get("by") == "human"),
                  formalised=(sum(1 for n in bp.nodes.values() if is_formalised(n, bp.source_kind))
                              if any(n.stmt_ok is not None for n in bp.nodes.values()) else None),
                  source_kind=bp.source_kind, source_url=bp.source))
    tpl = resources.files("greenprint").joinpath("template.html").read_text(encoding="utf-8")
    js = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page_title = html.escape(f"{data['title']} for newcomers")
    search = html.escape(f"A plain-language, layered guide to the Lean blueprint {data['title']}. "
                         f"Read a short story of the proof, explore a clickable dependency map of its {len(nodes)} results, "
                         "and open each result for a summary, its role, the proof idea, the original blueprint text and its Lean name.")
    return (tpl.replace("__TITLE__", page_title).replace("__SEARCH__", search)
               .replace("/*DATA*/null", js))
