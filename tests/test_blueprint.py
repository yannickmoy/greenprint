"""greenprint blueprint: reading Lean, checking a skeleton, writing leanblueprint LaTeX."""
import json
from pathlib import Path

import pytest

from greenprint.blueprint import Writer, analyse, load_skeleton, read_decl, write_latex
from greenprint.llm import FolderBackend
from greenprint.parse import parse_blueprint

MINI = Path(__file__).parent / "fixtures" / "lean-mini"


def sk():
    return load_skeleton(MINI / "skeleton.json")


def test_reads_declarations_with_their_full_names():
    s = sk()
    decls, deps, rep = analyse(s)
    assert rep.lean_ok == 9 and not rep.missing
    assert decls["sq"].full == "Mini.sq" and decls["sq"].keyword == "def" and decls["sq"].is_definition
    assert decls["two-sq"].full == "two_sq" and decls["two-sq"].statement.startswith("theorem two_sq")
    assert decls["other"].full == "Other.uses_local_gm"
    assert decls["unfinished"].escapes == ["sorry"]
    assert rep.escapes == {"unfinished": "sorry"}


def test_dependencies_come_from_the_lean_text():
    decls, deps, rep = analyse(sk())
    # `open Mini` makes `sq` and `sq_nonneg` resolve; `_root_.` and `.1` are handled
    assert deps["both"]["statement"] == {"sq"} and deps["both"]["proof"] == {"sq-nonneg"}
    assert deps["first"]["proof"] == {"both"}
    # dot notation is confirmed only because the skeleton claims the link
    assert deps["level"]["statement"] == {"gm"}
    # `Gm` inside namespace Other is Other.Gm, not Mini.Level.Gm
    assert deps["other"]["statement"] | deps["other"]["proof"] == set()
    # a claimed link the code does not show is kept as related, not as a use
    assert ("two-sq", "sq-nonneg") in rep.unseen_edges
    assert "sq-nonneg" in deps["two-sq"]["related"] and "sq-nonneg" not in deps["two-sq"]["proof"]
    assert ("both", "sq") in rep.added_edges


def test_missing_declaration_is_reported(tmp_path):
    raw = json.loads((MINI / "skeleton.json").read_text())
    raw["nodes"][0]["line"] = 40
    raw["lean"]["root"] = str(MINI)
    p = tmp_path / "s.json"
    p.write_text(json.dumps(raw))
    decls, deps, rep = analyse(load_skeleton(p))
    assert "sq" not in decls and any("Mini.sq" in m for m in rep.missing)


def answer_all(folder: Path):
    for p in sorted((folder / "prompts").glob("*.md")):
        key = p.stem
        if key.startswith("node-"):
            nid = key[5:]
            out = {"title": f"Title of {nid}", "statement": f"Statement of ${nid}$.",
                   "proof": "" if nid in ("sq", "gm") else f"Proof of {nid}, using \\ref{{both}}." if nid == "first" else f"Proof of {nid}.",
                   "used_sources": ["notes"] if nid == "sq" else [], "disagreements": []}
        elif key.startswith("check-"):
            out = {"verdict": "mismatch" if key == "check-two-sq" else "match", "note": "a test note" if key == "check-two-sq" else ""}
        else:
            out = {"intro": f"Introduction to {key[8:]}."}
        (folder / "answers").mkdir(exist_ok=True)
        (folder / "answers" / f"{key}.json").write_text(json.dumps(out))


