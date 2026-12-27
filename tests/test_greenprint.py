import subprocess
import shutil
import json
import re
from pathlib import Path

import pytest

from greenprint.explain import Explainer, DryRunBackend, digest
from greenprint.parse import parse_blueprint, parse_macros, strip_comments
from greenprint.render import build_page, tex2html

HERE = Path(__file__).parent
FLT = HERE / "fixtures" / "flt-regular" / "blueprint" / "src" / "web.tex"
CFG = dict(docs_url="https://leanprover-community.github.io/mathlib4_docs", repo_dir=None,
           repo_url="https://github.com/leanprover-community/flt-regular", commit="abc")


class FakeModel:
    """Answers every prompt with well-formed JSON, recording what it was asked."""
    model = "fake-model"

    def __init__(self):
        self.prompts = []

    def complete(self, system, user, max_tokens=None):
        self.prompts.append(user)
        if user.startswith("Explain this"):
            label = re.search(r"from the blueprint", user) and len(self.prompts)
            return json.dumps(dict(t=f"Result {label}", lay="It says something about {{zeta|ζ}} and $x^p$.",
                                   idea="By a standard argument.", terms={"zeta": "ζ"}))
        if user.startswith("Result:"):
            return "```json\n" + json.dumps(dict(why="Needed later.")) + "\n```"
        if "glossary definition" in user:
            keys = re.findall(r"^- (\w+):", user, re.M)
            return json.dumps({k: dict(name=k, d=f"Definition of {k}.") for k in keys})
        if "chapter of the blueprint" in user:
            return json.dumps(dict(title="A chapter", intro="It does things."))
        if "Group them into" in user:
            ids = re.findall(r"^- (\S+) \|", user, re.M)
            return json.dumps(dict(chapters=[dict(title="First", nodes=ids[::2]), dict(title="Second", nodes=ids[1::2])]))
        if user.startswith("Draw one small illustration"):
            return '<svg viewBox="0 0 320 180"><circle cx="10" cy="10" r="5" fill="acc"/></svg>'
        if "story of the whole proof" in user:
            return json.dumps(dict(intro="It proves FLT.", steps=[["One", "First {{zeta|ζ}}."], ["Two", "Then {{unit|units}}."]],
                                   terms={"unit": "unit"}))
        raise AssertionError("unexpected prompt: " + user[:80])


# ------------------------------------------------------------------ parsing
def test_parse_flt_regular():
    bp = parse_blueprint(FLT)
    assert len(bp.nodes) == 45
    assert bp.roots() == ["FLT_regular"]
    assert set(bp.nodes["theorem:FLT_case_one"].deps) >= {"lem:flt_ideals_coprime", "lemma:ideals_mult_to_power"}
    # \uses that name Lean declarations are resolved to the statement carrying that \lean
    assert "defn_of_disc" in bp.nodes["lem:lin_indep_iff_disc_ne_zero"].deps
    assert bp.macros["\\lam"] == "\\lambda"
    assert "Washington" in bp.bib["washington"]
    assert any("is_regular_number" in p for p in bp.problems)
    levels = bp.topo_levels()
    pos = {k: i for i, lv in enumerate(levels) for k in lv}
    assert all(pos[d] < pos[k] for k, n in bp.nodes.items() for d in n.deps)


def test_macros_and_comments():
    m = parse_macros(r"\newcommand{\ZZ}{\mathbb{Z}} \newcommand\foo[2]{#1+#2} \DeclareMathOperator*{\argmax}{arg\,max} "
                     r"\def\a{\alpha} \renewcommand{\c}{\mathfrak c}")
    assert m == {"\\ZZ": "\\mathbb{Z}", "\\foo": "#1+#2", "\\argmax": "\\operatorname*{arg\\,max}",
                 "\\a": "\\alpha", "\\c": "\\mathfrak c"}
    assert strip_comments("a % b\nc \\% d") == "a \nc \\% d"


