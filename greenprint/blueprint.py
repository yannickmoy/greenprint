"""Write a leanblueprint blueprint for a Lean project that has none.

The structure comes from the Lean code; only the prose comes from a model:

* a *skeleton* (JSON, see SKELETON below) names the results that deserve a node, each tied to a Lean
  declaration (file and line), the dependencies between them, and fragments of text written about
  the proof by other people, each with its source, licence and authority;
* the Lean side is checked here: every declaration is found at its line, its statement is read,
  `sorry`/`admit` are looked for, and every dependency is looked for in the declaration's text
  (dependencies the skeleton missed are added, the ones the code does not show are reported);
* a model writes each node's informal statement and proof sketch from the Lean text and the
  fragments, with the Lean authoritative where they disagree; a second call compares each
  informal statement with the Lean statement (the back-check);
* the result is ordinary leanblueprint LaTeX: \\lean, \\leanok, \\uses, plus \\provenance{...} on
  each node and a \\blueprintnotice{...} saying that the text is machine-written.

SKELETON (JSON):
  {"schema": "greenprint-skeleton/1", "title": "...", "notice": "...",
   "lean": {"root": "path/to/project", "repo_url": "https://github.com/...", "commit": "sha",
            "url_prefix": "path of root inside the repository, e.g. lean/"},
   "sources": [{"id", "title", "author", "url", "licence", "authority": "author|community|machine",
                "reuse": "paraphrase|quote"}],
   "chapters": [{"id", "title", "part", "intro"?, "title_tex"?}],   a given "intro" (LaTeX) is kept as it is
   "nodes": [{"id", "decl", "file", "line", "end"?, "chapter", "kind"?, "title"?,
              "also"?: [{"decl", "file", "line"}],     more declarations that formalise the same result
              "mathlib"?: true,                         the declaration is in Mathlib (no "file" needed)
              "url"?: "...",                            a link to the declaration when it is not read here
              "given"?: {"source", "title", "statement", "proof"}}],
              -- "given" text is kept as it is (no model writes it); it is still checked against the
              -- Lean statement. A node with no "decl" is an informal step that the code does not state.
   "graph"?: "lean" | "authors",     whose dependencies count: by default the ones the Lean code shows;
                                     with "authors", the skeleton's edges are kept even where the code
                                     does not show them (the differences are still reported)
   "edges": [{"from", "to", "kind": "statement|proof|related"}],
   "fragments": [{"source", "nodes": [ids], "chapters": [ids], "text", "url"?, "note"?}]}
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .explain import PURPOSE, parse_json
from .llm import BackendError, Pending

AUTHORITY = {"author": "the authors of the proof or its formalisation", "community": "a community write-up",
             "community-ai": "a community write-up produced with an AI assistant",
             "machine": "a machine-written text"}
DEF_KEYWORDS = ("def", "abbrev", "structure", "class", "inductive", "instance", "opaque", "notation")
# Declaration modifiers, in any order. `public` and `private` are the visibility modifiers of
# Lean's module system (`module`, `public import`), used throughout a project built that way.
MODIFIERS = (r"(?:(?:private|protected|public|noncomputable|unsafe|partial|nonrec|scoped)\s+)*")
KEYWORDS = r"theorem|lemma|def|abbrev|structure|class|inductive|instance|opaque|axiom|example"
DECL_START = re.compile(r"^(?:@\[[^\]]*\]\s*)?" + MODIFIERS + r"(" + KEYWORDS + r")\b")
STOP = re.compile(r"^(?:@\[|/--|namespace\b|end\b|section\b|open\b|variable\b|universe\b|set_option\b|"
                  r"#|" + MODIFIERS + r"(?:" + KEYWORDS + r")\b)")
IDENT = re.compile(r"[^\s()\[\]{}⟨⟩,:;=<>|`\"@$^*+/~&%#!?·∘→←↔∀∃λ∧∨¬≠≤≥∈∉⊆⊂∑∏√∫\\]+")
ESCAPES = re.compile(r"\b(sorry|admit|native_decide|sorryAx)\b|^\s*axiom\b", re.M)


class SkeletonError(ValueError):
    pass


@dataclass
class LeanDecl:
    name: str
    keyword: str
    file: str
    line: int
    end: int
    text: str
    statement: str
    body: str
    escapes: list[str] = field(default_factory=list)
    full: str = ""                 # the declared name with its namespaces
    opens: list = field(default_factory=list)   # namespaces opened before it in its file

    @property
    def is_definition(self) -> bool:
        return self.keyword in DEF_KEYWORDS


# ------------------------------------------------------------------ Lean side
def split_statement(text: str, keyword: str) -> tuple[str, str]:
    """(statement, body): the declaration up to its top-level ':=' / 'where' / '|' and the rest."""
    depth, i = 0, 0
    while i < len(text):
        c = text[i]
        if c in "([{⟨":
            depth += 1
        elif c in ")]}⟩":
            depth -= 1
        elif depth == 0:
            if text.startswith(":=", i):
                return text[:i].rstrip(), text[i + 2:]
            if keyword not in ("structure", "class", "inductive") and re.match(r"\s(where)\b", text[i:i + 7]):
                return text[:i].rstrip(), text[i:]
            if text.startswith("\n  |", i) or text.startswith("\n|", i):
                return text[:i].rstrip(), text[i:]
        i += 1
    return text.rstrip(), ""


NOTATION_START = re.compile(r"^(?:@\[[^\]]*\]\s*)?(?:(?:scoped(?:\[[^\]]*\])?|local)\s+)?(notation|infixl|infixr|infix|prefix|postfix|"
                            r"macro|syntax)\b")


def read_decl(root: Path, file: str, line: int, name: str, end: int | None = None) -> LeanDecl:
    """The declaration `name` at or near file:line. `end` is the last line of a range given for it
    (a link to L10-L25, say, which may start at its docstring)."""
    p = root / file
    if not p.is_file():
        raise SkeletonError(f"{name}: no file {file}")
    lines = p.read_text(encoding="utf-8").split("\n")
    last = name.split(".")[-1]
    hi = max(line, end or line)
    cands = [i for i in range(max(0, line - 6), min(len(lines), hi + 5))
             if DECL_START.match(lines[i]) and re.search(r"(?<![\w.])(?:[\w.'₀-₉]*\.)?" + re.escape(last) +
                                                         r"(?![\w'₀-₉])", lines[i])]
    if not cands and last.startswith("term"):
        # `notation "τ_" => ...` declares a syntax node named after its symbol (`termτ_`)
        sym = last[4:].rstrip("_")
        cands = [i for i in range(max(0, line - 2), min(len(lines), hi + 2))
                 if NOTATION_START.match(lines[i]) and (not sym or sym.lower() in lines[i].lower())]
        if cands:
            i = cands[0]
            j = i + 1
            while j < len(lines) and lines[j].startswith((" ", "\t")) and lines[j].strip():
                j += 1
            text = "\n".join(lines[i:j])
            return LeanDecl(name, "notation", file, i + 1, j, text, text, "", [], full=name)
    if not cands:
        raise SkeletonError(f"{name}: no declaration of {last} near {file}:{line}")
    inside = [i for i in cands if line - 1 <= i <= hi]
    start = inside[0] if inside else min(cands, key=lambda i: abs(i - (line - 1)))
    end = start + 1
    while end < len(lines) and not (lines[end] and not lines[end][0].isspace() and STOP.match(lines[end])):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    text = "\n".join(lines[start:end])
    keyword = DECL_START.match(lines[start]).group(1)
    statement, body = split_statement(text, keyword)
    escapes = sorted({m.group(0).strip() for m in ESCAPES.finditer(body)})
    opens = [ns for ln in lines[:start] for ns in
             (re.match(r"open\s+(?:scoped\s+)?([^\n]*?)(?:\s+in)?\s*$", ln).group(1).split()
              if re.match(r"open\s", ln) else [])]
    return LeanDecl(name, keyword, file, start + 1, end, text, statement, body, escapes,
                    full=full_name(lines, start, keyword), opens=[o for o in opens if not o.startswith("(")])


def full_name(lines: list[str], start: int, keyword: str) -> str:
    """The declared name at lines[start], with the namespaces open at that point."""
    m = re.search(r"\b" + keyword + r"\s+([^\s(\[{:]+)", lines[start])
    declared = m.group(1) if m else ""
    if declared.startswith("_root_."):
        return declared[len("_root_."):]
    stack: list[str] = []
    for ln in lines[:start]:
        if m := re.match(r"namespace\s+(\S+)", ln):
            stack.append(m.group(1))
        elif m := re.match(r"section\b\s*(\S*)", ln):
            stack.append("§" + m.group(1))
        elif m := re.match(r"end\b\s*(\S*)", ln):
            if stack:
                stack.pop()
    return ".".join([s for s in stack if not s.startswith("§")] + [declared])


def references(text: str, names: dict[str, str], where: str = "", opens=()) -> set[str]:
    """Node ids whose declaration ``text`` mentions, by full name or by an unambiguous tail.

    A tail counts only where Lean could resolve it: the name written must reach the declaration
    from the referring declaration's namespace ``where`` (or an enclosing one) or from a namespace
    the file opens; otherwise `Gm` in one namespace would be taken for an unrelated `X.Gm`."""
    scopes = {""}
    parts_w = where.split(".") if where else []
    for k in range(len(parts_w) + 1):
        scopes.add(".".join(parts_w[:k]))
    for o in opens:
        scopes.add(o)
        # `open A` inside namespace N may mean N.A
        for k in range(len(parts_w) + 1):
            scopes.add(".".join(parts_w[:k] + [o]))
    tails: dict[str, set[str]] = {}
    for full, nid in names.items():
        parts = full.split(".")
        for k in range(1, len(parts) + 1):
            if ".".join(parts[:len(parts) - k]) in scopes or k >= 2 and k == len(parts) - 0:
                tails.setdefault(".".join(parts[-k:]), set()).add(nid)
            elif k >= 2:
                # a partly qualified name, e.g. `Level.Gm` written inside `Formalism.HC`
                prefix = ".".join(parts[:len(parts) - k])
                if any(s == prefix or s.endswith("." + prefix) or prefix.endswith(s) and s for s in scopes):
                    tails.setdefault(".".join(parts[-k:]), set()).add(nid)
    found = set()
    for tok in IDENT.findall(text):
        tok = tok.strip(".'")
        if tok.startswith("_root_."):
            tok = tok[len("_root_."):]
        parts = tok.split(".")
        hit = None
        for j in range(len(parts), 0, -1):      # x.2.1, h.le, foo.mp: drop projections after the name
            for k in range(j):                  # A.B.c where the node is known as B.c or c
                hit = tails.get(".".join(parts[k:j]))
                if hit:
                    break
            if hit:
                break
        if hit and len(hit) == 1:
            found |= hit
    return found


# ------------------------------------------------------------------ skeleton
def node_decls(n: dict) -> list[dict]:
    """The Lean declarations of a node: the main one first, then "also"."""
    out = [{"decl": n["decl"], "file": n.get("file"), "line": n.get("line"), "end": n.get("end"),
            "url": n.get("url")}] if n.get("decl") else []
    return out + [a for a in n.get("also", []) if a.get("decl")]


def load_skeleton(path: Path) -> dict:
    sk = json.loads(Path(path).read_text(encoding="utf-8"))
    if sk.get("schema") != "greenprint-skeleton/1":
        raise SkeletonError(f"{path}: not a greenprint skeleton (schema greenprint-skeleton/1)")
    ids = [n["id"] for n in sk["nodes"]]
    if len(ids) != len(set(ids)):
        raise SkeletonError("node ids must be unique")
    chapters = {c["id"] for c in sk.get("chapters", [])}
    for n in sk["nodes"]:
        if not re.fullmatch(r"[A-Za-z0-9:_.\-]+", n["id"]):
            raise SkeletonError(f"node id {n['id']!r}: use letters, digits and : _ . - only")
        if chapters and n.get("chapter") not in chapters:
            raise SkeletonError(f"node {n['id']}: unknown chapter {n.get('chapter')!r}")
        if not n.get("decl") and not (n.get("given") or {}).get("statement"):
            raise SkeletonError(f"node {n['id']}: a node with no Lean declaration needs a given statement")
        g = n.get("given")
        if g and g.get("source") and g["source"] not in {s["id"] for s in sk.get("sources", [])}:
            raise SkeletonError(f"node {n['id']}: given text of unknown source {g['source']!r}")
    sources = {s["id"] for s in sk.get("sources", [])}
    for f in sk.get("fragments", []):
        if f["source"] not in sources:
            raise SkeletonError(f"fragment of unknown source {f['source']!r}")
    sk["root"] = (Path(path).parent / sk["lean"]["root"]).resolve()
    if not sk["root"].is_dir():
        raise SkeletonError(f"no Lean project at {sk['root']} (\"lean\": {{\"root\": ...}} is relative to the "
                            f"skeleton's folder): clone it there, or edit the path")
    return sk


@dataclass
class Report:
    nodes: int = 0
    lean_ok: int = 0
    escapes: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)
    added_edges: list = field(default_factory=list)      # seen in the Lean text, not in the skeleton
    unseen_edges: list = field(default_factory=list)     # in the skeleton, not seen in the Lean text
    verdicts: dict = field(default_factory=dict)
    disagreements: dict = field(default_factory=dict)
    scanned_edges: int = 0                               # from greenprint's project scan
    informal: int = 0                                    # nodes with no Lean declaration
    claims: list = field(default_factory=list)           # what a blueprint claims (\\leanok) against the code
    external: int = 0                                    # declarations in Mathlib or another dependency
    graph: str = "lean"

    def lines(self) -> list[str]:
        out = [f"{self.nodes} nodes; {self.lean_ok} Lean declarations found and read"
               + (f"; {self.external} in Mathlib (not read)" if self.external else "")
               + (f"; {self.informal} informal nodes with no Lean declaration" if self.informal else "") + "."]
        if self.missing:
            out += [f"  not found: {m}" for m in self.missing]
        out.append("Escape hatches (sorry, admit, native_decide, axiom): " +
                   (", ".join(f"{k}: {v}" for k, v in self.escapes.items()) if self.escapes else "none."))
        if self.claims:
            out.append(f"What the blueprint claims against what the code shows: {len(self.claims)} difference(s).")
            out += [f"  {k}: {m}" for k, m in self.claims]
        if self.scanned_edges:
            out.append(f"Dependencies from the project scan (through declarations that are not nodes): "
                       f"{self.scanned_edges}.")
        kept = ("kept, as the skeleton says the authors' graph counts" if self.graph == "authors"
                else "kept as related, not as uses")
        out.append(f"Dependencies added from the Lean text: {len(self.added_edges)}; "
                   f"in the skeleton but not seen in the Lean text ({kept}): {len(self.unseen_edges)}.")
        out += [f"  not seen: {a} -> {b}" for a, b in self.unseen_edges]
        out += [f"  added: {a} -> {b}" for a, b in self.added_edges] if self.graph == "authors" else []
        if self.verdicts:
            from collections import Counter
            c = Counter(v["verdict"] for v in self.verdicts.values())
            out.append("Back-check of the informal statements: " + ", ".join(f"{v} {k}" for k, v in c.most_common()))
            out += [f"  {k}: {v['verdict']}: {v.get('note', '')}" for k, v in self.verdicts.items()
                    if v["verdict"] != "match"]
        if self.disagreements:
            out.append(f"Sources the writer found at odds with the Lean: {len(self.disagreements)} nodes")
            out += [f"  {k}: {d}" for k, ds in self.disagreements.items() for d in ds]
        return out


def analyse(sk: dict) -> tuple[dict[str, LeanDecl], dict[str, dict], Report]:
    """Read every declaration; work out each node's statement and proof dependencies."""
    rep = Report(nodes=len(sk["nodes"]), graph=sk.get("graph", "lean"))
    decls: dict[str, LeanDecl] = {}
    extra: dict[str, list[LeanDecl]] = {}
    names = {}
    for n in sk["nodes"]:
        if not n.get("decl"):
            rep.informal += 1
            continue
        for i, x in enumerate(node_decls(n)):
            names[x["decl"]] = n["id"]
            if not x.get("file"):
                if n.get("mathlib") or x.get("url"):
                    rep.external += 1
                else:
                    rep.missing.append(f"{x['decl']}: not found in the project or its packages")
                continue
            try:
                d = read_decl(sk["root"], x["file"], int(x["line"]), x["decl"], x.get("end"))
                rep.lean_ok += 1
            except SkeletonError as e:
                rep.missing.append(str(e))
                continue
            if i == 0:
                decls[n["id"]] = d
            else:
                extra.setdefault(n["id"], []).append(d)
            if d.full:
                names[d.full] = n["id"]
    sk["_extra"] = extra
    deps = {n["id"]: {"statement": set(), "proof": set(), "related": set()} for n in sk["nodes"]}
    scanned = {n["id"]: {"statement": set(), "proof": set()} for n in sk["nodes"]}
    for e in sk.get("edges", []):
        if e["from"] in deps and e["to"] in deps and e["from"] != e["to"]:
            if e.get("from_lean"):
                # found by greenprint's project scan (possibly through declarations that are not
                # nodes): it comes from the code, so it is kept as it is
                scanned[e["from"]][e.get("kind", "proof")].add(e["to"])
                rep.scanned_edges += 1
            else:
                deps[e["from"]][e.get("kind", "proof")].add(e["to"])
    # a skeleton made by greenprint's project scan already has every dependency, resolved name by
    # name; the text matching below is only for skeletons made some other way
    from_scan = any(e.get("from_lean") for e in sk.get("edges", []))
    for nid in list(decls) + [k for k in extra if k not in decls]:
        ds = ([decls[nid]] if nid in decls else []) + extra.get(nid, [])
        esc = sorted({e for d in ds for e in d.escapes})
        if esc:
            rep.escapes[nid] = ", ".join(esc)
        if from_scan:
            in_stmt, in_body = set(), set()
        else:
            in_stmt, in_body = set(), set()
            for d in ds:
                ns = d.full.rsplit(".", 1)[0] if "." in d.full else ""
                in_stmt |= references(d.statement, names, ns, d.opens) - {nid}
                in_body |= references(d.body, names, ns, d.opens) - {nid}
            in_body -= in_stmt
        d = ds[0]
        claimed = deps[nid]["statement"] | deps[nid]["proof"]
        for t in sorted((in_stmt | in_body) - claimed):
            rep.added_edges.append((nid, t))
        # dot notation (`Λ.Gm` for a variable Λ of the right type) cannot be resolved without types:
        # a link the skeleton claims is confirmed when the code shows `.Name` for its declaration
        for t in claimed - in_stmt - in_body:
            if t in decls:
                last = re.escape(decls[t].full.split(".")[-1])
                if any(re.search(r"\.(?:" + last + r")(?![\w'₀-₉])", x.statement) for x in ds):
                    in_stmt.add(t)
                elif any(re.search(r"\.(?:" + last + r")(?![\w'₀-₉])", x.body) for x in ds):
                    in_body.add(t)
        unseen = claimed - in_stmt - in_body
        for t in sorted(unseen):
            if t in decls:
                rep.unseen_edges.append((nid, t))
        # the Lean code decides the graph: links it doesn't show are kept as "related", not as uses,
        # unless the skeleton says that the authors' graph counts
        if rep.graph == "authors":
            unseen = set()
        deps[nid]["related"] |= unseen
        deps[nid]["statement"] = (deps[nid]["statement"] - unseen) | in_stmt | scanned[nid]["statement"]
        deps[nid]["proof"] = ((deps[nid]["proof"] - unseen) | in_body | scanned[nid]["proof"]) - deps[nid]["statement"]
    rep.claims = compare_claims(sk, decls, extra, rep)
    return decls, deps, rep


