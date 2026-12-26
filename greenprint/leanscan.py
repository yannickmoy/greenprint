"""Read a whole Lean project from its source, without building it.

Every top-level declaration is found with its full name (namespaces included), file, line, keyword,
docstring, statement and body; the names each one mentions are resolved the way Lean resolves them
(enclosing namespaces, `open`, `_root_.`, projections such as `h.1`), which gives a dependency
graph between declarations. Dot notation on variables (`L.Gm`) and instances that Lean finds by
itself are not visible this way; everything else that a proof mentions by name is.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .blueprint import DECL_START, ESCAPES, IDENT, KEYWORDS, MODIFIERS, split_statement

TOP = DECL_START
NAME_AFTER = re.compile(r"\s+([^\s(\[{:]+)")
BLOCK_START = re.compile(r"^(?:@\[|/--|/-!|namespace\b|end\b|section\b|open\b|variable\b|universe\b|set_option\b|"
                         r"noncomputable section|#|mutual\b|attribute\b|" + MODIFIERS +
                         r"(?:" + KEYWORDS + r")\b)")


@dataclass
class Decl:
    name: str
    keyword: str
    file: str
    line: int
    end: int
    doc: str
    statement: str
    body: str
    namespace: str
    opens: tuple
    escapes: list = field(default_factory=list)
    uses_statement: set = field(default_factory=set)
    uses_body: set = field(default_factory=set)

    @property
    def is_definition(self) -> bool:
        return self.keyword in ("def", "abbrev", "structure", "class", "inductive", "instance", "opaque")


def _strip_comments(text: str) -> str:
    text = re.sub(r"/-.*?-/", lambda m: " " * len(m.group(0)), text, flags=re.S)
    return re.sub(r"--[^\n]*", "", text)


def scan_file(path: Path, rel: str) -> list[Decl]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = raw.split("\n")
    out: list[Decl] = []
    stack: list[str] = []          # namespaces and sections ("§")
    opens: list[list[str]] = [[]]  # opens per scope level
    doc_lines: list[str] | None = None
    pending_doc = ""
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("/--"):
            j = i
            while j < len(lines) and "-/" not in lines[j]:
                j += 1
            pending_doc = "\n".join(lines[i:j + 1]).strip()[3:-2].strip()
            i = j + 1
            continue
        if ln.startswith("/-"):
            while i < len(lines) and "-/" not in lines[i]:
                i += 1
            i += 1
            continue
        m = re.match(r"namespace\s+(\S+)", ln)
        if m:
            stack.append(m.group(1))
            opens.append([])
            i += 1
            continue
        m = re.match(r"(?:noncomputable\s+)?section\b\s*(\S*)", ln)
        if m and not ln.startswith("sections"):
            stack.append("§" + m.group(1))
            opens.append([])
            i += 1
            continue
        if re.match(r"end\b", ln):
            if stack:
                stack.pop()
                opens.pop()
            i += 1
            continue
        m = re.match(r"open\s+(?:scoped\s+)?(.*?)(?:\s+in)?\s*$", ln)
        if m and not ln.rstrip().endswith(" in"):
            opens[-1].extend(o for o in m.group(1).split() if not o.startswith("("))
            i += 1
            continue
        m = TOP.match(ln)
        if m:
            keyword = m.group(1)
            nm = NAME_AFTER.match(ln[m.end():])
            j = i + 1
            while j < len(lines) and not (lines[j] and not lines[j][0].isspace() and BLOCK_START.match(lines[j])):
                j += 1
            end = j
            while end > i + 1 and not lines[end - 1].strip():
                end -= 1
            text = "\n".join(lines[i:end])
            ns = ".".join(s for s in stack if not s.startswith("§"))
            if nm and keyword not in ("example",) and not (keyword == "instance" and nm.group(1).startswith(":")):
                # `theorem foo.{u} : ...` annotates the universes: the name is `foo`, and the dot
                # belongs to the annotation, not to it.
                declared = nm.group(1).rstrip(".")
                full = declared[len("_root_."):] if declared.startswith("_root_.") else \
                    (ns + "." + declared if ns else declared)
                clean = _strip_comments(text)
                statement, body = split_statement(clean, keyword)
                out.append(Decl(full, keyword, rel, i + 1, end, pending_doc, statement, body, ns,
                                tuple(o for level in opens for o in level),
                                sorted({e.group(0).strip() for e in ESCAPES.finditer(body)})))
            pending_doc = ""
            i = j
            continue
        if ln.strip() and not ln[0].isspace():
            pending_doc = ""
        i += 1
    return out



# Names a declaration binds itself. Only plain identifiers can be binders, so a dotted name is
# never removed, and a global that a binder shadows is dropped rather than guessed at -- which is
# what Lean does with the name too. Types are uses, not binders: in `(F E : Type)` only `F` and `E`
# are bound, and an instance binder `[Field F]` binds nothing at all.
NAME = re.compile(r"[A-Za-z_\u03b1-\u03c9\u0391-\u03a9][\w'!?\u2080-\u2089]*")
OPEN, CLOSE = "([{\u2983\u27e8", ")]}\u2984\u27e9"
# `let x := ...`, `obtain \u27e8h, k\u27e9 := ...`: names bound before the assignment or the type
TACTIC = re.compile(r"(?:^|[\s;\u00b7])(?:let|have|set|intro|rintro|obtain|rcases)\s+([^\n]{0,160})")
HEAD = re.compile(r"[\u2200\u2203\u03bb]|\bfun\b")


def _binder_chunk(chunk: str) -> set[str]:
    """Names bound by a run of binders such as `(a b : T) {c : U} [Inst c] d e` or `p q : \u2115`."""
    out: set[str] = set()
    i, depth, group, plain = 0, 0, "", ""
    while i < len(chunk):
        ch = chunk[i]
        if depth == 0 and ch in OPEN:
            depth, group = 1, ch
        elif depth:
            group += ch
            depth += (ch in OPEN) - (ch in CLOSE)
            if not depth:
                if group[0] not in "[\u2983":        # an instance binder binds no name
                    out.update(NAME.findall(group[1:-1].split(":")[0]))
                group = ""
        elif ch == ":":
            break                                     # `p q : \u2115` -- the rest is the type
        else:
            plain += ch
        i += 1
    return out | set(NAME.findall(plain))


def bound_names(text: str) -> frozenset[str]:
    """Plain identifiers the text binds, in its signature, its quantifiers and its tactics."""
    text = text or ""
    out: set[str] = set()
    head = DECL_START.match(text.lstrip())
    if head:                      # drop `theorem foo.bar.baz`: its own name binds nothing
        sig = text.lstrip()[head.end():].split(":=")[0].strip()
        _, _, rest = sig.partition(" ")      # past the declaration's own (possibly dotted) name
        out |= _binder_chunk(rest)
    for m in HEAD.finditer(text):
        tail = text[m.end():]
        stop = min((tail.find(c) for c in (",", "=>", "\u21a6") if c in tail), default=-1)
        out |= _binder_chunk(tail[:stop] if stop >= 0 else tail[:120])
    for m in TACTIC.finditer(text):
        out.update(NAME.findall(m.group(1).split(":=")[0].split(" : ")[0]))
    return frozenset(out)


class Project:
    def __init__(self, root: Path, folders=None):
        self.root = Path(root)
        self.decls: dict[str, Decl] = {}
        files = []
        for f in (folders or ["."]):
            q = self.root / f
            # An entry may name a single .lean file, not only a directory: in a large repository
            # the statements worth a blueprint are often a handful of files. Earlier entries win,
            # so a file listed before a directory fixes which copy of a name is used.
            files += [q] if q.suffix == ".lean" and q.is_file() else sorted(q.rglob("*.lean"))
        for p in files:
            if ".lake" in p.parts:
                continue
            rel = p.relative_to(self.root).as_posix()
            for d in scan_file(p, rel):
                self.decls.setdefault(d.name, d)
        for d in self.decls.values():
            # A binder shadows a global of the same name, and `uses` is resolved by name alone, so
            # without this `∀ p q : ℕ` in a statement is read as a use of a `def p` elsewhere in
            # the repository. Such a name is then forced into the blueprint as a milestone.
            bs, bb = bound_names(d.statement), bound_names(d.body)
            d.uses_statement = self.resolve_all(d.statement, d, bs) - {d.name}
            d.uses_body = self.resolve_all(d.body, d, bs | bb) - {d.name} - d.uses_statement

    def resolve(self, tok: str, d: Decl) -> str | None:
        if tok.startswith("_root_."):
            tok = tok[len("_root_."):]
            return tok if tok in self.decls else None
        parts = tok.split(".")
        ns = d.namespace.split(".") if d.namespace else []
        prefixes = [".".join(ns[:k]) for k in range(len(ns), -1, -1)]
        for o in d.opens:
            prefixes.append(o)
            prefixes += [".".join(ns[:k] + [o]) for k in range(len(ns), 0, -1)]
        for j in range(len(parts), 0, -1):         # drop projections: h.1, foo.mp, x.le
            head = ".".join(parts[:j])
            for pre in prefixes:
                cand = f"{pre}.{head}" if pre else head
                if cand in self.decls:
                    return cand
        return None

    def resolve_all(self, text: str, d: Decl, bound: frozenset[str] = frozenset()) -> set[str]:
        found = set()
        for tok in IDENT.findall(text):
            tok = tok.strip(".'")
            if tok and not tok[0].isdigit() and tok.split(".")[0] not in bound:
                r = self.resolve(tok, d)
                if r:
                    found.add(r)
        return found

    def uses(self, name: str) -> set[str]:
        d = self.decls[name]
        return d.uses_statement | d.uses_body

    def closure(self, roots) -> set[str]:
        seen, todo = set(), list(roots)
        while todo:
            n = todo.pop()
            if n in seen or n not in self.decls:
                continue
            seen.add(n)
            todo += self.uses(n)
        return seen
