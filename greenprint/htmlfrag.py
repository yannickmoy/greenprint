"""Small HTML toolkit: a tolerant DOM, a strict sanitizer for fragments taken from
other sites, and an HTML -> text converter that keeps TeX maths for the model.

Only the standard library is used.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
AUTOCLOSE = {"p": {"p", "div", "ul", "ol", "table", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "dl"},
             "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "tr": {"tr"}, "td": {"td", "th", "tr"},
             "th": {"td", "th", "tr"}, "option": {"option"}}


class El:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.children, self.parent = tag, dict(attrs or {}), [], parent

    # -- queries
    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    def iter(self):
        yield self
        for c in self.children:
            if isinstance(c, El):
                yield from c.iter()

    def find_all(self, tag=None, cls=None, cls_re=None, id=None):
        for e in self.iter():
            if tag and e.tag != tag:
                continue
            if cls and cls not in e.classes:
                continue
            if cls_re and not any(re.fullmatch(cls_re, c) for c in e.classes):
                continue
            if id is not None and e.attrs.get("id") != id:
                continue
            yield e

    def find(self, **kw):
        return next(self.find_all(**kw), None)

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)

    def next_element(self):
        if not self.parent:
            return None
        sib = self.parent.children
        i = sib.index(self)
        for c in sib[i + 1:]:
            if isinstance(c, El):
                return c
        return None


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        closes = AUTOCLOSE
        # implicit closing, e.g. <p> ... <div>
        node = self.cur
        while node is not self.root and node.tag in closes and tag in closes[node.tag]:
            self.cur = node = node.parent
        el = El(tag, attrs, self.cur)
        self.cur.children.append(el)
        if tag not in VOID:
            self.cur = el

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(El(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cur = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse_html(text: str) -> El:
    b = _Builder()
    b.feed(text)
    b.close()
    return b.root


# ------------------------------------------------------------- sanitizing
KEEP = {"p", "div", "span", "em", "i", "b", "strong", "u", "ul", "ol", "li", "a", "br", "sub", "sup", "code",
        "pre", "table", "thead", "tbody", "tr", "td", "th", "blockquote", "h3", "h4", "h5", "h6", "dl", "dt",
        "dd", "small", "cite", "q", "s", "hr"}
DROP_WITH_CONTENT = {"script", "style", "svg", "button", "iframe", "object", "embed", "form", "input",
                     "select", "textarea", "template", "noscript", "link", "meta", "img", "video", "audio",
                     "canvas", "math", "head", "title"}
DROP_CLASSES = {"modal-container", "thm_header_hidden_extras", "thm_header_extras", "expand-proof",
                "dep-modal-container", "icon"}


def sanitize(el: El, ref_of=None) -> str:
    """Serialize an element's children, keeping only harmless markup.

    ref_of(href) -> label | None: links to other results become <a class="ref" data-ref="label">.
    """
    out = []
    for c in el.children:
        if isinstance(c, str):
            out.append(html.escape(c, quote=False))
            continue
        tag = c.tag
        if tag in DROP_WITH_CONTENT or DROP_CLASSES & set(c.classes):
            continue
        inner = sanitize(c, ref_of)
        if tag not in KEEP:
            out.append(inner)              # unwrap unknown tags, keep their text
            continue
        attrs = ""
        if tag == "a":
            href = (c.attrs.get("href") or "").strip()
            label = ref_of(href) if ref_of else None
            if label:
                attrs = f' class="ref" data-ref="{html.escape(label)}"'
            elif re.match(r"https?://", href):
                attrs = f' href="{html.escape(href)}"'
            else:
                out.append(inner)          # relative link we can't follow: keep the text
                continue
        elif tag == "div" and "displaymath" in c.classes:
            attrs = ' class="displaymath"'
        out.append(f"<{tag}{attrs}>" if tag in ("br", "hr") else f"<{tag}{attrs}>{inner}</{tag}>")
    return "".join(out)


def to_text(fragment_html: str) -> str:
    """Sanitized fragment -> plain text with TeX maths kept, for prompts."""
    s = re.sub(r"<br\s*/?>", "\n", fragment_html)
    s = re.sub(r"</(p|div|li|tr|h\d|dd|dt|pre|blockquote)>", "\n", s)
    s = re.sub(r"<li[^>]*>", "- ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return "\n".join(l.strip() for l in s.strip().split("\n"))