def test_tex2html():
    h = tex2html(r"By \cref{x} and \cite[Thm 1]{k}, \begin{align*} a &= b \end{align*} \emph{so} 50\% $a<b$.",
                 {"x": "A lemma"}, {"k": "Author, Book"})
    assert '<a class="ref" href="#n-x">A lemma</a>' in h
    assert "(Author, Book, Thm 1)" in h and "\\begin{aligned}" in h and "<em>so</em>" in h
    assert "50%" in h and "a&lt;b" in h


# -------------------------------------------------------------- explaining
def run(tmp_path, model=None, **kw):
    bp = parse_blueprint(FLT)
    model = model or FakeModel()
    ex = Explainer(bp, tmp_path / "ex.json", model, audience="newcomers", workers=2, log=lambda *a: None, **kw)
    ex.run(chapters=kw.pop("chapters", "sections") if False else "sections")
    return bp, model, json.loads((tmp_path / "ex.json").read_text())


def test_full_pipeline(tmp_path):
    bp, model, st = run(tmp_path)
    assert set(st["nodes"]) == set(bp.nodes)
    assert all(r["t"] and r["lay"] and r["why"] for r in st["nodes"].values())
    assert sorted(k for c in st["chapters"] for k in c["nodes"]) == sorted(bp.nodes)
    assert st["story"]["steps"][0][0] == "One"
    assert set(st["glossary"]) == {"zeta", "unit"}
    # bottom-up: every node prompt that lists dependencies shows their generated titles
    case1 = next(p for p in model.prompts if "has no solutions with $x,y,z \\in \\ZZ$ and $\\gcd(xyz,p)=1$" in p)
    assert "Result " in case1.split("IT DEPENDS ON")[1]


def test_rerun_is_incremental_and_keeps_human_edits(tmp_path):
    run(tmp_path)
    path = tmp_path / "ex.json"
    st = json.loads(path.read_text())
    st["nodes"]["FLT_regular"]["lay"] = "Edited by a person."
    st["nodes"]["defn_of_disc"]["why"] = "A person's reason."
    path.write_text(json.dumps(st))
    _, model, st2 = run(tmp_path)
    assert model.prompts == []                         # nothing changed: no calls
    _, model, st3 = run(tmp_path, force=True)          # forced: machine text redone, edits kept
    assert st3["nodes"]["FLT_regular"]["lay"] == "Edited by a person."
    assert st3["nodes"]["defn_of_disc"]["why"] == "A person's reason."
    assert len(model.prompts) > 80


def test_changed_statement_is_redone(tmp_path, monkeypatch):
    bp, _, _ = run(tmp_path)
    import greenprint.parse as P
    orig = P.Node.digest
    monkeypatch.setattr(P.Node, "digest", lambda self: "changed" if self.id == "lemma:unit_lemma" else orig(self))
    m = FakeModel()
    ex = Explainer(parse_blueprint(FLT), tmp_path / "ex.json", m, audience="x", log=lambda *a: None)
    ex.run()
    node_prompts = [p for p in m.prompts if p.startswith("Explain this")]
    assert len(node_prompts) == 1 and "Any unit $u$" in node_prompts[0]


def test_dry_run_writes_prompts(tmp_path):
    bp = parse_blueprint(FLT)
    ex = Explainer(bp, tmp_path / "ex.json", DryRunBackend(tmp_path / "prompts"), audience="x", log=lambda *a: None)
    ex.run()
    files = list((tmp_path / "prompts").glob("*.txt"))
    assert files and "### SYSTEM" in files[0].read_text()


def test_llm_regrouping(tmp_path):
    bp = parse_blueprint(FLT)
    ex = Explainer(bp, tmp_path / "ex.json", FakeModel(), audience="x", log=lambda *a: None)
    ex.run(chapters="llm")
    st = json.loads((tmp_path / "ex.json").read_text())
    assert len(st["chapters"]) == 2


