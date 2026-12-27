"""greenprint.parse: reading a leanblueprint source."""
from greenprint.parse import parse_blueprint


def test_an_escaped_character_in_the_title_is_plain_text(tmp_path):
    """\\title{... L\\_q ...} is the character, not a backslash to show."""
    src = tmp_path / "web.tex"
    src.write_text(r"""\documentclass{report}
\title{Bounds on L\_q and 50\% of R\&D}
\begin{document}
\chapter{C}
\begin{lemma}[A]\label{a}Trivial.\end{lemma}
\end{document}
""")
    assert parse_blueprint(src).title == "Bounds on L_q and 50% of R&D"


def test_tex2html_drops_spacing_commands():
    """\\medskip and friends must not reach the page as literal text."""
    from greenprint.render import tex2html
    h = tex2html("One.\n\n\\medskip\n\\noindent\\textbf{Two.} Body.\n\n\\vspace{2em}Three.",
                 {}, {}, {})
    assert "medskip" not in h and "noindent" not in h and "vspace" not in h
    assert "<b>Two.</b>" in h and "Body." in h and "Three." in h


def test_tex2html_keeps_maths_untouched():
    """A spacing-looking command inside $...$ belongs to KaTeX, not to the rewriter."""
    from greenprint.render import tex2html
    h = tex2html(r"Bound $2^{\lceil 64000/\eta\rceil}$ and \medskip after.", {}, {}, {})
    assert r"\lceil" in h and r"\eta" in h and "medskip" not in h


def test_tex2html_dashes():
    """--- is an em dash, -- an en dash, but a flag inside \\texttt is left alone."""
    from greenprint.render import tex2html
    assert "\u2014" in tex2html("a question --- and the answer", {}, {}, {})
    assert "3\u20137" in tex2html("pages 3--7", {}, {}, {})
    h = tex2html(r"run \texttt{greenprint --answers model} --- now", {}, {}, {})
    assert "--answers" in h and "\u2014" in h
    assert "--" in tex2html("keep $a--b$ in maths", {}, {}, {})   # maths is KaTeX's business


def test_plain_math_spells_out_a_title():
    """Deleting the maths mangled titles; it must be spelled out instead."""
    from greenprint.parse import plain_math
    assert plain_math(r"the auxiliary $y$-variables") == "the auxiliary y-variables"
    assert plain_math(r"the reduction of $S_{1}(\lambda)$") == "the reduction of S₁(λ)"
    assert plain_math(r"the reduction of $S_{2}^{(m)}$") == "the reduction of S₂⁽ᵐ⁾"
    assert plain_math(r"weight $S_1$") == "weight S₁"
    assert plain_math(r"The world of $\zeta$") == "The world of ζ"
    assert plain_math(r"a $\frac{1}{2}$ case") == "a 1/2 case"
    assert plain_math(r"bounding $\sqrt{12}$") == "bounding √12"


def test_plain_math_leaves_ordinary_titles_alone():
    from greenprint.parse import plain_math
    for t in ["Definitions and preliminaries", "Case II: p divides one of them", ""]:
        assert plain_math(t) == t


def test_plain_math_keeps_two_titles_apart():
    """$S_1$ and $S_2$ chapters must not collapse to the same title."""
    from greenprint.parse import plain_math
    a = plain_math(r"Sieve manipulations: the reduction of $S_{1}(\lambda)$")
    b = plain_math(r"Sieve manipulations: the reduction of $S_{2}^{(m)}$")
    assert a != b and "$" not in a and "$" not in b
