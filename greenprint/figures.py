"""Illustrations for the story: checking and cleaning SVG before it goes on the page.

Figures come from a model (or a person editing explanations.json), so they are treated as
untrusted: only plain drawing elements and attributes survive, colours must be names from
the page palette, and links may only point inside the figure. Anything else is dropped.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

NS = "http://www.w3.org/2000/svg"
PALETTE = {"ink", "mute", "teal", "acc", "soft", "card", "bg"}
ELEMENTS = {"svg", "g", "defs", "marker", "path", "circle", "ellipse", "rect", "line", "polyline",
            "polygon", "text", "tspan", "title", "desc"}
ATTRS = {
    "viewBox", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "d", "points",
    "width", "height", "transform", "dx", "dy", "rotate", "id", "role", "aria-label",
    "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin",
    "opacity", "fill-opacity", "stroke-opacity", "font-size", "font-weight", "font-style",
    "text-anchor", "dominant-baseline", "marker-start", "marker-mid", "marker-end",
    "refX", "refY", "markerWidth", "markerHeight", "orient", "markerUnits",
}
NUMERIC = re.compile(r"^[-+0-9.eE ,%]*$")
SAFE_VALUE = re.compile(r"^[-+0-9.eE ,%#()a-zA-Z_]*$")
PATH_D = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9.,eE\s+-]*$")
TRANSFORM = re.compile(r"^(\s*(translate|scale|rotate|skewX|skewY|matrix)\([-0-9.eE ,]*\)\s*)*$")
MAX_BYTES = 40_000
MAX_ELEMENTS = 600


def _colour(v: str) -> str | None:
    v = v.strip()
    if v in PALETTE:
        return f"var(--{v})"
    if v in ("none", "currentColor") or re.fullmatch(r"url\(#[A-Za-z][\w-]*\)", v):
        return v
    m = re.fullmatch(r"var\(--(\w+)\)", v)
    if m and m.group(1) in PALETTE:
        return v
    return None


def sanitize_svg(src: str | None, uid: str = "f") -> str | None:
    """Return a cleaned SVG string, or None if it can't be made safe and drawable."""
    if not src or not isinstance(src, str) or len(src) > MAX_BYTES:
        return None
    if re.search(r"<!(DOCTYPE|ENTITY)|<\?xml-stylesheet", src, re.I):
        return None
    src = src.strip()
    src = re.sub(r"^```(?:svg|xml|html)?\s*|\s*```$", "", src)
    start = src.find("<svg")
    if start < 0:
        return None
    src = src[start:src.rfind("</svg>") + 6]
    if 'xmlns="' not in src[:200]:
        src = src.replace("<svg", f'<svg xmlns="{NS}"', 1)
    try:
        root = ET.fromstring(src)
    except ET.ParseError:
        return None
    if root.tag.split("}")[-1] != "svg":
        return None
    count = [0]
    ids = {}

    def clean(el) -> ET.Element | None:
        tag = el.tag.split("}")[-1]
        if tag not in ELEMENTS:
            return None
        count[0] += 1
        if count[0] > MAX_ELEMENTS:
            return None
        out = ET.Element(tag)
        for k, v in el.attrib.items():
            k = k.split("}")[-1]
            if k not in ATTRS or k.startswith("on"):
                continue
            v = v.strip()
            if k in ("fill", "stroke"):
                v = _colour(v)
                if v is None:
                    continue
            elif k.startswith("marker-"):
                if not re.fullmatch(r"url\(#[A-Za-z][\w-]*\)", v):
                    continue
            elif k == "d":
                if not PATH_D.match(v):
                    continue
            elif k == "transform":
                if not TRANSFORM.match(v):
                    continue
            elif k in ("id",):
                if not re.fullmatch(r"[A-Za-z][\w-]{0,40}", v):
                    continue
                ids[v] = f"{uid}-{v}"
                v = ids[v]
            elif k in ("aria-label", "role", "font-weight", "font-style", "text-anchor", "dominant-baseline",
                       "orient", "markerUnits"):
                if not SAFE_VALUE.match(v):
                    continue
            elif not NUMERIC.match(v) and k != "viewBox":
                continue
            out.set(k, v)
        if tag in ("text", "tspan") and "fill" not in out.attrib:
            out.set("fill", "var(--ink)")
        out.text = el.text if tag in ("text", "tspan", "title", "desc") else None
        for child in el:
            c = clean(child)
            if c is not None:
                out.append(c)
            if tag in ("text", "tspan", "title", "desc") or (c is not None):
                pass
            if c is not None and child.tail and tag in ("text", "tspan"):
                c.tail = child.tail
        return out

    cleaned = clean(root)
    if cleaned is None or not len(cleaned):
        return None
    vb = cleaned.get("viewBox") or ""
    if not re.fullmatch(r"\s*-?[\d.]+[ ,]+-?[\d.]+[ ,]+[\d.]+[ ,]+[\d.]+\s*", vb):
        w, h = cleaned.get("width"), cleaned.get("height")
        if w and h and NUMERIC.match(w + h) and "%" not in w + h:
            cleaned.set("viewBox", f"0 0 {float(w):g} {float(h):g}")
        else:
            return None
    for k in ("width", "height"):
        cleaned.attrib.pop(k, None)
    if "role" not in cleaned.attrib:
        cleaned.set("role", "img")
    # internal references follow their renamed ids
    for el in cleaned.iter():
        for k, v in list(el.attrib.items()):
            m = re.fullmatch(r"url\(#([\w-]+)\)", v)
            if m:
                if m.group(1) in ids:
                    el.set(k, f"url(#{ids[m.group(1)]})")
                else:
                    del el.attrib[k]
    ET.register_namespace("", NS)
    s = ET.tostring(cleaned, encoding="unicode")
    return s.replace(f' xmlns="{NS}"', "", 1).replace("ns0:", "")
