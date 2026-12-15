"""greenprint.katex2tex: LaTeX rebuilt from KaTeX's HTML output.

The samples are formulas from Axiom Math's PrimeGaps blueprint page (Apache-2.0); the expected TeX
was checked by rendering it again with KaTeX and comparing the visible text with the page."""
import json
from pathlib import Path

import pytest

LH = pytest.importorskip("lxml.html")      # only the example scripts need lxml

from greenprint.katex2tex import convert, join

HERE = Path(__file__).parent / "fixtures" / "katex"


def test_samples_round_trip_to_the_expected_tex():
    page = LH.parse(str(HERE / "samples.html")).getroot()
    got = [convert(case.xpath('.//span[contains(concat(" ",@class," ")," katex ")]')[0])[0]
           for case in page.xpath('//div[@class="case"]')]
    want = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    assert got == want


def test_display_mode_and_unknown_symbols():
    page = LH.parse(str(HERE / "samples.html")).getroot()
    tex, display, unknown = convert(page.xpath('//span[contains(@class,"katex-display")]//span[contains(concat(" ",@class," ")," katex ")]')[0])
    assert display and not unknown


def test_control_words_are_kept_apart_from_letters():
    assert join([r"\mu", "x"]) == r"\mu x"
    assert join([r"\mu", "(x)"]) == r"\mu(x)"