# ------------------------------------------------------------------ building
def test_build_page(tmp_path):
    bp, _, st = run(tmp_path)
    page = build_page(bp, st, CFG)
    data = json.loads(re.search(r"const DATA=(.*?);</script>", page, re.S).group(1).replace("<\\/", "</"))
    assert len(data["nodes"]) == 45 and data["main"] == "FLT_regular"
    assert all(n["ch"] in {c["id"] for c in data["chapters"]} for n in data["nodes"].values())
    assert "__TITLE__" not in page and "/*DATA*/" not in page


def test_build_without_explanations():
    bp = parse_blueprint(FLT)
    page = build_page(bp, {}, CFG)
    assert "const DATA=" in page


def test_example_explanations_are_complete():
    st = json.loads((HERE.parent / "examples" / "flt-regular" / "explanations.json").read_text())
    bp = parse_blueprint(FLT)
    assert set(st["nodes"]) == set(bp.nodes)
    used = {k for r in st["nodes"].values() for v in r.values() if isinstance(v, str)
            for k in re.findall(r"\{\{(\w+)\|", v)}
    assert used <= set(st["glossary"])


def test_force_keeps_edited_glossary_and_chapters(tmp_path):
    run(tmp_path)
    path = tmp_path / "ex.json"
    st = json.loads(path.read_text())
    st["glossary"]["zeta"]["d"] = "A person's definition."
    st["chapters"][0]["title"] = "My own title"
    path.write_text(json.dumps(st))
    _, _, st2 = run(tmp_path, force=True)
    assert st2["glossary"]["zeta"]["d"] == "A person's definition."
    assert st2["chapters"][0]["title"] == "My own title"
    assert st2["glossary"]["unit"]["d"] == "Definition of unit."


def test_eqref_and_aliases():
    h = tex2html(r"by \eqref{ah} and \eqref{zz}", {"b": "B"}, {}, {"ah": "b"})
    assert '<a class="ref" href="#n-b">(ah)</a>' in h and "(zz)" in h


def test_cli_init_check_build(tmp_path, monkeypatch, capsys):
    import shutil
    from greenprint.cli import main
    shutil.copytree(HERE / "fixtures" / "flt-regular", tmp_path / "proj")
    monkeypatch.chdir(tmp_path / "proj")
    main(["init"])
    main(["check"])
    out = capsys.readouterr().out
    assert "45 results" in out and "FLT_regular" in out
    main(["build"])
    assert (tmp_path / "proj" / "greenprint" / "index.html").stat().st_size > 50_000


# ------------------------------------------------------------------ figures
from greenprint.figures import sanitize_svg


def test_sanitizer_keeps_drawing_and_maps_colours():
    s = sanitize_svg('<svg viewBox="0 0 320 180"><defs><marker id="a"><path d="M0,0L10,5z" fill="acc"/></marker></defs>'
                     '<circle cx="5" cy="5" r="3" fill="teal" stroke="ink"/><text x="1" y="2">ζ²</text>'
                     '<path d="M0,0 L5,5" marker-end="url(#a)"/></svg>', "f1")
    assert 'fill="var(--teal)"' in s and 'stroke="var(--ink)"' in s and "ζ²" in s
    assert 'id="f1-a"' in s and 'marker-end="url(#f1-a)"' in s
    assert '<text x="1" y="2" fill="var(--ink)">' in s


@pytest.mark.parametrize("bad", [
    '<svg viewBox="0 0 10 10"><script>alert(1)</script><circle r="1"/></svg>',
    '<svg viewBox="0 0 10 10" onload="alert(1)"><circle r="1" onclick="x()"/></svg>',
    '<svg viewBox="0 0 10 10"><foreignObject><div>x</div></foreignObject><circle r="1"/></svg>',
    '<svg viewBox="0 0 10 10"><a href="https://evil.example"><circle r="1"/></a><circle r="2"/></svg>',
    '<svg viewBox="0 0 10 10"><circle r="1" fill="url(https://evil.example/x.svg)" style="fill:red"/></svg>',
    '<svg viewBox="0 0 10 10"><image href="https://evil.example/x.png"/><circle r="1"/></svg>',
])
def test_sanitizer_strips_active_content(bad):
    s = sanitize_svg(bad, "x")
    assert s and "<circle" in s
    for word in ("script", "onload", "onclick", "foreignObject", "evil", "style", "<a", "image", "alert"):
        assert word not in s