def compare_claims(sk: dict, decls: dict, extra: dict, rep: Report) -> list[tuple[str, str]]:
    """What a blueprint says about its formalisation (\\leanok, \\mathlibok) against what the code shows."""
    out = []
    for n in sk["nodes"]:
        cl = n.get("claims")
        if not cl:
            continue
        nid, want = n["id"], node_decls(n)
        if not want:
            if cl.get("statement") or cl.get("proof"):
                out.append((nid, "marked \\leanok but names no Lean declaration"))
            continue
        read = ([decls[nid]] if nid in decls else []) + extra.get(nid, [])
        found = {d.name for d in read} | {d.full for d in read}
        lost = [x["decl"] for x in want if x.get("file") is None and x["decl"] not in found]
        defn = n.get("kind") == "definition" or any(d.is_definition for d in read)
        if lost:
            if cl.get("statement") or cl.get("proof") or cl.get("mathlib"):
                mark = "\\mathlibok" if cl.get("mathlib") else "\\leanok"
                out.append((nid, f"marked {mark} but "
                                 f"{', '.join(lost)} {'is' if len(lost) == 1 else 'are'} not in the code"))
            continue
        esc = rep.escapes.get(nid)
        if esc and (cl.get("proof") or (defn and cl.get("statement"))):
            out.append((nid, f"marked \\leanok but its Lean text contains {esc}"))
        elif not esc and not cl.get("mathlib"):
            if defn and not cl.get("statement"):
                out.append((nid, "defined in the code but not marked \\leanok"))
            elif not defn and not cl.get("proof"):
                what = "proved in the code (no sorry in its own text)" if cl.get("statement") else \
                    "stated and proved in the code (no sorry in its own text)"
                out.append((nid, f"{what} but not marked \\leanok" + ("" if cl.get("statement") else " at all")))
        pk = {x.get("package") for x in want}
        if cl.get("mathlib") and "mathlib" not in pk:
            where = ", ".join(sorted({x["file"] for x in want if x.get("file")}))
            out.append((nid, f"marked \\mathlibok but declared in {where}"))
    return out


