#!/usr/bin/env python3
"""Check the LaTeX that prepare.py rebuilds from Axiom's page, formula by formula.

    npm install katex          # once, here
    python check_math.py PAGE/index.html

Each formula on the page is turned back into LaTeX (greenprint/katex2tex.py), rendered again with
KaTeX (roundtrip.js) and compared with the page by its visible text. The differences are listed.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import lxml.html as LH

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.katex2tex import convert   # noqa: E402

HERE = Path(__file__).resolve().parent


def norm(s):
    s = re.sub(r"⎩⎨⎧|⎧⎨⎩", "{", s)           # a tall brace drawn from pieces is still a brace
    return re.sub(r"[\s​ ⁡⁢]+", "", s)


def main(page):
    root = LH.parse(page).getroot()
    found = []
    for m in root.xpath('//span[contains(concat(" ",@class," ")," katex ")]'):
        tex, display, _ = convert(m)
        orig = "".join(m.xpath('.//span[contains(@class,"katex-html")]')[0].itertext())
        found.append((tex, display, orig))
    r = subprocess.run(["node", str(HERE / "roundtrip.js")], input=json.dumps(
        [{"tex": t, "display": d} for t, d, _ in found]), capture_output=True, text=True, check=True, cwd=HERE)
    bad = 0
    for (tex, _, orig), out in zip(found, json.loads(r.stdout)):
        if "error" in out:
            got = out["error"]
        else:
            h = LH.fromstring(out["html"])
            k = h.xpath('//span[contains(@class,"katex-html")]')
            got = "".join((k[0] if k else h).itertext())
        if "error" in out or norm(got) != norm(orig):
            bad += 1
            print(f"- {tex}\n    page:  {orig}\n    again: {got}")
    print(f"{len(found)} formulas; {bad} render differently from the page.")


if __name__ == "__main__":
    main(sys.argv[1])