@pytest.mark.parametrize("junk", [None, "", "no svg here", "<svg>unclosed", '<!DOCTYPE x [<!ENTITY a "b">]><svg viewBox="0 0 1 1"><circle r="1"/></svg>',
                                  '<svg><circle r="1"/></svg>'])
def test_sanitizer_rejects_unusable(junk):
    assert sanitize_svg(junk) is None


def test_sanitizer_accepts_fenced_and_sized():
    s = sanitize_svg('```svg\n<svg width="320" height="180"><rect width="5" height="5" fill="soft"/></svg>\n```')
    assert 'viewBox="0 0 320 180"' in s and 'width="320"' not in s


FIG = '<svg viewBox="0 0 320 180"><circle cx="10" cy="10" r="5" fill="acc"/></svg>'


class FigModel(FakeModel):
    def complete(self, system, user, max_tokens=None):
        if user.startswith("Draw one small illustration"):
            self.prompts.append(user)
            return "Here it is:\n" + FIG
        return super().complete(system, user, max_tokens)


def test_figures_pass_and_render(tmp_path):
    bp, model, st = run(tmp_path, model=FigModel())
    assert st["story"]["figures"] == [FIG, FIG]
    assert sum(p.startswith("Draw one small illustration") for p in model.prompts) == 2
    page = build_page(bp, st, CFG)
    data = json.loads(re.search(r"const DATA=(.*?);</script>", page, re.S).group(1).replace("<\\/", "</"))
    assert all('fill="var(--acc)"' in f for f in data["figs"])


def test_edited_figure_is_kept(tmp_path):
    run(tmp_path, model=FigModel())
    p = tmp_path / "ex.json"
    st = json.loads(p.read_text())
    st["story"]["figures"][0] = FIG.replace("acc", "teal")
    p.write_text(json.dumps(st))
    _, model, st2 = run(tmp_path, model=FigModel(), force=True)
    assert st2["story"]["figures"][0] == FIG.replace("acc", "teal")


def test_no_figures_option(tmp_path):
    bp = parse_blueprint(FLT)
    m = FigModel()
    Explainer(bp, tmp_path / "ex.json", m, audience="x", log=lambda *a: None, figures=False).run()
    assert not any(p.startswith("Draw one small illustration") for p in m.prompts)


def test_example_figures_survive_sanitizer():
    st = json.loads((HERE.parent / "examples" / "flt-regular" / "explanations.json").read_text())
    figs = st["story"]["figures"]
    assert len(figs) == len(st["story"]["steps"]) and all(figs)
    assert all(sanitize_svg(f, f"t{i}") for i, f in enumerate(figs))


# --------------------------------------------------------------- Lean links
from greenprint.lean import LeanIndex, lean4_spelling


def make_project(tmp_path):
    (tmp_path / "Proj").mkdir()
    (tmp_path / "Proj" / "Main.lean").write_text(
        "namespace FltRegular\n\ntheorem caseI : True := trivial\n\nend FltRegular\n\ntheorem flt_regular : True := trivial\n")
    m = tmp_path / ".lake" / "packages" / "mathlib" / "Mathlib" / "RingTheory"
    m.mkdir(parents=True)
    (m / "Ideal.lean").write_text("namespace Ideal\n\n/-- doc -/\ntheorem exists_eq_pow_of_mul_eq_pow : True := trivial\n\nend Ideal\n"
                                  "@[simp] lemma Algebra.discr_isIntegral : True := trivial\n")
    (tmp_path / "lake-manifest.json").write_text(json.dumps({"packages": [
        {"name": "mathlib", "url": "https://github.com/leanprover-community/mathlib4.git", "rev": "abc123"}]}))
    return LeanIndex(tmp_path, "https://github.com/o/proj", "c0ffee")


