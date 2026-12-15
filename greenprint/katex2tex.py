"""Turn KaTeX's HTML output (class="katex-html") back into LaTeX.

KaTeX keeps no source in its HTML-only output, so the TeX is rebuilt from the box structure:
sub/superscripts and fractions from the vertical offsets of their parts, operators with limits,
accents, square roots, arrays and cases, \\text, font classes, and a table of Unicode symbols.
Spacing that KaTeX inserts by itself is dropped. The result is checked by rendering it again
with KaTeX and comparing the visible text (see roundtrip.js).
"""
from __future__ import annotations

import re

SYM = {
    "≤": r"\le", "≥": r"\ge", "≠": r"\ne", "∈": r"\in", "∉": r"\notin", "∋": r"\ni", "⊂": r"\subset",
    "⊆": r"\subseteq", "⊃": r"\supset", "⊇": r"\supseteq", "→": r"\to", "←": r"\leftarrow", "↦": r"\mapsto",
    "∣": r"\mid", "∤": r"\nmid", "≡": r"\equiv", "≪": r"\ll", "≫": r"\gg", "∼": r"\sim", "≈": r"\approx",
    "≃": r"\simeq", "≅": r"\cong", "≍": r"\asymp", "×": r"\times", "⋅": r"\cdot", "∗": "*", "−": "-",
    "±": r"\pm", "∓": r"\mp", "∞": r"\infty", "∂": r"\partial", "…": r"\ldots", "⋯": r"\cdots",
    "⋮": r"\vdots", "⋱": r"\ddots", "∀": r"\forall", "∃": r"\exists", "∄": r"\nexists", "∖": r"\setminus",
    "∪": r"\cup", "∩": r"\cap", "⋃": r"\bigcup", "⋂": r"\bigcap", "∑": r"\sum", "∏": r"\prod",
    "∫": r"\int", "∬": r"\iint", "∮": r"\oint", "∘": r"\circ", "′": r"\prime", "″": r"\prime\prime",
    "∅": r"\emptyset", "⌊": r"\lfloor", "⌋": r"\rfloor", "⌈": r"\lceil", "⌉": r"\rceil",
    "⟨": r"\langle", "⟩": r"\rangle", "∧": r"\land", "∨": r"\lor", "¬": r"\neg", "⇒": r"\Rightarrow",
    "⟹": r"\implies", "⟸": r"\impliedby", "⟺": r"\iff", "⇔": r"\Leftrightarrow", "↔": r"\leftrightarrow",
    "⟶": r"\longrightarrow", "⟼": r"\longmapsto", "↪": r"\hookrightarrow", "≺": r"\prec", "≻": r"\succ",
    "⊥": r"\perp", "ℓ": r"\ell", "∇": r"\nabla", "√": r"\surd", "⩽": r"\leqslant", "⩾": r"\geqslant",
    "≔": r"\coloneqq", "♯": r"\sharp", "∥": r"\|", "⊕": r"\oplus", "⊗": r"\otimes", "⊙": r"\odot",
    "∝": r"\propto", "≲": r"\lesssim", "≳": r"\gtrsim", "≦": r"\leqq", "≧": r"\geqq", "◻": r"\square",
    "□": r"\square", "∎": r"\blacksquare", "⋆": r"\star", "†": r"\dagger", "ℵ": r"\aleph", "ℜ": r"\Re",
    "ℑ": r"\Im", "ℏ": r"\hbar", "ı": r"\imath", "ȷ": r"\jmath", "↓": r"\downarrow", "↑": r"\uparrow",
    "⇐": r"\Leftarrow", "⊊": r"\subsetneq", "⊈": r"\nsubseteq", "≰": r"\nleq", "≱": r"\ngeq",
    "⊔": r"\sqcup", "⨆": r"\bigsqcup", "⨁": r"\bigoplus", "⨂": r"\bigotimes", "∐": r"\coprod",
    "♮": r"\natural", "∠": r"\angle", "△": r"\triangle", "▽": r"\triangledown", "◃": r"\triangleleft",
    "⊲": r"\lhd", "⊴": r"\unlhd", "⋉": r"\ltimes", "⋊": r"\rtimes", "°": r"^\circ", "∡": r"\measuredangle",
    "⟦": r"\llbracket", "⟧": r"\rrbracket", "⌣": r"\smile", "≜": r"\triangleq", "≐": r"\doteq",
    "∹": r"\eqcolon", "⊢": r"\vdash", "⊨": r"\models", "∁": r"\complement", "ϵ": r"\epsilon",
    "ε": r"\varepsilon", "ϕ": r"\phi", "φ": r"\varphi", "ϑ": r"\vartheta", "ϖ": r"\varpi", "ϱ": r"\varrho",
    "ς": r"\varsigma", "ϰ": r"\varkappa", "∔": r"\dotplus", "⋉": r"\ltimes", "≀": r"\wr", "⨯": r"\times",
    "⇝": r"\rightsquigarrow", "⊤": r"\top", "⟷": r"\longleftrightarrow", "\u2061": "", "\u200b": "", "\u2062": "", "\u2063": "",
}
GREEK = dict(zip("αβγδζηθικλμνξπρστυχψωΓΔΘΛΞΠΣΥΦΨΩ",
                 r"\alpha \beta \gamma \delta \zeta \eta \theta \iota \kappa \lambda \mu \nu \xi \pi \rho \sigma \tau \upsilon \chi \psi \omega \Gamma \Delta \Theta \Lambda \Xi \Pi \Sigma \Upsilon \Phi \Psi \Omega".split()))