# ------------------------------------------------------------------ prompts
SYSTEM = """You write a mathematical blueprint, in the style of leanblueprint, for an existing Lean 4 formalisation that has none.
Readers are mathematicians: be precise, use standard notation, keep it short.
Rules:
- The informal statement must say exactly what the Lean statement says: same hypotheses, same conclusion, no weaker, no stronger. Name Lean-specific conventions when they matter (e.g. junk values, coercions, the form of a hypothesis).
- The proof sketch follows the Lean proof's structure and says which results it uses. Refer to another node only as \\ref{id}, with the ids given to you; otherwise describe the step in words.
- The Lean code is authoritative. The texts you are given may be informal, stale or wrong: use them for ideas, motivation and names, follow the Lean where they disagree, and list each disagreement.
- Paraphrase the texts; never copy more than a few words from any of them. Do not quote the Lean code.
- LaTeX only for the mathematics: inline $...$, display \\[...\\]; no \\cite, \\label, \\lean, \\uses, \\leanok (they are added for you), no environments other than itemize/enumerate.
- Answer with JSON only, no code fences."""

NODE_FORMAT = """Answer with JSON: {"title": "a short descriptive title (2-6 words, plain text)",
 "statement": "the informal statement (LaTeX)",
 "proof": "the proof sketch (LaTeX)" or "" for a definition,
 "used_sources": ["ids of the sources you drew on"],
 "disagreements": ["each point where a source says something the Lean does not support, in one sentence"]}"""