def test_lean_links_project_package_and_lean3(tmp_path):
    ix = make_project(tmp_path)
    r = ix.resolve("FltRegular.caseI")
    assert r["url"] == "https://github.com/o/proj/blob/c0ffee/Proj/Main.lean#L3" and r["where"] == "project"
    r = ix.resolve("Algebra.discr_isIntegral")
    assert r["url"] == "https://github.com/leanprover-community/mathlib4/blob/abc123/Mathlib/RingTheory/Ideal.lean#L7"
    assert r["where"] == "mathlib"
    r = ix.resolve("ideal.exists_eq_pow_of_mul_eq_pow")
    assert r["url"].endswith("Ideal.lean#L4") and "Lean 3" in r["note"]
    r = ix.resolve("caseI")                                   # unambiguous short name
    assert r["url"].endswith("Main.lean#L3") and "FltRegular.caseI" in r["note"]
    r = ix.resolve("no_such_thing")
    assert r["url"] is None and "not found" in r["note"]


def test_lean_links_overrides_win(tmp_path):
    ix = make_project(tmp_path)
    ix.overrides = {"no_such_thing": "https://example.org/x", "flt_regular": None}
    assert ix.resolve("no_such_thing")["url"] == "https://example.org/x"
    assert ix.resolve("flt_regular")["url"] is None


def test_lean4_spelling():
    assert lean4_spelling("is_primitive_root.zeta_pow_sub") == "IsPrimitiveRoot.zeta_pow_sub"
    assert lean4_spelling("Algebra.discr") is None and lean4_spelling("flt_regular") is None


def test_links_command_and_build(tmp_path, monkeypatch, capsys):
    import shutil
    from greenprint.cli import main
    shutil.copytree(HERE / "fixtures" / "flt-regular", tmp_path / "proj")
    monkeypatch.chdir(tmp_path / "proj")
    (tmp_path / "proj" / "FltRegular.lean").write_text("theorem flt_regular : True := trivial\n")
    main(["init"])
    with open("greenprint.toml", "a") as f:
        pass
    text = open("greenprint.toml").read().replace("[project]", '[project]\nrepo_url = "https://github.com/o/p"', 1)
    open("greenprint.toml", "w").write(text.replace('# commit = "..."', 'commit = "abc"'))
    main(["links"])
    links = json.loads((tmp_path / "proj" / "greenprint" / "lean-links.json").read_text())
    assert links["flt_regular"]["url"] == "https://github.com/o/p/blob/abc/FltRegular.lean#L1"
    assert links["Hilbert92"]["url"] is None
    main(["build"])
    page = (tmp_path / "proj" / "greenprint" / "index.html").read_text()
    assert "https://github.com/o/p/blob/abc/FltRegular.lean#L1" in page and "mathlib4_docs/find" not in page


def test_project_urls_come_from_the_blueprint(tmp_path, monkeypatch, capsys):
    """leanblueprint's \\home, \\github and \\dochome (in web.tex) give the project URLs."""
    import shutil
    from greenprint.cli import main
    shutil.copytree(HERE / "fixtures" / "flt-regular", tmp_path / "proj")
    src = tmp_path / "proj" / "blueprint" / "src"
    for f in src.glob("*.tex"):       # drop the fixture's own \\home/\\github/\\dochome
        f.write_text(re.sub(r"\\(home|github|dochome)\{[^}]*\}", "", f.read_text()))
    web = src / "web.tex"
    web.write_text(web.read_text().replace("\\begin{document}",
        "\\home{https://example.org/flt}\n\\github{https://github.com/o/fromtex.git}\n"
        "\\dochome{https://o.github.io/fromtex/docs}\n%\\github{https://github.com/o/commented}\n\\begin{document}"))
    (tmp_path / "proj" / "FltRegular.lean").write_text("theorem flt_regular : True := trivial\n")
    monkeypatch.chdir(tmp_path / "proj")
    main(["init"])
    cfg = open("greenprint.toml").read()
    assert "taken from the blueprint" in cfg and '\nrepo_url' not in cfg
    with open("greenprint.toml", "a"):
        pass
    open("greenprint.toml", "w").write(cfg.replace('# commit = "..."', 'commit = "abc"'))
    main(["check"])
    out = capsys.readouterr().out
    assert "Repository: https://github.com/o/fromtex (from the blueprint's \\github)" in out
    assert "home page https://example.org/flt" in out and "API docs https://o.github.io/fromtex/docs" in out
    main(["build"])
    page = (tmp_path / "proj" / "greenprint" / "index.html").read_text()
    assert "https://github.com/o/fromtex/blob/abc/FltRegular.lean#L1" in page
    assert "https://example.org/flt" in page and "https://o.github.io/fromtex/docs" in page
    assert "o/commented" not in page