SYM.update(GREEK)
ESC = {"{": r"\{", "}": r"\}", "#": r"\#", "%": r"\%", "&": r"\&", "_": r"\_", "$": r"\$", "\\": r"\backslash"}
NAMED_OPS = {"log", "ln", "exp", "lim", "sup", "inf", "max", "min", "sin", "cos", "tan", "det", "deg", "gcd",
             "dim", "ker", "arg", "limsup", "liminf", "sinh", "cosh", "tanh", "Pr", "hom", "lg"}
LIMIT_OPS = {"lim", "sup", "inf", "max", "min", "limsup", "liminf", "det", "gcd", "Pr"}
ACCENTS = {"^": r"\hat", "ˆ": r"\hat", "~": r"\tilde", "˜": r"\tilde", "ˉ": r"\bar", "¯": r"\bar",
           "˙": r"\dot", "¨": r"\ddot", "→": r"\vec", "⃗": r"\vec", "ˇ": r"\check", "˘": r"\breve",
           "´": r"\acute", "`": r"\grave", "˚": r"\mathring"}
FONTS = {"mathbb": r"\mathbb", "mathcal": r"\mathcal", "mathbf": r"\mathbf", "mathfrak": r"\mathfrak",
         "mathrm": r"\mathrm", "mathsf": r"\mathsf", "mathscr": r"\mathscr", "mathit": r"\mathit",
         "boldsymbol": r"\boldsymbol", "mathtt": r"\mathtt", "textbf": r"\textbf", "textit": r"\textit"}
TOP = re.compile(r"top:\s*(-?[\d.]+)em")
HEIGHT = re.compile(r"height:\s*(-?[\d.]+)em")
MARGIN = re.compile(r"margin-right:\s*(-?[\d.]+)em")


def classes(el) -> set:
    return set((el.get("class") or "").split())


def join(parts) -> str:
    """Concatenate TeX pieces, adding a space after a control word that is followed by a letter."""
    out = ""
    for p in parts:
        if not p:
            continue
        if re.search(r"\\[A-Za-z]+$", out) and re.match(r"[A-Za-z]", p):
            out += " "
        out += p
    return out


def sym(ch: str, cls: set) -> str:
    if ch in ESC:
        return ESC[ch]
    return SYM.get(ch, ch)


def text_of(el) -> str:
    return "".join(el.itertext())