def node_prompt(sk: dict, n: dict, d: LeanDecl, deps: dict, by_id: dict, frags: list[dict],
                srcs: dict, chapter: str) -> str:
    def dep_lines(key):
        return "\n".join(f"- \\ref{{{t}}}: {by_id[t].get('decl') or '(no Lean declaration)'}" + (f" ({by_id[t]['title']})" if by_id[t].get("title") else "")
                         for t in sorted(deps[key])) or "- (none)"
    body = d.body if len(d.body) < 6000 else d.body[:6000] + "\n... (truncated)"
    texts = "\n\n".join(
        f"[{f['source']}: {srcs[f['source']]['title']}, {AUTHORITY.get(srcs[f['source']]['authority'], '')}]\n{f['text'].strip()}"
        for f in frags) or "(no text about this declaration)"
    return f"""Blueprint: {sk['title']}
Chapter: {chapter}
Node id: {n['id']}; Lean declaration {d.full or d.name} ({d.keyword}), {d.file}:{d.line}

LEAN STATEMENT:
{d.statement}

LEAN PROOF OR DEFINITION BODY:
{body or '(none)'}

RESULTS THAT APPEAR IN ITS STATEMENT:
{dep_lines('statement')}

RESULTS ITS PROOF USES:
{dep_lines('proof')}

RELATED RESULTS (linked by the texts, not used by this Lean code):
{dep_lines('related')}

TEXTS WRITTEN ABOUT IT:
{texts}

{"This is a definition: give the definition in words and formulas, and leave the proof empty." if d.is_definition else ""}
{NODE_FORMAT}"""