def test_flt_regular_declares_its_urls():
    bp = parse_blueprint(FLT)
    assert bp.github == "https://github.com/leanprover-community/flt-regular/"
    assert bp.home == "https://leanprover-community.github.io/flt-regular/"


def test_config_url_overrides_blueprint(tmp_path, monkeypatch, capsys):
    import shutil
    from greenprint.cli import main
    shutil.copytree(HERE / "fixtures" / "flt-regular", tmp_path / "proj")
    monkeypatch.chdir(tmp_path / "proj")
    main(["init"])
    cfg = open("greenprint.toml").read().replace("[project]", '[project]\nrepo_url = "https://github.com/o/override"', 1)
    open("greenprint.toml", "w").write(cfg)
    main(["check"])
    assert "Repository: https://github.com/o/override (from greenprint.toml)" in capsys.readouterr().out


# ------------------------------------------------------- formalisation status
def test_story_is_told_where_formalisation_stands(tmp_path):
    bp, model, st = run(tmp_path)
    story = next(p for p in model.prompts if "story of the whole proof" in p)
    assert "FORMALISATION STATUS: 43 of 45 results are fully formalised in Lean" in story
    assert "where the formalisation in Lean stands" in story
    node = next(p for p in model.prompts if p.startswith("Explain this"))
    assert "FORMALISATION STATUS:" in node
    assert "_dp" in st["story"]


def test_redo_only_the_story(tmp_path):
    bp, _, st = run(tmp_path)
    again = FakeModel()
    Explainer(bp, tmp_path / "ex.json", again, audience="newcomers", log=lambda *a: None, redo=["story"]).run()
    asked = {("story" if "story of the whole proof" in p else "figure" if p.startswith("Draw") else "other") for p in again.prompts}
    assert asked == {"story", "figure"}          # new story, so new figures; nothing else is redone
    with pytest.raises(ValueError):
        Explainer(bp, tmp_path / "ex.json", again, audience="x", log=lambda *a: None, redo=["everything"])


def test_story_refreshes_when_formalisation_moves_on(tmp_path):
    bp, _, _ = run(tmp_path)
    bp.nodes["FLT_regular"].proof_ok = False       # the blueprint now says something else
    again = FakeModel()
    Explainer(bp, tmp_path / "ex.json", again, audience="newcomers", log=lambda *a: None).run()
    assert any("story of the whole proof" in p for p in again.prompts)
    assert not any(p.startswith("Explain this") for p in again.prompts)


def test_latex_status_states():
    from greenprint.status import summary
    s = summary(parse_blueprint(FLT))
    assert s["known"] and s["counts"]["formalised"] == 43 and s["done"] == 43