def test_offline_answers_then_latex(tmp_path):
    s = sk()
    decls, deps, rep = analyse(s)
    folder = tmp_path / "work"
    rounds = 0
    while True:
        w = Writer(s, tmp_path / "store.json", FolderBackend(folder), log=lambda *a: None)
        w.run(decls, deps, rep)
        if not w.pending:
            break
        assert len(w.pending) == len(list((folder / "prompts").glob("*.md"))) - sum(
            1 for _ in (folder / "answers").glob("*.json")) if (folder / "answers").exists() else True
        answer_all(folder)
        rounds += 1
        assert rounds < 5
    assert rounds == 3                       # nodes, then checks, then chapters
    assert rep.verdicts["two-sq"]["verdict"] == "mismatch"
    out = tmp_path / "blueprint" / "src"
    write_latex(s, decls, deps, w.store, out)
    content = (out / "chapter" / "uses.tex").read_text()
    assert "\\lean{first_part}" in content and "\\uses{both}" in content
    # sorry: no \leanok on the statement or the proof
    unf = content[content.index("\\label{unfinished}"):]
    unf = unf[:unf.index("\\end{proof}")]
    assert "\\leanok" not in unf
    bp = parse_blueprint(out / "web.tex")
    assert bp.notice == "Machine-written test blueprint."
    assert set(bp.nodes) == {"sq", "sq-nonneg", "gm", "two-sq", "both", "first", "level", "unfinished", "other"}
    assert bp.nodes["sq"].kind == "definition" and bp.nodes["sq"].stmt_ok and bp.nodes["sq"].lean == ["Mini.sq"]
    assert bp.nodes["unfinished"].stmt_ok is False and bp.nodes["unfinished"].proof_ok is False
    assert "first" in bp.nodes["both"].used_by
    assert "Notes on Mini" in bp.nodes["sq"].sources and "Machine-written" in bp.nodes["sq"].sources
    assert "found a difference" in bp.nodes["two-sq"].sources
    assert bp.github == "https://github.com/example/mini"
    assert "Introduction to basics." in (out / "chapter" / "basics.tex").read_text()
    links = json.loads((out.parent / "lean-links.json").read_text())
    assert links["Mini.sq"] == "https://github.com/example/mini/blob/abc/Mini/Basic.lean#L4"


def test_cli_analyse_only(capsys):
    from greenprint.cli import main
    main(["blueprint", str(MINI / "skeleton.json"), "--analyse-only"])
    out = capsys.readouterr().out
    assert "9 nodes; 9 Lean declarations found and read." in out and "unfinished: sorry" in out


def test_bad_answer_is_reported(tmp_path):
    s = sk()
    decls, deps, rep = analyse(s)
    folder = tmp_path / "work"
    (folder / "answers").mkdir(parents=True)
    (folder / "answers" / "node-sq.json").write_text("{not json")
    from greenprint.blueprint import SkeletonError
    with pytest.raises(SkeletonError):
        Writer(s, tmp_path / "store.json", FolderBackend(folder), log=lambda *a: None).run(decls, deps, rep)


def test_edited_answer_files_win(tmp_path):
    s = sk()
    decls, deps, rep = analyse(s)
    folder = tmp_path / "work"
    for _ in range(4):
        w = Writer(s, tmp_path / "store.json", FolderBackend(folder), log=lambda *a: None)
        w.run(decls, deps, rep)
        if not w.pending:
            break
        answer_all(folder)
    p = folder / "answers" / "node-sq.json"
    p.write_text(p.read_text().replace("Statement of $sq$.", "A corrected statement."))
    w = Writer(s, tmp_path / "store.json", FolderBackend(folder), log=lambda *a: None)
    w.run(decls, deps, rep)
    assert w.store["nodes"]["sq"]["statement"] == "A corrected statement."


def test_purpose_opens_every_prompt(tmp_path):
    from greenprint.explain import PURPOSE, system_prompt
    assert system_prompt("x", "English").startswith(PURPOSE)
    assert system_prompt("x", "English", purpose="Number theory exposition.").startswith("Number theory exposition.\n\n")
    assert system_prompt("x", "English", purpose="").startswith("You turn")
    s = sk()
    w = Writer(s, tmp_path / "store.json", FolderBackend(tmp_path / "w"), log=lambda *a: None)
    assert w.system.startswith(PURPOSE) and w.check_system.startswith(PURPOSE)
    decls, deps, rep = analyse(s)
    w.run(decls, deps, rep)
    assert PURPOSE in (tmp_path / "w" / "prompts" / "node-sq.md").read_text()


def test_purpose_from_config(tmp_path, monkeypatch):
    from greenprint.cli import load_config
    (tmp_path / "greenprint.toml").write_text('[blueprint]\nentry = "x.tex"\n[explain]\npurpose = "Pure mathematics."\n')
    assert load_config(tmp_path / "greenprint.toml")["purpose"] == "Pure mathematics."


