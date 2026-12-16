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