CHECK_SYSTEM = """You check a blueprint against the Lean code it describes. You did not write the blueprint.
Compare the informal statement with the Lean statement: hypotheses, quantifiers, conclusion, special cases.
Answer with JSON only: {"verdict": "match" | "mismatch" | "unclear", "note": "one or two sentences: what differs, or why it is unclear; empty if it matches"}"""


def check_prompt(d: LeanDecl, statement: str, also=()) -> str:
    more = "".join(f"""
LEAN STATEMENT ({x.name}, {x.keyword}), formalising the same result:
{x.statement}
""" for x in also)
    together = ("\nThe informal statement is formalised by these declarations together; it matches when "
                "they say together what it says.\n" if also else "")
    # A definition's content is its body, and the informal statement describes that body, so the
    # checker has to see it. For a theorem the signature already carries the whole claim.
    body = f"""
LEAN DEFINITION BODY:
{d.body}
""" if d.is_definition and d.body.strip() else ""
    asks = ("the Lean statements say" if also else
            "the Lean definition does" if body else "the Lean statement says")
    return f"""LEAN STATEMENT ({d.name}, {d.keyword}):
{d.statement}
{body}{more}{together}
INFORMAL STATEMENT IN THE BLUEPRINT:
{statement}

Does the informal statement say exactly what {asks}?"""