class Declining:
    """A backend whose provider declines one kind of request, like a safety filter would."""
    label = "test"

    def __init__(self, decline):
        self.decline = decline
        self.calls = 0

    def complete(self, system, user, max_tokens=None):
        from greenprint.llm import BackendError
        self.calls += 1
        if self.decline in user:
            raise BackendError("Claude Code failed: API Error: safeguards flagged this message "
                               "(https://www.anthropic.com/legal/aup)", refused=True)
        if "Does the informal statement" in user:
            return '{"verdict": "match", "note": ""}'
        if "ITS RESULTS" in user:
            return '{"intro": "An introduction."}'
        return '{"title": "T", "statement": "S.", "proof": "P.", "used_sources": [], "disagreements": []}'


def test_a_declined_request_is_skipped_not_fatal(tmp_path):
    s = sk()
    decls, deps, rep = analyse(s)
    w = Writer(s, tmp_path / "store.json", Declining("Lean declaration level_bound"), log=lambda *a: None)
    w.run(decls, deps, rep)
    assert w.refused == ["node-level"]
    assert "level" not in w.store["nodes"] and len(w.store["nodes"]) == 8 and w.store["chapters"]


def test_explain_skips_a_declined_node(tmp_path):
    from greenprint.explain import Explainer
    from greenprint.llm import _is_refusal
    assert _is_refusal("API Error: Opus 5.5's safeguards flagged this message (https://www.anthropic.com/legal/aup).")
    from greenprint.parse import parse_blueprint
    bp = parse_blueprint(Path(__file__).parent / "fixtures" / "flt-regular" / "blueprint" / "src" / "web.tex")
    victim = sorted(bp.nodes)[0]

    class B(Declining):
        def complete(self, system, user, max_tokens=None):
            from greenprint.llm import BackendError
            if f"id: {victim}" in user or f"[{victim}]" in user:
                raise BackendError("Claude Code failed: safeguards flagged this message", refused=True)
            raise BackendError("stop here", fatal=True)

    ex = Explainer(bp, tmp_path / "ex.json", B(""), audience="x", log=lambda *a: None, figures=False, workers=1)
    out = ex.ask(f"Node id: {victim}\n...", lambda o: True, what=f"the explanation of {victim}")
    assert out is None and ex.refused == [f"the explanation of {victim}"]
    assert not ex._stop.is_set()          # a declined request does not stop the run


def given_skeleton(tmp_path, graph="authors"):
    """A skeleton in the style of an existing blueprint: the authors' text is kept as it is."""
    raw = json.loads((MINI / "skeleton.json").read_text())
    raw["lean"]["root"] = str(MINI)
    raw["graph"] = graph
    raw["sources"].append({"id": "bp", "title": "The authors' blueprint", "authority": "author",
                           "licence": "Apache-2.0", "reuse": "quote"})
    raw["chapters"][0]["intro"] = "The authors' introduction, kept."
    by = {n["id"]: n for n in raw["nodes"]}
    by["both"]["given"] = {"source": "bp", "title": "Both squares $[0,\\infty)$",
                           "statement": "Both $2^2$ and $3^2$ are nonnegative.", "proof": "By \\ref{sq-nonneg}."}
    by["both"]["also"] = [{"decl": "first_part", "file": "Mini/Use.lean", "line": 11}]
    raw["nodes"] = [n for n in raw["nodes"] if n["id"] != "first"]
    raw["nodes"].append({"id": "idea", "chapter": "uses", "kind": "lemma",
                         "given": {"source": "bp", "title": "An informal step", "statement": "Squares grow.",
                                   "proof": "Clear."}})
    raw["nodes"].append({"id": "nat-le", "decl": "Nat.le_refl", "mathlib": True, "chapter": "basics",
                         "kind": "lemma", "given": {"source": "bp", "title": "Reflexivity", "statement": "$n\\le n$."}})
    raw["edges"] = raw.get("edges", []) + [{"from": "idea", "to": "both", "kind": "proof"},
                                           {"from": "two-sq", "to": "sq-nonneg", "kind": "proof"}]
    p = tmp_path / "given.json"
    p.write_text(json.dumps(raw))
    return load_skeleton(p)


