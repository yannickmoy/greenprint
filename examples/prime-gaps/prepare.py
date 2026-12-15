#!/usr/bin/env python3
"""Build skeleton.json from Axiom Math's blueprint of the bounded-gaps-between-primes proof.

    python prepare.py --page PAGE/index.html --lean PRIMEGAPSLIB [-o skeleton.json] [--entities entities.json]

PAGE/index.html  Axiom's interactive blueprint, https://primegaps.axiommath.ai/paper/ (Apache-2.0), saved
                 with  wget --mirror --no-parent --page-requisites -P primegaps https://primegaps.axiommath.ai/paper/
PRIMEGAPSLIB     a clone of https://github.com/AxiomMath/PrimeGapsLib (Apache-2.0)

Axiom's blueprint is a web page of its own design, not a leanblueprint or Verso site: a pandoc rendering
of their LaTeX, with every formula typeset to HTML by KaTeX and no TeX left in the page. This script
reads it back:

* every formula is turned back into LaTeX from KaTeX's boxes (greenprint/katex2tex.py); check_math.py
  renders the result again with KaTeX and compares it with the page, formula by formula;
* each of the 255 entries (definition, lemma, ...) becomes a node, with its number, title, statement,
  proof, its "Uses" lists and its links to Lean declarations; the authors' text is kept as written
  ("given"), so greenprint only checks each statement against its Lean declarations;
* entries with several Lean declarations keep them all (the first is the node's main declaration);
  entries with none are informal nodes; Mathlib declarations are marked as such;
* the chapters are the sections of the blueprint, with their prose as chapter introductions;
* the dependency graph is the authors' ("graph": "authors"): greenprint still reports where the Lean
  code shows a different dependency.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import lxml.html as LH

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.katex2tex import classes, convert   # noqa: E402

REPO = "https://github.com/AxiomMath/PrimeGapsLib"
HOME = "https://primegaps.axiommath.ai/"
TEXT_ESC = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
            "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "\\": r"\textbackslash{}",
            "\u00a0": "~", "\u200b": ""}
LEAN_URL = re.compile(r"/blob/[^/]+/(.+?\.lean)#L(\d+)(?:-L(\d+))?")
KINDS = ("theorem", "proposition", "lemma", "sublemma", "corollary", "definition", "notation", "remark")


def esc(s):
    return "".join(TEXT_ESC.get(c, c) for c in (s or ""))


class Prose:
    """HTML (pandoc + KaTeX) to LaTeX for running text."""

    def __init__(self, labels: set, chapters: set):
        self.labels, self.chapters, self.refs = labels, chapters, set()

    def node(self, el) -> str:
        if not isinstance(el.tag, str):
            return esc(el.tail)
        cl = classes(el)
        tail = esc(el.tail)
        if "math" in cl and el.tag == "span":
            k = el.xpath('.//span[contains(concat(" ",@class," ")," katex ")]')
            if not k:
                return tail
            tex, display, _ = convert(k[0])
            return ("\n\\[" + tex + "\\]\n" if display else "$" + tex + "$") + tail
        inner = esc(el.text) + "".join(self.node(c) for c in el)
        t = el.tag
        if t == "a":
            ref, txt = el.get("data-reference"), "".join(el.itertext())
            if ref and ref in self.labels:
                self.refs.add(ref)
                m = re.match(r"^(.*?)\s*[\d.]+$", txt)
                return ((m.group(1) + "~") if m and m.group(1) else "") + "\\ref{" + ref + "}" + tail
            if ref and ref in self.chapters:
                m = re.match(r"^(.*?)\s*[\d.]+$", txt)
                return ((m.group(1) + "~") if m and m.group(1) else "") + "\\ref{chapter:" + chapter_id(ref) + "}" + tail
            href = el.get("href") or ""
            if href.startswith("http") and not ref:
                return "\\href{" + href.replace("%", r"\%").replace("#", r"\#") + "}{" + inner + "}" + tail
            return esc(txt) + tail             # equation numbers, footnote marks, local anchors
        if t in ("em", "i"):
            return "\\emph{" + inner + "}" + tail
        if t in ("strong", "b"):
            return "\\textbf{" + inner + "}" + tail
        if t == "code":
            return "\\texttt{" + inner + "}" + tail
        if t == "p":
            return inner.strip() + "\n\n" + tail
        if t in ("ol", "ul"):
            env = "enumerate" if t == "ol" else "itemize"
            items = "".join("\\item " + self.inner(li).strip() + "\n" for li in el if li.tag == "li")
            return "\n\\begin{" + env + "}\n" + items + "\\end{" + env + "}\n" + tail
        if t == "br":
            return "\\\\\n" + tail
        if t == "sup":
            return tail                        # footnote marks
        return inner + tail

    def inner(self, el) -> str:
        tail, el.tail = el.tail, None
        try:
            return self.node(el)
        finally:
            el.tail = tail

    def block(self, els) -> str:
        out = "".join(self.inner(e) + "\n\n" for e in els)
        out = re.sub(r"[ \t]+\n", "\n", out)
        return re.sub(r"\n{3,}", "\n\n", out).strip()


def chapter_id(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.\-]", "-", s)


def split_title(tex: str):
    t = tex.lstrip()
    if not t.startswith("("):
        return "", t.lstrip(" .")
    depth = 0
    for i, ch in enumerate(t):
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0:
            return t[1:i].strip(), re.sub(r"^\s*\.\s*", "", t[i + 1:])
    return "", tex


def strip_emph(s: str) -> str:
    s = s.strip()
    if s.startswith("\\emph{"):
        depth = 0
        for i in range(5, len(s)):
            depth += s[i] == "{"
            depth -= s[i] == "}"
            if depth == 0:
                return s[6:i].strip() if s[i + 1:].strip() == "" else s
    return s


def unitalic(text: str) -> str:
    """Theorem statements come in italics: drop an \\emph that covers a whole paragraph."""
    return "\n\n".join(strip_emph(p) for p in re.split(r"\n\s*\n", text))


def read_page(path: str) -> dict:
    page = LH.parse(path).getroot()
    art = page.xpath('//article[contains(@class,"full-blueprint")]')[0]
    labels = set(page.xpath('//div[contains(@class,"blueprint-entity")]/@data-label'))
    heads = set(art.xpath('./h1/@id | ./h2/@id'))
    chapters, entities = [], []
    cur_ch = cur_sec = last = None
    prose = []

    def flush():
        nonlocal prose
        if prose and (cur_sec or cur_ch):
            text = Prose(labels, heads).block(prose)
            if text:
                (cur_sec or cur_ch).setdefault("prose", []).append(text)
        prose = []

    for el in art:
        if not isinstance(el.tag, str):
            continue
        cl = classes(el)
        if el.tag in ("h1", "h2"):
            flush()
            last = None
            num = el.xpath('.//span[contains(@class,"secno") or contains(@class,"secnum")]')
            no = num[0].text_content().strip() if num else ""
            for n in num:
                n.drop_tree()
            title = re.sub(r"\s+", " ", Prose(labels, heads).block([el]))
            if el.tag == "h1":
                cur_ch, cur_sec = {"id": el.get("id"), "number": no, "title": title, "sections": []}, None
                chapters.append(cur_ch)
            else:
                cur_sec = {"id": el.get("id"), "number": no, "title": title}
                cur_ch["sections"].append(cur_sec)
            continue
        if "blueprint-entity" in cl:
            flush()
            P = Prose(labels, heads)
            ps = [c for c in el if isinstance(c.tag, str)]
            head, strong = ps[0], ps[0].find("strong")
            number = strong.text_content().strip() if strong is not None else ""
            if strong is not None:
                tail = strong.tail
                head.remove(strong)
                head.text = (head.text or "") + (tail or "")
            title, rest = split_title(P.block([head]))
            more = P.block(ps[1:])
            last = {"label": el.get("data-label"), "kind": next(k for k in KINDS if k in cl), "number": number,
                    "title": title, "status": el.get("data-status"), "chapter": cur_ch["id"],
                    "section": cur_sec["id"] if cur_sec else None,
                    "statement": unitalic(rest + ("\n\n" + more if more else "")).strip(),
                    "statement_refs": sorted(P.refs), "lean": [], "uses_statement": [], "uses_proof": [],
                    "proof": "", "proof_refs": []}
            entities.append(last)
            continue
        if last is not None and "leanlinks" in cl:
            for a in el.xpath('.//a[contains(@class,"lean-link")]'):
                m = LEAN_URL.search(a.get("href"))
                last["lean"].append({"decl": a.text_content().strip(), "url": a.get("href"),
                                     "file": m.group(1) if m else None, "line": int(m.group(2)) if m else None,
                                     "end": int(m.group(3) or m.group(2)) if m else None})
            continue
        if last is not None and ("uses-statement" in cl or "uses-proof" in cl):
            key = "uses_statement" if "uses-statement" in cl else "uses_proof"
            last[key] += [a.get("data-reference") for a in el.xpath('.//a[@data-reference]')]
            continue
        if last is not None and "proof" in cl:
            for u in el.xpath('.//div[contains(@class,"uses-proof") or contains(@class,"uses-statement")]'):
                key = "uses_proof" if "uses-proof" in u.get("class") else "uses_statement"
                last[key] += [a.get("data-reference") for a in u.xpath('.//a[@data-reference]')]
                u.drop_tree()
            P = Prose(labels, heads)
            ps = [c for c in el if isinstance(c.tag, str)]
            em = ps[0].find("em") if ps else None
            if em is not None and em.text_content().strip().startswith("Proof"):
                tail = em.tail
                ps[0].remove(em)
                ps[0].text = (ps[0].text or "") + (tail or "")
            last["proof"] = re.sub(r"\s*~?\s*[◻□∎]\s*$", "", P.block(ps).strip())
            last["proof_refs"] = sorted(P.refs)
            continue
        if "nota-uses" in cl:
            continue
        last = None
        prose.append(el)
    flush()
    return {"chapters": chapters, "entities": entities}


# Axiom's blueprint links no declaration to its main theorem; the repository's formalization.yaml
# names the main results, in PrimeGaps/Bounded246.lean. They are added here (and only here).
EXTRA_LEAN = {"thm_246": [
    {"decl": "bombieriVinogradov_implies_frequently_prime_gap_le_246", "file": "PrimeGaps/Bounded246.lean", "line": 21},
    {"decl": "bombieriVinogradov_implies_prime_gap_le_246", "file": "PrimeGaps/Bounded246.lean", "line": 25},
    {"decl": "bombieriVinogradov_implies_nth_prime_gap_le_246", "file": "PrimeGaps/Bounded246.lean", "line": 29}]}


def build(data: dict, lean_root: Path, out: Path) -> dict:
    E = data["entities"]
    labels = {e["label"] for e in E}
    used_chapters = {e["chapter"] for e in E}
    chapters = []
    preface = []
    for c in data["chapters"]:
        if c["id"] in ("references", "notation-index", None):
            continue
        parts = list(c.get("prose", []))
        for s in c["sections"]:
            if s.get("prose"):
                parts.append("\\paragraph{" + s["number"] + " " + s["title"] + ".} " + "\n\n".join(s["prose"]))
        if c["id"] not in used_chapters:          # introduction and overview: no entries
            preface.append("\\section*{" + c["number"] + " " + c["title"] + "}\n\n" + "\n\n".join(parts))
            continue
        chapters.append({"id": chapter_id(c["id"]), "title": re.sub(r"\$[^$]*\$", "", c["title"]).strip(),
                         "title_tex": c["title"], "intro": "\n\n".join(parts) or None})
    nodes, edges = [], []
    for e in E:
        lean = [x for x in e["lean"] if x["decl"]] or \
            [dict(x, end=x["line"], url=None) for x in EXTRA_LEAN.get(e["label"], [])]
        mathlib = bool(lean) and all("mathlib4_docs" in (x["url"] or "") for x in lean)
        n = {"id": e["label"], "chapter": chapter_id(e["chapter"]),
             "kind": {"sublemma": "lemma", "notation": "definition"}.get(e["kind"], e["kind"]),
             "number": e["number"], "axiom_status": e["status"],
             "given": {"source": "axiom", "title": e["title"] or e["number"], "statement": e["statement"],
                       "proof": e["proof"]}}
        if lean:
            first, rest = lean[0], lean[1:]
            n.update(decl=first["decl"], file=first["file"], line=first["line"], end=first["end"])
            if not first["file"]:
                n["url"] = first["url"]
            if mathlib:
                n["mathlib"] = True
            if rest:
                n["also"] = [dict({"decl": x["decl"], "file": x["file"], "line": x["line"], "end": x["end"]},
                                  **({"url": x["url"]} if not x["file"] else {})) for x in rest]
        nodes.append(n)
        st = (set(e["uses_statement"]) | set(e["statement_refs"])) & labels - {e["label"]}
        pr = (set(e["uses_proof"]) | set(e["proof_refs"])) & labels - {e["label"]} - st
        edges += [{"from": e["label"], "to": t, "kind": "statement"} for t in sorted(st)]
        edges += [{"from": e["label"], "to": t, "kind": "proof"} for t in sorted(pr)]
    commit = subprocess.run(["git", "-C", str(lean_root), "rev-parse", "HEAD"], capture_output=True,
                            text=True).stdout.strip()
    return {
        "schema": "greenprint-skeleton/1",
        "title": "Bounded gaps between primes: H₁ ≤ 246",
        "home": HOME,
        "graph": "authors",
        "notice": ("This blueprint is Axiom Math's blueprint of the Lean proof that infinitely many pairs of primes "
                   "differ by at most 246 (PrimeGapsLib, Apache-2.0), read back from their web page: the statements "
                   "and proofs are the authors' text, with each formula rebuilt in LaTeX from the page. "
                   "greenprint has checked each statement that has Lean declarations against them with a "
                   "language model; it did not build the Lean code."),
        "preface": "\n\n".join(preface),
        "lean": {"root": os.path.relpath(lean_root.absolute(), out.absolute().parent),
                 "repo_url": REPO, "commit": commit},
        "sources": [{"id": "axiom", "title": "Axiom Math's blueprint of PrimeGapsLib", "author": "Axiom Math",
                     "url": HOME + "paper/", "licence": "Apache-2.0", "authority": "author", "reuse": "quote"}],
        "chapters": chapters,
        "nodes": nodes,
        "edges": edges,
        "fragments": [],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--page", required=True)
    ap.add_argument("--lean", required=True)
    ap.add_argument("-o", "--output", default="skeleton.json")
    ap.add_argument("--entities", help="also write what was read from the page, as JSON")
    a = ap.parse_args()
    data = read_page(a.page)
    if a.entities:
        Path(a.entities).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    sk = build(data, Path(a.lean), Path(a.output))
    Path(a.output).write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    from collections import Counter
    print(f"{len(sk['nodes'])} nodes in {len(sk['chapters'])} chapters, {len(sk['edges'])} edges; "
          f"with Lean: {sum(1 for n in sk['nodes'] if n.get('decl'))}, "
          f"in Mathlib: {sum(1 for n in sk['nodes'] if n.get('mathlib'))}; "
          f"kinds: {dict(Counter(n['kind'] for n in sk['nodes']))}")


if __name__ == "__main__":
    main()