CHAPTER_FORMAT = """Answer with JSON: {"intro": "one or two paragraphs (LaTeX) introducing the chapter for a mathematician: what it does, how it fits the whole proof, and where its ideas come from; refer to nodes only as \\ref{id}"}"""


def chapter_prompt(sk: dict, ch: dict, members: list[dict], frags: list[dict], srcs: dict, done: dict) -> str:
    lines = "\n".join(f"- \\ref{{{m['id']}}} {done.get(m['id'], {}).get('title', m.get('decl') or m['id'])}: "
                      f"{_plain(done.get(m['id'], {}).get('statement', ''))[:300]}" for m in members)
    texts = "\n\n".join(f"[{f['source']}: {srcs[f['source']]['title']}, {AUTHORITY.get(srcs[f['source']]['authority'], '')}]\n"
                        f"{f['text'].strip()}" for f in frags) or "(none)"
    others = ", ".join(c["title"] for c in sk["chapters"] if c["id"] != ch["id"])
    return f"""Blueprint: {sk['title']}
Chapter: {ch['title']} (other chapters: {others})

ITS RESULTS:
{lines}

TEXTS WRITTEN ABOUT THIS PART OF THE PROOF:
{texts}

{CHAPTER_FORMAT}"""


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


# ------------------------------------------------------------------ the run
def digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Writer:
    def __init__(self, sk: dict, store_path: Path, backend, checker=None, log=print, force=False,
                 purpose: str = PURPOSE):
        self.sk, self.store_path, self.backend, self.log = sk, Path(store_path), backend, log
        self.checker = checker or backend
        self.force = force
        lead = purpose.strip() + "\n\n" if purpose and purpose.strip() else ""
        self.system, self.check_system = lead + SYSTEM, lead + CHECK_SYSTEM
        self.store = (json.loads(self.store_path.read_text(encoding="utf-8")) if self.store_path.exists()
                      else {"nodes": {}, "checks": {}, "chapters": {}})
        self.by_id = {n["id"]: n for n in sk["nodes"]}
        self.srcs = {s["id"]: s for s in sk.get("sources", [])}
        self.chapters = {c["id"]: c for c in sk.get("chapters", [])}
        self.pending: list[str] = []
        self.refused: list[str] = []
        self.unusable: list[str] = []
        # answers kept in files are the source of truth: reread them on every run, so edits count
        self.fresh = _takes_key(backend)

    def save(self):
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(self.store, indent=1, ensure_ascii=False), encoding="utf-8")

    def ask(self, backend, system, prompt, key, check):
        for attempt in range(2):
            try:
                raw = backend.complete(system, prompt, key=key) if _takes_key(backend) else backend.complete(system, prompt)
            except Pending:
                self.pending.append(key)
                return None
            except BackendError as e:
                if not e.refused:
                    raise
                self.refused.append(key)        # declined by the provider: skip it, report it
                self.log(f"  {key}: declined by the provider; skipped")
                return None
            try:
                out = parse_json(raw)
                check(out)
                return out
            except (ValueError, KeyError, TypeError, AssertionError) as e:
                if _takes_key(backend):
                    raise SkeletonError(f"answer {key} is not usable: {e}")
                prompt += f"\n\nYour previous answer could not be used ({e}). Answer again with valid JSON only."
        self.unusable.append(key)          # skipped, like a declined request: a rerun tries again
        self.log(f"  {key}: no usable JSON twice in a row; skipped")
        return None

    def fragments(self, nid=None, chapter=None):
        return [f for f in self.sk.get("fragments", [])
                if (nid and nid in f.get("nodes", [])) or (chapter and chapter in f.get("chapters", []))]

    def run(self, decls, deps, rep: Report):
        recs, checks = self.store["nodes"], self.store["checks"]
        extra = self.sk.get("_extra", {})
        for n in self.sk["nodes"]:
            nid = n["id"]
            g = n.get("given")
            if g and g.get("statement"):
                # the authors' text is kept as it is: nothing for the model to write
                recs[nid] = r = {"title": g.get("title") or n.get("title") or nid, "statement": g["statement"],
                                 "proof": g.get("proof", ""), "used_sources": [g["source"]] if g.get("source") else [],
                                 "_given": True}
                if nid not in decls:
                    continue
                d = decls[nid]
            else:
                if nid not in decls:
                    continue
                d = decls[nid]
                ch = self.chapters.get(n.get("chapter"), {}).get("title", "")
                prompt = node_prompt(self.sk, n, d, deps[nid], self.by_id, self.fragments(nid), self.srcs, ch)
                src = digest(prompt)
                r = recs.get(nid)
            if not g and (not r or self.fresh or (r.get("_src") != src and not r.get("_human") and self.force)):
                def ok(o, defn=d.is_definition):
                    assert isinstance(o["statement"], str) and o["statement"].strip() and isinstance(o["title"], str)
                    assert defn or (isinstance(o.get("proof"), str) and o["proof"].strip()), "the proof is missing"
                out = self.ask(self.backend, self.system, prompt, f"node-{nid}", ok)
                if out is None:
                    continue
                out["_src"] = src
                recs[nid] = r = out
                self.save()
            c = checks.get(nid)
            also = extra.get(nid, [])
            csrc = digest(d.statement, r["statement"], [x.statement for x in also])
            if not c or c.get("_src") != csrc or _takes_key(self.checker):
                def ok2(o):
                    assert o["verdict"] in ("match", "mismatch", "unclear")
                out = self.ask(self.checker, self.check_system, check_prompt(d, r["statement"], also), f"check-{nid}", ok2)
                if out is None:
                    continue
                out["_src"] = csrc
                checks[nid] = c = out
                self.save()
            rep.verdicts[nid] = c
            if r.get("disagreements"):
                rep.disagreements[nid] = r["disagreements"]
        if self.pending:
            return
        for ch in self.sk.get("chapters", []):
            if "intro" in ch:                      # given, possibly empty: no model writes it
                self.store["chapters"][ch["id"]] = {"intro": ch["intro"], "_given": True}
                continue
            members = [n for n in self.sk["nodes"] if n.get("chapter") == ch["id"] and n["id"] in recs]
            prompt = chapter_prompt(self.sk, ch, members, self.fragments(chapter=ch["id"]), self.srcs, recs)
            src = digest(prompt)
            r = self.store["chapters"].get(ch["id"])
            if r and not self.fresh and (r.get("_human") or r.get("_src") == src or not self.force):
                continue
            def ok3(o):
                assert isinstance(o["intro"], str) and o["intro"].strip()
            out = self.ask(self.backend, self.system, prompt, f"chapter-{ch['id']}", ok3)
            if out is None:
                continue
            out["_src"] = src
            self.store["chapters"][ch["id"]] = out
            self.save()


