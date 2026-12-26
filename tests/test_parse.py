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