class Converter:
    def __init__(self, display=False):
        self.unknown = set()
        self.display_ctx = display

    # -------------------------------------------------- vertical lists
    def vitems(self, el):
        """Items of the first vlist below el, as (shift, element), shift > 0 meaning raised."""
        vl = el.xpath('.//span[contains(concat(" ",@class," ")," vlist ")]')
        items = []
        if not vl:
            return items
        for span in vl[0]:
            st = span.get("style") or ""
            m = TOP.search(st)
            if m is None:
                continue
            ps = span.xpath('./span[contains(@class,"pstrut")]')
            h = float(HEIGHT.search(ps[0].get("style")).group(1)) if ps else 0.0
            items.append((-float(m.group(1)) - h, span))
        return items

    def content(self, span) -> str:
        """Convert a vlist item: its children other than the pstrut."""
        return self.seq([c for c in span if "pstrut" not in classes(c)])

    # -------------------------------------------------- sequences
    def seq(self, els) -> str:
        parts = []
        prev = None
        for c in els:
            cl = classes(c)
            if "katex-tag" in cl:
                parts.append(r"\tag{" + text_of(c).replace("\u200b", "").strip().strip("()") + "}")
                continue
            if "msupsub" in cl:
                if parts and re.search(r"\\(sum|prod|bigcup|bigcap|coprod|bigoplus|bigotimes|bigsqcup)$", parts[-1]) \
                        and self.display_ctx:
                    parts[-1] += r"\nolimits"
                elif prev is not None and len(prev) and isinstance(prev[-1].tag, str) and "msupsub" in classes(prev[-1]) \
                        and parts:
                    parts[-1] = "{" + parts[-1] + "}"
                parts.append(self.supsub(c))
                prev = c
                continue
            elif "katex-vbox" in cl or "rlap" in cl or "llap" in cl:
                inner = text_of(c).replace("\u200b", "").strip()
                if inner in ("/", "\u0338", "", "\ue020"):
                    if parts and parts[-1] == r"\in":
                        parts[-1] = r"\notin"
                    else:
                        parts.append(r"\not")
                else:
                    parts.append(self.conv(c))
            else:
                parts.append(self.conv(c))
            if c.tail and c.tail.strip():
                parts.append(self.chars(c.tail, set()))
            prev = c
        # \not followed by a relation
        return join(parts)

    def supsub(self, el) -> str:
        items = self.vitems(el)
        sup = [self.content(s) for sh, s in items if sh > 0]
        sub = [self.content(s) for sh, s in items if sh <= 0]
        out = ""
        if sub:
            out += "_{" + sub[0] + "}"
        if sup:
            s = sup[0]
            if s in (r"\prime", r"\prime\prime"):
                return out + ("'" if s == r"\prime" else "''")
            out += "^{" + s + "}"
        return out

    # -------------------------------------------------- characters
    def chars(self, s: str, cl: set) -> str:
        s = s.replace("\u200b", "")
        if not s:
            return ""
        if "mrel" not in cl and s in ("∣", "∥"):
            return "|" if s == "∣" else r"\|"
        font = next((FONTS[f] for f in FONTS if f in cl), None)
        if "mop" in cl and s.strip() in NAMED_OPS:
            return "\\" + s.strip()
        if "mop" in cl and re.fullmatch(r"[A-Za-z]{2,}", s.strip()):
            return r"\operatorname{" + s.strip() + "}"
        if font and font not in (r"\mathit",):
            inner = join(sym(ch, cl) for ch in s)
            return font + "{" + inner + "}"
        if "mathnormal" not in cl and re.fullmatch(r"[A-Za-z]+", s) and ("mord" in cl or "mop" in cl):
            return r"\mathrm{" + s + "}"
        out = []
        for ch in s:
            t = sym(ch, cl)
            if ord(ch) > 127 and t == ch:
                self.unknown.add(ch)
            out.append(t)
        return join(out)

    # -------------------------------------------------- one element
    def conv(self, el) -> str:
        if not isinstance(el.tag, str):
            return ""
        if el.tag == "svg":
            return ""
        cl = classes(el)
        if cl & {"katex-strut", "pstrut", "vlist-s", "katex-fix", "frac-line", "katex-tag", "nulldelimiter"}:
            return ""
        if "mspace" in cl:
            m = MARGIN.search(el.get("style") or "")
            w = float(m.group(1)) if m else 0.0
            return r"\qquad " if w >= 1.99 else r"\quad " if w >= 0.99 else ""
        if "text" in cl and "mord" in cl:
            return r"\text{" + self.textmode(el) + "}"
        if "mfrac" in cl:
            return self.frac(el)
        if "op-limits" in cl:
            return self.limits(el)
        if "katex-accent" in cl or "accent" in cl:
            return self.accent(el)
        if "sqrt" in cl:
            items = self.vitems(el)
            body = [s for sh, s in items if not s.xpath('.//svg') and "hide-tail" not in classes(s)]
            root = el.xpath('.//span[contains(@class,"root")]')
            r = ""
            if root:
                r = "[" + self.seq(list(root[0])) + "]"
            return r"\sqrt" + r + "{" + (self.content(body[0]) if body else "") + "}"
        if "munder" in cl or "mover" in cl:
            return self.underover(el)
        if "mtable" in cl:
            return self.table(el)
        if "minner" in cl or ("mord" in cl and len(el) and (any("delimcenter" in classes(c) for c in el) or
                                                             any("mtable" in classes(c) for c in el))):
            b = self.binom(el)
            if b is not None:
                return b
            cs = self.cases(el)
            if cs is not None:
                return cs
        if "delimsizing" in cl and ("mult" in cl or not len(el)):
            d = self.delim(text_of(el))
            if not d and el.xpath('.//svg'):
                d = r"\Big\|" if len(el.xpath('.//svg//path')) > 1 else r"\Big|"
            return d
        if "mop" in cl and re.fullmatch(r"[A-Za-z]{2,}", text_of(el).replace("\u200b", "")) and \
                not el.xpath('.//span[contains(@class,"msupsub")]'):
            name = text_of(el).replace("\u200b", "")
            return "\\" + name if name in NAMED_OPS else r"\operatorname{" + name + "}"
        if "delimsizing" in cl and not len(el):
            return self.delim(el.text or "")
        if (cl & {"mopen", "mclose"}) and len(el) == 0:
            return self.delim(el.text or "")
        if len(el) == 0:
            return self.chars(el.text or "", cl)
        head = self.chars(el.text, cl) if el.text and el.text.strip("\u200b") else ""
        font = next((FONTS[f] for f in FONTS if f in cl), None)
        body = self.seq(list(el))
        if font and body and not body.startswith(font):
            body = font + "{" + body + "}"
        return join([head, body])

    PIECES = {"⎧": r"\{", "⎩": r"\{", "⎨": r"\{", "⎫": r"\}", "⎭": r"\}", "⎬": r"\}", "⎛": "(", "⎝": "(",
              "⎞": ")", "⎠": ")", "⎡": "[", "⎣": "[", "⎤": "]", "⎦": "]", "⎢": "[", "⎥": "]", "⎜": "(", "⎟": ")"}

    def delim(self, ch: str) -> str:
        ch = ch.replace("\u200b", "")
        pieces = [self.PIECES[c] for c in ch if c in self.PIECES]
        if pieces:
            return pieces[0]
        return join({"{": r"\{", "}": r"\}", "∣": "|", "∥": r"\|", "‖": r"\|"}.get(c, SYM.get(c, ESC.get(c, c))) for c in ch)

    MATHY = ("mathnormal", "mop", "msupsub", "mrel", "mbin", "mfrac", "mathbb", "mathcal", "mpunct", "minner")

    def textmode(self, el) -> str:
        def esc(s):
            s = (s or "").replace("\u200b", "").replace("\u00a0", " ")
            return "".join(ESC.get(ch, ch) for ch in s)
        out = [esc(el.text)]
        for c in el:
            if not isinstance(c.tag, str):
                continue
            cl = classes(c)
            if "text" not in cl and (cl & set(self.MATHY) or any(classes(d) & set(self.MATHY) for d in c.iter())):
                out.append("$" + self.conv(c) + "$")
            else:
                out.append(self.textmode(c))
            out.append(esc(c.tail))
        return "".join(out).replace("$$", " ")

    def frac(self, el) -> str:
        items = self.vitems(el)
        line = any(s.xpath('.//span[contains(@class,"frac-line")]') for sh, s in items)
        parts = [(sh, s) for sh, s in items if not s.xpath('.//span[contains(@class,"frac-line")]')]
        parts.sort(key=lambda x: -x[0])
        if len(parts) < 2:
            return self.seq(list(el))
        num, den = self.content(parts[0][1]), self.content(parts[-1][1])
        if not line:
            return r"\genfrac{}{}{0pt}{}{" + num + "}{" + den + "}"
        return r"\frac{" + num + "}{" + den + "}"

    def binom(self, el):
        kids = [c for c in el if isinstance(c.tag, str)]
        fr = [c for c in kids if "mfrac" in classes(c)]
        if len(fr) != 1:
            return None
        rest = [c for c in kids if c is not fr[0]]
        t = "".join(text_of(c) for c in rest).replace("\u200b", "")
        if t == "()" and not fr[0].xpath('.//span[contains(@class,"frac-line")]'):
            items = sorted([(sh, s) for sh, s in self.vitems(fr[0])], key=lambda x: -x[0])
            return r"\binom{" + self.content(items[0][1]) + "}{" + self.content(items[-1][1]) + "}"
        return None

    def cases(self, el):
        kids = [c for c in el if isinstance(c.tag, str)]
        tables = [c for c in kids if "mtable" in classes(c)]
        if len(tables) != 1:
            return None
        opener = kids[0]
        if self.delim(text_of(opener)) == r"\{" and "nulldelimiter" in "".join(
                (c.get("class") or "") for c in kids[-1].iter()):
            return r"\begin{cases}" + self.rows(tables[0]) + r"\end{cases}"
        return None

    def limits(self, el) -> str:
        items = self.vitems(el)
        if not items:
            return self.seq(list(el))
        shallow = './span[contains(@class,"op-symbol") or contains(@class,"mop")] | ./span/span[contains(@class,"op-symbol") or contains(@class,"mop")]'
        op = [x for x in items if x[1].xpath(shallow)]
        opitem = op[0] if op else min(items, key=lambda x: abs(x[0]))
        optex = self.content(opitem[1])
        letters = re.sub(r"[\s\u200b\u2009]", "", text_of(opitem[1]))
        if re.fullmatch(r"[A-Za-z]+", letters):
            optex = "\\" + letters if letters in NAMED_OPS else r"\operatorname*{" + letters + "}"
        above = [self.content(s) for sh, s in items if sh > opitem[0] and s is not opitem[1]]
        below = [self.content(s) for sh, s in items if sh < opitem[0] and s is not opitem[1]]
        out = optex
        if optex.startswith(r"\operatorname{"):
            out = optex.replace(r"\operatorname{", r"\operatorname*{", 1)
        if not opitem[1].xpath('.//span[contains(@class,"large-op")]') or not self.display_ctx:
            out += r"\limits"
        if below:
            out += "_{" + below[0] + "}"
        if above:
            out += "^{" + above[0] + "}"
        return out

    def accent(self, el) -> str:
        items = self.vitems(el)
        if not items:
            return self.seq(list(el))
        items.sort(key=lambda x: x[0])
        base = items[0][1]
        acc = items[-1][1] if len(items) > 1 else None
        body = self.content(base)
        if acc is None:
            return body
        svg = acc.xpath('.//svg')
        ch = text_of(acc).replace("\u200b", "").strip()
        if svg:
            d = (svg[0].xpath('.//path/@d') or [""])[0]
            name = r"\widehat" if d.startswith("M529") or "widehat" in (svg[0].get("class") or "") else \
                   r"\overline" if "line" in d else r"\widetilde"
            if (acc.get("class") or "").find("svg-align") >= 0 and d.startswith("M0") :
                name = r"\overrightarrow"
            return name + "{" + body + "}"
        if ch in ACCENTS:
            return ACCENTS[ch] + "{" + body + "}"
        self.unknown.add("accent:" + ch)
        return body

    def underover(self, el) -> str:
        items = self.vitems(el)
        items.sort(key=lambda x: -x[0])
        stretch = el.xpath('.//span[contains(@class,"katex-stretchy")]')
        brace = stretch and "brace" in (stretch[0].get("class") or "") + "".join(
            c.get("class") or "" for c in stretch[0].iter())
        if "munder" in classes(el):
            label = self.content(items[-1][1])
            inner = items[0][1]
            sub = inner.xpath('.//span[contains(@class,"munder")]')
            base_items = self.vitems(sub[0]) if sub else []
            base = [self.content(s) for sh, s in sorted(base_items, key=lambda x: -x[0])
                    if not s.xpath('.//span[contains(@class,"katex-stretchy")]') and not s.xpath('.//svg')]
            b = base[0] if base else self.content(inner)
            return (r"\underbrace{" if brace else r"\underset{" + label + "}{") + b + "}" + ("_{" + label + "}" if brace else "")
        label = self.content(items[0][1])
        base = self.content(items[-1][1])
        return r"\overset{" + label + "}{" + base + "}"

    def rows(self, table) -> str:
        cols = [c for c in table if "col-align" in (c.get("class") or "")]
        grid = []
        for col in cols:
            items = sorted(self.vitems(col), key=lambda x: -x[0])
            grid.append([(r"\displaystyle " if s.xpath('.//span[contains(@class,"large-op")]') else "")
                         + self.content(s) for sh, s in items])
        n = max((len(c) for c in grid), default=0)
        lines = []
        for i in range(n):
            lines.append(" & ".join(c[i] if i < len(c) else "" for c in grid))
        return r" \\ ".join(lines)

    def table(self, el) -> str:
        cols = [c for c in el if "col-align" in (c.get("class") or "")]
        if len(cols) == 1 and el.xpath('ancestor::*[contains(@class,"mtight") or contains(@class,"reset-size")]'):
            return r"\substack{" + self.rows(el) + "}"
        spec = "".join(re.search(r"col-align-(\w)", c.get("class")).group(1) for c in cols)
        sep = any("arraycolsep" in (c.get("class") or "") for c in el)
        if not sep and re.fullmatch(r"(rl)+r?", spec):
            return r"\begin{aligned}" + self.rows(el) + r"\end{aligned}"
        if spec and set(spec) == {"c"} and len(spec) == 1:
            return r"\begin{gathered}" + self.rows(el) + r"\end{gathered}"
        return r"\begin{array}{" + spec + "}" + self.rows(el) + r"\end{array}"


def convert(katex_el) -> tuple[str, bool]:
    """katex_el: the element with class "katex" (or "katex-display"). Returns (tex, display)."""
    display = bool(katex_el.xpath('ancestor-or-self::*[contains(@class,"katex-display")]'))
    html = katex_el.xpath('.//span[contains(@class,"katex-html")]')
    c = Converter(display)
    root = html[0] if html else katex_el
    bases = [b for b in root if "katex-base" in classes(b) or "base" in classes(b)]
    c.display_ctx = display
    tags = [t for t in root.iter() if "katex-tag" in classes(t)] if html else []
    tex = c.seq(bases if bases else list(root))
    tex = re.sub(r"\(\\mathrm\{mod\}\s*([^()]+?)\)", r"\\pmod{\1}", tex)
    tex = tex.replace(r"\mathrm{mod}", r"\bmod ")
    tex = re.sub(r"\\\{(\\begin\{array\}\{l+\}.*?\\end\{array\})", r"\\left\\{\1\\right.", tex)
    for t in tags:
        tex += r"\tag{" + text_of(t).replace("\u200b", "").strip().strip("()") + "}"
    tex = re.sub(r"\s+", " ", tex).strip()
    return tex, display, c.unknown