def test_given_text_is_kept_and_checked(tmp_path):
    s = given_skeleton(tmp_path)
    decls, deps, rep = analyse(s)
    assert rep.informal == 1 and rep.external == 1
    assert "both" in decls and [x.full for x in s["_extra"]["both"]] == ["first_part"]
    # with the authors' graph, a link the code does not show is kept as a use (and still reported)
    assert ("two-sq", "sq-nonneg") in rep.unseen_edges and "sq-nonneg" in deps["two-sq"]["proof"]
    assert deps["idea"]["proof"] == {"both"}
    folder = tmp_path / "work"
    while True:
        w = Writer(s, tmp_path / "store.json", FolderBackend(folder), log=lambda *a: None)
        w.run(decls, deps, rep)
        if not w.pending:
            break
        assert not any(k in ("node-both", "node-idea", "node-nat-le", "chapter-basics") for k in w.pending)
        if not (folder / "answers" / "check-both.json").exists():
            assert "check-both" in w.pending
            prompt = (folder / "prompts" / "check-both.md").read_text()
            assert "first_part" in prompt and "together" in prompt
        answer_all(folder)
    store = json.loads((tmp_path / "store.json").read_text())
    assert store["nodes"]["both"]["statement"] == "Both $2^2$ and $3^2$ are nonnegative."
    assert store["chapters"]["basics"]["intro"] == "The authors' introduction, kept."
    write_latex(s, decls, deps, store, tmp_path / "src")
    tex = (tmp_path / "src" / "chapter" / "basics.tex").read_text() + (tmp_path / "src" / "chapter" / "uses.tex").read_text()
    assert r"\begin{lemma}[{Both squares $[0,\infty)$}]" in tex or r"\begin{theorem}[{Both squares $[0,\infty)$}]" in tex
    assert r"\lean{both, first_part}" in tex
    assert r"\lean{Nat.le_refl}" in tex and r"\mathlibok" in tex
    assert "kept as written; no Lean declaration states this step" in tex
    assert "The authors' introduction, kept." in tex
    # the informal node has no \lean and no \leanok
    idea = tex[tex.index(r"\label{idea}"):tex.index(r"\end{lemma}", tex.index(r"\label{idea}"))]
    assert r"\lean" not in idea
    bp = parse_blueprint(tmp_path / "src" / "web.tex")
    assert bp.nodes["both"].name == "Both squares $[0,\\infty)$"
    assert bp.nodes["nat-le"].mathlib_ok and not bp.nodes["idea"].lean


def test_a_node_without_lean_needs_given_text(tmp_path):
    raw = json.loads((MINI / "skeleton.json").read_text())
    raw["nodes"].append({"id": "loose", "chapter": "basics"})
    p = tmp_path / "s.json"
    p.write_text(json.dumps(raw))
    with pytest.raises(Exception, match="needs a given statement"):
        load_skeleton(p)


def test_a_chapter_title_with_maths_is_not_escaped(tmp_path):
    """A chapter title containing $...$ is LaTeX already: escaping its braces would break it."""
    raw = json.loads((MINI / "skeleton.json").read_text())
    raw["lean"]["root"] = str(MINI)
    raw["chapters"][0]["title"] = r"Bounds on $\sqrt{12}$ & more"
    raw["chapters"][1]["title"] = "Plain & simple"
    p = tmp_path / "s.json"
    p.write_text(json.dumps(raw))
    s = load_skeleton(p)
    decls, deps, rep = analyse(s)
    store = {"nodes": {n["id"]: {"title": n["id"], "statement": "x", "proof": ""} for n in s["nodes"]},
             "checks": {}, "chapters": {}}
    write_latex(s, decls, deps, store, tmp_path / "src")
    tex = "".join(f.read_text() for f in (tmp_path / "src" / "chapter").glob("*.tex"))
    assert r"\chapter{Bounds on $\sqrt{12}$ & more}" in tex
    assert r"\chapter{Plain \& simple}" in tex          # no maths: still escaped