# ---------------------------------------------------------- GitHub Pages site
def test_pages_site(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("pages", Path(__file__).parent.parent / "tools" / "pages.py")
    pages = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pages)
    bp = parse_blueprint(FLT)
    ex = tmp_path / "examples"
    (ex / "flt").mkdir(parents=True)
    (ex / "flt" / "index.html").write_text(build_page(bp, {}, CFG))
    (ex / "empty").mkdir()
    assert pages.main(["--examples", str(ex), "--out", str(tmp_path / "site"), "--repo", "me/greenprint"]) == 0
    land = (tmp_path / "site" / "index.html").read_text()
    assert (tmp_path / "site" / "examples" / "flt" / "index.html").exists()
    assert 'href="examples/flt/"' in land and "45 results" in land and "https://github.com/me/greenprint" in land
    assert "empty" not in land


def test_main_result_can_be_chosen():
    bp = parse_blueprint(FLT)
    default = bp.main_results()[0]
    other = bp.main_results()[-1]
    bp.main = other
    assert bp.main_results()[0] == other and default in bp.main_results()


@pytest.mark.parametrize("flag", ["--version", "-v"])
def test_version(flag, capsys):
    from greenprint import __version__
    from greenprint.cli import main
    with pytest.raises(SystemExit) as e:
        main([flag])
    assert e.value.code == 0 and capsys.readouterr().out.strip() == f"greenprint {__version__}"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the page's script")
def test_blank_line_in_a_story_step_starts_a_paragraph():
    page = (Path(__file__).parents[1] / "greenprint" / "template.html").read_text(encoding="utf-8")
    line = next(l for l in page.splitlines() if l.startswith("const paras="))
    js = "const txt=s=>s;" + line + "process.stdout.write(paras('one\\n\\ntwo')+'|'+paras('one two'))"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
    assert out == "<p>one</p><p>two</p>|<p>one two</p>"


def test_story_prompt_asks_for_sense_not_completeness(tmp_path):
    """A high-school reader must follow what is said; details may be left out. Each picture matches its step."""
    from greenprint.explain import figure_prompt
    _bp, model, _st = run(tmp_path)
    story = next(p for p in model.prompts if "story of the whole proof" in p)
    for rule in ("It is written for newcomers", "does not have to be complete", "It has to make sense",
                 "better to skip a detail than to mention it without explaining it",
                 "Use a formula only if it is short", "Say what a letter stands for"):
        assert rule in story
    assert "{{key|text}}" in story and "{{{{" not in story
    fig = figure_prompt("T", [["One", "Take {{margin|the margin}} ε."], ["Two", "Then $K = 3^H$."]], 1)
    assert "Then $K = 3^H$." in fig and "the same letters and names" in fig


def test_paragraph_breaks_survive_the_repair_of_unescaped_latex():
    from greenprint.explain import parse_json
    raw = r'{"a": "First $\frac12$.\n\nTwo, then $\nu \neq 0$.\n\nin lower case"}'
    assert parse_json(raw)["a"] == "First $\\frac12$.\n\nTwo, then $\\nu \\neq 0$.\n\nin lower case"


def test_redo_accepts_commas_and_repeats():
    """--redo story,figures must work, not only --redo story --redo figures."""
    from greenprint.cli import build_parser
    one = build_parser().parse_args(["explain", "--redo", "story,figures"])
    assert [p for g in one.redo for p in g] == ["story", "figures"]
    two = build_parser().parse_args(["explain", "--redo", "story", "--redo", "figures"])
    assert [p for g in two.redo for p in g] == ["story", "figures"]
    with pytest.raises(SystemExit):
        build_parser().parse_args(["explain", "--redo", "story,nonsense"])


def test_story_step_with_a_trailing_extra_is_accepted(tmp_path):
    """A model that returns ["heading", "text", ""] should not cost a retry."""
    class M(FakeModel):
        def complete(self, system, user, max_tokens=None):
            if "story of the whole proof" not in user:
                return super().complete(system, user, max_tokens)
            self.prompts.append(user)
            return json.dumps({"intro": "i", "steps": [["h", "t", ""], ["h2", "t2"]], "terms": {}})
    model = M()
    _bp, _m, st = run(tmp_path, model=model)
    assert st["story"]["steps"] == [["h", "t"], ["h2", "t2"]]
    assert sum("story of the whole proof" in p for p in model.prompts) == 1