def _takes_key(backend) -> bool:
    import inspect
    try:
        return "key" in inspect.signature(backend.complete).parameters
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ LaTeX
ENV = {"theorem": "theorem", "lemma": "lemma", "proposition": "proposition", "corollary": "corollary",
       "definition": "definition"}

MACROS = r"""% greenprint: provenance of each node's text, and a note about the whole blueprint
\providecommand{\provenance}[1]{\par\smallskip{\footnotesize\textit{Written from:} #1}\par}
\providecommand{\nolean}{}
\providecommand{\blueprintnotice}[1]{\begin{center}\fbox{\parbox{0.9\linewidth}{\small #1}}\end{center}}
"""


def env_of(n: dict, d: LeanDecl | None) -> str:
    if d is not None and d.is_definition or n.get("kind") in ("definition", "notation"):
        return "definition"
    return ENV.get(n.get("kind", ""), "lemma")


def tex_escape(s: str) -> str:
    return re.sub(r"([#%&_{}])", r"\\\1", s).replace("~", r"\textasciitilde{}")


def provenance(n: dict, r: dict, c: dict | None, srcs: dict) -> str:
    used = [srcs[s] for s in r.get("used_sources", []) if s in srcs]
    if r.get("_given"):
        who = "; ".join(f"{tex_escape(s['title'])} ({AUTHORITY.get(s['authority'], s['authority'])})" for s in used) \
            or "the skeleton"
        text = who + ", kept as written"
        if not n.get("decl"):
            return text + "; no Lean declaration states this step."
        if n.get("mathlib"):
            return text + "; the result is in Mathlib."
        if c:
            text += {"match": "; the statement was checked against the Lean statement",
                     "mismatch": "; the check against the Lean statement found a difference: " + tex_escape(c.get("note", "").rstrip(".")),
                     "unclear": "; the check against the Lean statement was inconclusive: " + tex_escape(c.get("note", "").rstrip("."))}[c["verdict"]]
        return text + "."
    parts = ["the Lean code"] + [f"{tex_escape(s['title'])} ({AUTHORITY.get(s['authority'], s['authority'])})" for s in used]
    text = "; ".join(parts) + ". Machine-written"
    if c:
        text += {"match": "; the statement was checked against the Lean statement",
                 "mismatch": "; the check against the Lean statement found a difference: " + tex_escape(c.get("note", "").rstrip(".")),
                 "unclear": "; the check against the Lean statement was inconclusive: " + tex_escape(c.get("note", "").rstrip("."))}[c["verdict"]]
    if n.get("evidence"):
        text += ". " + tex_escape(n["evidence"])
    return text + "."


