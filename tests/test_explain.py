"""greenprint explain: reading the model's answers."""


def test_parse_json_forgives_latex_and_layout_slips():
    from greenprint.explain import parse_json
    # unescaped LaTeX: \m is no JSON escape; \f and \n would silently turn into control characters
    assert parse_json(r'{"lay": "the set $\mathcal{H}$ and $\frac{1}{2}$ and $\nu$"}')["lay"] == \
        r"the set $\mathcal{H}$ and $\frac{1}{2}$ and $\nu$"
    # correctly escaped LaTeX is left alone
    assert parse_json('{"lay": "$\\\\frac{1}{2}$"}')["lay"] == r"$\frac{1}{2}$"
    # a real newline inside a string, a code fence, text after the object
    assert parse_json('```json\n{"t": "a\nb"}\n```\nHope this helps.')["t"] == "a\nb"
    assert parse_json('{"t": "line one\\nline two"}')["t"] == "line one\nline two"


def test_an_unreadable_answer_is_skipped_not_fatal(tmp_path):
    from greenprint.explain import Explainer
    from greenprint.parse import parse_blueprint
    import pathlib
    fx = pathlib.Path(__file__).parent / "fixtures"
    src = next(iter(sorted(fx.rglob("web.tex"))))
    bp = parse_blueprint(src)

    class Garbage:
        def complete(self, system, prompt, max_tokens=None):
            return "not json at all"
    ex = Explainer(bp, tmp_path / "e.json", Garbage(), "a high-school student", log=lambda *a: None, figures=False)
    out = ex.ask("prompt", lambda o: o["t"], what="the explanation of x")
    assert out is None and ex.unusable == ["the explanation of x"]
