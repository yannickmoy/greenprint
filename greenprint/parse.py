"""Read a leanblueprint LaTeX source tree into a dependency graph.

The parser understands the conventions of PatrickMassot/leanblueprint:
theorem-like environments with \\label, \\lean{...}, \\leanok, \\mathlibok,
\\notready and \\uses{...} (in the statement and in the proof), plus
\\input/\\include, \\chapter/\\section structure, macros defined in the
preamble and a BibTeX file for \\cite.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

THEOREM_ENVS = ("theorem", "lemma", "proposition", "corollary", "definition",
                "conjecture", "claim", "remark", "example")


# ---------------------------------------------------------------- utilities
def strip_comments(s: str) -> str:
    """Drop LaTeX comments (an unescaped % to end of line)."""
    return re.sub(r"(?<!\\)%[^\n]*", "", s)


def braced(s: str, i: int) -> tuple[str, int]:
    """Return the contents of the balanced {...} group starting at s[i] == '{'."""
    if i >= len(s) or s[i] != "{":
        raise ValueError("expected {")
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    raise ValueError("unbalanced braces")


def arg_list(cmd: str, s: str) -> list[str]:
    """All comma-separated arguments of every \\cmd{...} in s."""
    out = []
    for m in re.finditer(r"\\" + cmd + r"\s*\{([^}]*)\}", s):
        out += [a.strip() for a in m.group(1).split(",") if a.strip()]
    return out


def expand_inputs(path: Path, root: Path, seen: set | None = None, problems: list | None = None) -> str:
    """Inline \\input{} and \\include{} recursively (paths relative to root)."""
    seen = set() if seen is None else seen
    if path in seen:
        return ""
    seen.add(path)
    text = strip_comments(path.read_text(encoding="utf-8", errors="replace"))

    def sub(m):
        name = m.group(2).strip()
        for cand in (root / name, root / (name + ".tex"), path.parent / name, path.parent / (name + ".tex")):
            if cand.is_file():
                return expand_inputs(cand, root, seen, problems)
        if problems is not None and not name.endswith((".bbl", ".sty")):
            problems.append(f"could not find \\{m.group(1)}{{{name}}}")
        return ""
    return re.sub(r"\\(input|include)\s*\{([^}]*)\}", sub, text)


def plain_heading(s: str) -> str:
    """\\texorpdfstring{$m$}{m} -> keep the TeX version; unescape \\% etc."""
    while True:
        m = re.search(r"\\texorpdfstring\s*(?=\{)", s)
        if not m:
            break
        a, j = braced(s, m.end())
        _, k = braced(s, j)
        s = s[:m.start()] + a + s[k:]
    s = re.sub(r"\\([%&#_$])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


# ----------------------------------------------------------------- macros
def parse_macros(preamble: str) -> dict[str, str]:
    """Collect \\newcommand/\\renewcommand/\\def/\\DeclareMathOperator as KaTeX macros."""
    macros: dict[str, str] = {}
    pat = re.compile(r"\\(newcommand|renewcommand|providecommand|DeclareMathOperator|def)(\*?)\s*")
    i = 0
    while True:
        m = pat.search(preamble, i)
        if not m:
            break
        kind, star, j = m.group(1), m.group(2), m.end()
        i = j
        try:
            if kind == "def":
                nm = re.match(r"\\([A-Za-z]+)\s*", preamble[j:])
                if not nm:
                    continue
                j += nm.end()
                if preamble[j:j + 1] != "{":      # \def with parameters: skip
                    continue
                body, i = braced(preamble, j)
                name, nargs = nm.group(1), 0
            else:
                if preamble[j] == "{":
                    name_raw, j = braced(preamble, j)
                else:
                    nm = re.match(r"\\[A-Za-z]+", preamble[j:])
                    name_raw, j = nm.group(0), j + nm.end()
                name = name_raw.strip().lstrip("\\")
                while preamble[j].isspace():
                    j += 1
                nargs = 0
                na = re.match(r"\[(\d)\]\s*", preamble[j:])
                if na:
                    nargs, j = int(na.group(1)), j + na.end()
                if re.match(r"\[[^\]]*\]", preamble[j:]):  # optional default arg: unsupported
                    continue
                while preamble[j].isspace():
                    j += 1
                body, i = braced(preamble, j)
                if kind == "DeclareMathOperator":
                    body = ("\\operatorname*{" if star else "\\operatorname{") + body + "}"
        except (ValueError, AttributeError, IndexError):
            continue
        if not re.fullmatch(r"[A-Za-z]+", name):
            continue
        body = re.sub(r"\\ensuremath\s*", "", body).replace("\\xspace", "").strip()
        if "\\@" in body or "\\makeatletter" in body:
            continue
        macros["\\" + name] = body
    return macros


# -------------------------------------------------------------------- bib
def parse_bib(text: str) -> dict[str, str]:
    """Map BibTeX keys to a short 'Author, Title' string."""
    out = {}
    for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", text):
        key, start = m.group(1), m.end()
        nxt = text.find("\n@", start)
        body = text[start: nxt if nxt != -1 else len(text)]

        def field_(f):
            fm = re.search(f + r"\s*=\s*[{\"](.+?)[}\"]\s*,?\s*\n", body, re.I | re.S)
            return re.sub(r"[{}\\\"]", "", fm.group(1)).strip() if fm else ""
        author = field_("author").split(" and ")[0].split(",")[0].strip()
        title = re.sub(r"\s+", " ", field_("title"))
        out[key] = ", ".join(x for x in (author, title) if x) or key
    return out


# ------------------------------------------------------------------ nodes
@dataclass
class Node:
    id: str
    kind: str
    name: str | None
    chapter: str | None
    section: str | None
    order: int
    statement: str
    proof: str | None
    lean: list[str]
    stmt_ok: bool | None          # None: the source doesn't say
    proof_ok: bool | None
    mathlib_ok: bool
    not_ready: bool
    uses: list[str]
    proof_uses: list[str]
    proof_refs: list[str]
    deps: list[str] = field(default_factory=list)
    used_by: list[str] = field(default_factory=list)
    # set when read from a published site: sanitized HTML of the statement/proof, and its number
    statement_html: str | None = None
    no_lean: bool = False         # greenprint's \nolean: a step the formalisation does not state on its own
    proof_html: str | None = None
    number: str | None = None
    lean_urls: dict = field(default_factory=dict)   # links the published blueprint gives for its Lean names
    lean_refs: list = field(default_factory=list)   # Lean declarations it depends on directly (Verso)
    standings: dict = field(default_factory=dict)   # Verso's captured assessment: statement/implementation/proof
    sources: str = ""             # \provenance{...}: where the blueprint's own text came from

    def digest(self) -> str:
        return hashlib.sha1((self.statement + "\0" + (self.proof or "")).encode()).hexdigest()[:12]


@dataclass
class Blueprint:
    title: str | None
    nodes: dict[str, Node]
    macros: dict[str, str]
    bib: dict[str, str]
    github: str | None
    dochome: str | None
    home: str | None
    problems: list[str]
    aliases: dict[str, str] = field(default_factory=dict)   # other labels (equations, extra \label) -> node id
    source_kind: str = "latex"     # latex | plastex | verso
    source: str = ""
    notice: str = ""               # \blueprintnotice{...}: a note about the whole blueprint (e.g. machine-written)
    main: str | None = None        # the main result, if the configuration names one

    def main_results(self) -> list[str]:
        """Final results, the configured main one first, then by how much lies below them."""
        roots = sorted(self.roots(), key=lambda k: -len(self.closure(k, "deps")))
        if self.main in self.nodes:
            roots = [self.main] + [k for k in roots if k != self.main]
        return roots

    def roots(self) -> list[str]:
        return [k for k, n in self.nodes.items() if not n.used_by]

    def closure(self, nid: str, key: str) -> set[str]:
        seen, stack = set(), [nid]
        while stack:
            for y in getattr(self.nodes[stack.pop()], key):
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        return seen

    def topo_levels(self) -> list[list[str]]:
        """Group node ids so that every node comes after all of its dependencies."""
        level: dict[str, int] = {}

        def lv(k, stack=()):
            if k in level:
                return level[k]
            if k in stack:          # cycle: break it
                return 0
            level[k] = 1 + max((lv(d, stack + (k,)) for d in self.nodes[k].deps), default=-1)
            return level[k]
        for k in self.nodes:
            lv(k)
        out: list[list[str]] = [[] for _ in range(max(level.values(), default=-1) + 1)]
        for k in self.nodes:
            out[level[k]].append(k)
        return out

    def to_dict(self):
        d = asdict(self)
        d["nodes"] = [asdict(n) for n in self.nodes.values()]
        return d


def is_formalised(node, source_kind: str = "latex") -> bool:
    """Fully formalised (or in Mathlib): see greenprint.status for the full set of states."""
    from .status import is_done
    return is_done(node, source_kind)


REF_CMDS = r"(?:ref|cref|Cref|autoref|eqref|nameref)"


def take_macro(body: str, cmd: str) -> tuple[str, str]:
    """Remove every \\cmd{...} (nested braces allowed) from body; return (body, joined arguments)."""
    out, args, i = [], [], 0
    pat = re.compile(r"\\" + cmd + r"\s*(?=\{)")
    while True:
        m = pat.search(body, i)
        if not m:
            out.append(body[i:])
            break
        try:
            arg, end = braced(body, m.end())
        except ValueError:
            out.append(body[i:m.end()])
            i = m.end()
            continue
        out.append(body[i:m.start()])
        args.append(arg.strip())
        i = end
    return "".join(out), " ".join(args)


def parse_blueprint(entry: Path, envs=THEOREM_ENVS, bib: Path | None = None) -> Blueprint:
    entry = Path(entry)
    root = entry.parent
    problems: list[str] = []
    full = expand_inputs(entry, root, problems=problems)
    if "\\begin{document}" in full:
        pre, content = full.split("\\begin{document}", 1)
        content = content.split("\\end{document}", 1)[0]
    else:
        pre, content = "", full
        for cand in ("preamble.tex", "macros.tex", "preamble/common.tex", "macros/common.tex"):
            if (root / cand).is_file():
                pre += expand_inputs(root / cand, root)
    macros = parse_macros(pre + "\n" + content)

    def first_arg(cmd, s):
        m = re.search(r"\\" + cmd + r"\s*\{([^}]*)\}", s)
        return m.group(1).strip() if m else None
    title = first_arg("title", pre) or first_arg("title", content)
    if title:                      # \_ and friends are LaTeX's way of writing plain characters
        title = re.sub(r"\\([%&#_$])", r"\1", title)
    # leanblueprint's own configuration macros (normally in web.tex): \home, \github, \dochome
    github, dochome, home = first_arg("github", full), first_arg("dochome", full), first_arg("home", full)

    if bib is None:
        bibs = sorted(root.rglob("*.bib"))
        bib = bibs[0] if bibs else None
    bibmap = parse_bib(Path(bib).read_text(errors="replace")) if bib else {}

    use_chapters = bool(re.search(r"\\chapter\*?\s*[\[{]", content))
    heads = []
    for m in re.finditer(r"\\(chapter|section|subsection)\*?\s*(?:\[[^\]]*\])?\s*(?=\{)", content):
        try:
            heads.append((m.start(), m.group(1), plain_heading(braced(content, m.end())[0])))
        except ValueError:
            pass

    def where(pos):
        ch = sec = None
        for p, kind, name in heads:
            if p > pos:
                break
            if kind == "chapter":
                ch, sec = name, None
            elif kind == "section":
                if use_chapters:
                    sec = name
                else:
                    ch, sec = name, None
            elif kind == "subsection" and not use_chapters:
                sec = name
        return ch, sec

    env_re = re.compile(r"\\begin\{(" + "|".join(envs) + r")\}\s*(\[((?:\{(?:[^{}]|\{[^{}]*\})*\}|[^\]])*)\])?(.*?)\\end\{\1\}", re.S)
    proof_re = re.compile(r"\s*\\begin\{proof\}(\[[^\]]*\])?(.*?)\\end\{proof\}", re.S)

    def clean(body):
        body = re.sub(r"\\(label|lean|uses|proves|discussion)\s*\{[^}]*\}", "", body)
        body = re.sub(r"\\(leanok|mathlibok|notready|nolean)\b", "", body)
        body = re.sub(r"[ \t]+\n", "\n", body)
        body = re.sub(r"\n\s*\n+", "\n\n", body)
        return "\n".join(l.strip() for l in body.strip().split("\n"))

    nodes: dict[str, Node] = {}
    alias: dict[str, str] = {}
    for order, m in enumerate(env_re.finditer(content)):
        kind, name, body = m.group(1), m.group(3), m.group(4)
        if name and name.startswith("{") and name.endswith("}"):
            try:
                if braced(name, 0)[1] == len(name):
                    name = name[1:-1]
            except ValueError:
                pass
        body, sources = take_macro(body, "provenance")
        labels = arg_list("label", body)
        pm = proof_re.match(content, m.end())
        proof = pm.group(2) if pm else None
        if not labels:
            nid = f"unlabelled-{kind}-{order + 1}"
            problems.append(f"{kind} number {order + 1} has no \\label; called it {nid}")
        else:
            nid = labels[0]
        if nid in nodes:
            problems.append(f"label {nid} used twice; second one renamed")
            nid = f"{nid}~{order}"
        for extra in labels[1:]:
            alias[extra] = nid
        ch, sec = where(m.start())
        nodes[nid] = Node(
            id=nid, kind=kind, name=name, chapter=ch, section=sec, order=order,
            statement=clean(body), proof=clean(proof) if proof is not None else None,
            lean=arg_list("lean", body), stmt_ok="\\leanok" in body,
            proof_ok=bool(proof and "\\leanok" in proof), mathlib_ok="\\mathlibok" in body,
            not_ready="\\notready" in body, no_lean="\\nolean" in body,
            uses=arg_list("uses", body), proof_uses=arg_list("uses", proof or ""),
            proof_refs=[r for r in arg_list(REF_CMDS, proof or "")], sources=sources)

    # labels of equations etc. inside statements also point at their node
    for nid, n in nodes.items():
        for lab in re.findall(r"\\label\s*\{([^}]*)\}", n.statement + (n.proof or "")):
            alias.setdefault(lab, nid)

    lean_names = {}
    for n in nodes.values():
        for ln in n.lean:
            lean_names.setdefault(ln, n.id)
    for n in nodes.values():
        deps = []
        for key in ("uses", "proof_uses", "proof_refs"):
            kept = []
            for u in getattr(n, key):
                tgt = u if u in nodes else alias.get(u) or lean_names.get(u)
                if tgt is None and key != "proof_refs":
                    # common typo: a prefix glued twice, e.g. lemma:defn:foo
                    tail = [k for k in nodes if u.endswith(":" + k) or u.endswith(k) and len(k) > 6]
                    if len(tail) == 1:
                        tgt = tail[0]
                        problems.append(f"{n.id}: \\uses{{{u}}} read as {tgt}")
                if tgt is None:
                    if key != "proof_refs":
                        problems.append(f"{n.id}: \\uses{{{u}}} matches no statement; dropped")
                    continue
                if tgt != n.id:
                    kept.append(tgt)
            setattr(n, key, kept)
        n.deps = sorted(set(n.uses) | set(n.proof_uses) | set(n.proof_refs), key=lambda k: nodes[k].order)
    for n in nodes.values():
        n.used_by = sorted((m.id for m in nodes.values() if n.id in m.deps), key=lambda k: nodes[k].order)
    return Blueprint(title=title, nodes=nodes, macros=macros, bib=bibmap, github=github,
                     dochome=dochome, home=home, problems=problems, aliases=alias,
                     notice=take_macro(content, "blueprintnotice")[1])


# ---- maths in a title ------------------------------------------------------
# Chapter titles reach places that cannot render maths: a <select> menu, a page title, a file
# name. Deleting the maths mangles them ("the auxiliary $y$-variables" loses its subject, and two
# chapters differing only in $S_1$ and $S_2$ collide), so it is spelled out in plain characters.
_SUB = {c: s for c, s in zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")}
_SUP = {c: s for c, s in zip("0123456789+-=()abcdefghijklmnoprstuvwxyz",
                             "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ")}


def _tex_symbols(s: str) -> str:
    from .katex2tex import SYM
    pairs = sorted(((tex, uni) for uni, tex in SYM.items() if len(uni) == 1 and tex.startswith("\\")),
                   key=lambda p: -len(p[0]))
    for tex, uni in pairs:
        s = re.sub(re.escape(tex) + r"(?![A-Za-z])", uni, s)
    return s


def _script(body: str, table: dict) -> str | None:
    out = "".join(table.get(c, "") for c in body)
    return out if len(out) == len(body) and body else None


def plain_math(title: str) -> str:
    """A title with its `$...$` spelled out in plain characters: `$S_{1}(\\lambda)$` -> `S₁(λ)`."""
    def one(m: re.Match) -> str:
        s = _tex_symbols(m.group(1))
        s = re.sub(r"\\(?:math(?:bb|cal|bf|rm|sf|scr|it|frak|tt)|text(?:bf|it|rm)?|boldsymbol|operatorname)"
                   r"\s*\{([^{}]*)\}", r"\1", s)
        for mark, table in (("_", _SUB), ("^", _SUP)):
            def script(mm: re.Match) -> str:
                body = mm.group(1) if mm.group(1) is not None else mm.group(2)
                return _script(body, table) or (mark + body)
            s = re.sub(re.escape(mark) + r"(?:\{([^{}]*)\}|(.))", script, s)
        s = re.sub(r"\\[,;!:> ]|\\quad|\\qquad", " ", s)
        s = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", s)
        s = re.sub(r"\\sqrt\s*\{([^{}]*)\}", "\u221a" + r"\1", s)
        s = re.sub(r"\\left|\\right", "", s)
        s = re.sub(r"\\[A-Za-z]+\s*", "", s)          # any command with no plain spelling
        s = s.replace("{", "").replace("}", "")
        return re.sub(r"\s+", " ", s).strip()
    out = re.sub(r"\$([^$]*)\$", one, title)
    return re.sub(r"\s+", " ", out).strip()