def write_latex(sk: dict, decls: dict, deps: dict, store: dict, out: Path) -> list[Path]:
    """Write blueprint/src/{web.tex, content.tex, macros/common.tex, chapter/*.tex}."""
    out = Path(out)
    (out / "chapter").mkdir(parents=True, exist_ok=True)
    (out / "macros").mkdir(parents=True, exist_ok=True)
    srcs = {s["id"]: s for s in sk.get("sources", [])}
    recs, checks = store["nodes"], store["checks"]
    written = []
    lean = sk["lean"]
    (out / "macros" / "common.tex").write_text(MACROS + sk.get("macros", ""), encoding="utf-8")
    web = [r"\documentclass{report}", r"\usepackage{amssymb, amsthm, amsmath}", r"\usepackage{hyperref}",
           r"\usepackage[showmore, dep_graph]{blueprint}", r"\input{macros/common}",
           r"\newtheorem{theorem}{Theorem}[chapter]", r"\newtheorem{proposition}[theorem]{Proposition}",
           r"\newtheorem{lemma}[theorem]{Lemma}", r"\newtheorem{corollary}[theorem]{Corollary}",
           r"\theoremstyle{definition}", r"\newtheorem{definition}[theorem]{Definition}", "",
           rf"\title{{{tex_escape(sk['title'])}}}"]
    if lean.get("repo_url"):
        web.append(rf"\github{{{lean['repo_url']}}}")
    if sk.get("home"):
        web.append(rf"\home{{{sk['home']}}}")
    web += ["", r"\begin{document}", r"\maketitle", r"\input{content}", r"\end{document}", ""]
    (out / "web.tex").write_text("\n".join(web), encoding="utf-8")
    content = ["% Written by greenprint blueprint from a skeleton; edit the answers, not this file, which is overwritten.",
               rf"\blueprintnotice{{{sk.get('notice', 'This blueprint was written by a language model from the Lean code.')}}}", ""]
    if sk.get("preface"):
        content += [sk["preface"], ""]
    for ch in sk.get("chapters", []):
        members = [n for n in sk["nodes"] if n.get("chapter") == ch["id"] and n["id"] in recs and
                   (n["id"] in decls or not n.get("decl") or n.get("mathlib") or n.get("given"))]
        if not members:
            continue
        # a title with maths in it is already LaTeX: escaping it would break the formula
        ctitle = ch.get("title_tex") or (ch["title"] if "$" in ch["title"] else tex_escape(ch["title"]))
        lines = [rf"\chapter{{{ctitle}}}", rf"\label{{chapter:{ch['id']}}}", ""]
        intro = store["chapters"].get(ch["id"], {}).get("intro")
        if intro:
            lines += [intro.strip(), ""]
        extra = sk.get("_extra", {})
        for n in members:
            nid, d, r = n["id"], decls.get(n["id"]), recs[n["id"]]
            env = env_of(n, d)
            # a definition's body is its content: what it uses counts for its statement
            st = sorted((deps[nid]["statement"] | (deps[nid]["proof"] if env == "definition" else set())) & set(recs))
            pr = sorted(deps[nid]["proof"] & set(recs))
            ds = ([d] if d else []) + extra.get(nid, [])
            names = [x.full or x.name for x in ds] if ds else [x["decl"] for x in node_decls(n)]
            if n.get("mathlib") and ds:
                names = [x["decl"] for x in node_decls(n)]
            read = d is not None and len(ds) == len([x for x in node_decls(n) if x.get("file")])
            ok = bool(n.get("mathlib")) or (read and not any(x.escapes for x in ds))
            title = r["title"] if r.get("_given") else tex_escape(r["title"])
            title = "{" + title + "}" if "[" in title or "]" in title else title
            lines += [rf"\begin{{{env}}}[{title}]", rf"\label{{{nid}}}"]
            if names:
                lines.append(rf"\lean{{{', '.join(names)}}}")
            if not n.get("decl"):
                lines.append(r"\nolean")
            if n.get("mathlib"):
                lines.append(r"\mathlibok")
            elif ok and names:
                lines.append(r"\leanok")
            if st:
                lines.append(rf"\uses{{{', '.join(st)}}}")
            lines += [r["statement"].strip(), rf"\provenance{{{provenance(n, r, checks.get(nid), srcs)}}}", rf"\end{{{env}}}"]
            if env != "definition" and (r.get("proof", "").strip() or not r.get("_given")):
                lines += [r"\begin{proof}"] + ([r"\leanok"] if ok and names and not n.get("mathlib") else []) + \
                         ([rf"\uses{{{', '.join(pr)}}}"] if pr else []) + [r.get("proof", "").strip(), r"\end{proof}"]
            lines.append("")
        p = out / "chapter" / f"{ch['id']}.tex"
        p.write_text("\n".join(lines), encoding="utf-8")
        written.append(p)
        content.append(rf"\input{{chapter/{ch['id']}}}")
    (out / "content.tex").write_text("\n".join(content) + "\n", encoding="utf-8")
    written = [out / "web.tex", out / "content.tex"] + written
    # every declaration's source line at the pinned commit, for greenprint's [project] lean_links
    if lean.get("repo_url") and lean.get("commit"):
        every = list(decls.values()) + [x for xs in sk.get("_extra", {}).values() for x in xs]
        links = {d.full or d.name: f"{lean['repo_url'].rstrip('/')}/blob/{lean['commit']}/{lean.get('url_prefix', '')}"
                                   f"{d.file}#L{d.line}" for d in every}
        # declarations that were not read here (in Mathlib, say) keep the link the skeleton gives
        for n in sk["nodes"]:
            for x in node_decls(n):
                if x.get("url") and x["decl"] not in links:
                    links[x["decl"]] = x["url"]
        p = out.parent / "lean-links.json"
        p.write_text(json.dumps(links, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(p)
    return written
