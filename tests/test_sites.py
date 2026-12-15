"""Reading published blueprints: leanblueprint (plasTeX) sites and Verso Blueprint sites."""
import functools
import http.server
import json
import re
import shutil
import threading
from pathlib import Path

import pytest

from greenprint.htmlfrag import parse_html, sanitize, to_text
from greenprint.parse import parse_blueprint
from greenprint.render import build_page
from greenprint.sites import Site, SiteError, detect, read_site

HERE = Path(__file__).parent
PLASTEX = HERE / "fixtures" / "flt-regular-site"
VERSO = HERE / "fixtures" / "verso-site"
LATEX = HERE / "fixtures" / "flt-regular" / "blueprint" / "src" / "web.tex"
CFG = dict(repo_dir=None, repo_url=None, commit=None)


# ------------------------------------------------------------ leanblueprint
def test_plastex_site_matches_latex_sources():
    site, tex = read_site(PLASTEX), parse_blueprint(LATEX)
    assert site.source_kind == "plastex"
    assert site.title == "Fermat’s Last Theorem for regular primes"
    assert set(site.nodes) == set(tex.nodes)
    assert site.roots() == ["FLT_regular"]
    # same dependencies, except one \uses{} typo that only greenprint's LaTeX reader repairs
    missing = {(k, d) for k in tex.nodes for d in set(tex.nodes[k].deps) - set(site.nodes[k].deps)}
    assert missing == {("theorem:FLT_case_two", "defn:is_regular_number")}
    assert all(set(site.nodes[k].deps) <= set(tex.nodes[k].deps) for k in tex.nodes)
    for k in tex.nodes:   # formalisation status from the graph colours and ✓ marks
        assert (site.nodes[k].stmt_ok, site.nodes[k].proof_ok) == (tex.nodes[k].stmt_ok, tex.nodes[k].proof_ok), k
        assert sorted(site.nodes[k].lean) == sorted(tex.nodes[k].lean), k


def test_plastex_site_details():
    bp = read_site(PLASTEX)
    n = bp.nodes["lemma:unit_lemma"]
    assert n.kind == "lemma" and n.number == "3.7" and n.chapter == "Cyclotomic fields"
    assert r"\(\mathbb {Z}[\zeta _p]\)" in n.statement and n.proof == "See the Lean proof."
    assert bp.nodes["Hilbert90"].name == "Hilbert 90"
    assert bp.nodes["defn:is_regular_number"].kind == "definition"
    assert bp.nodes["Kummer_alt"].section == "Proof of Kummers Lemma"
    assert bp.dochome == "https://cbirkbeck.github.io/FltRegulartest/docs/"
    assert bp.nodes["FLT_regular"].lean_urls["flt_regular"].endswith("find/#doc/flt_regular")
    # \ref inside a proof is a dependency, as in the LaTeX
    assert "lemma:ideals_mult_to_power" in bp.nodes["theorem:FLT_case_one"].deps


def test_plastex_status_colours_for_unformalised_result():
    bp = read_site(PLASTEX)
    n = bp.nodes["lem:gen_dvd_by_frak_p"]          # blue border/background in the graph: not formalised yet
    assert n.stmt_ok is False and n.proof_ok is False


@pytest.fixture
def http_site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(HERE / "fixtures"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_reading_over_http(http_site):
    for url in (f"{http_site}/flt-regular-site/", f"{http_site}/flt-regular-site",
                f"{http_site}/flt-regular-site/index.html"):
        bp = read_site(url)
        assert len(bp.nodes) == 45 and bp.source == f"{http_site}/flt-regular-site/"
    bp = read_site(f"{http_site}/verso-site/")
    assert bp.source_kind == "verso" and len(bp.nodes) == 5


def test_not_a_blueprint(tmp_path, http_site):
    (tmp_path / "index.html").write_text("<html><body><h1>My project</h1><a href='blueprint/'>Blueprint</a></body></html>")
    with pytest.raises(SiteError, match="Point at the blueprint's own page"):
        read_site(tmp_path)
    with pytest.raises(SiteError):
        read_site(f"{http_site}/no-such-site/")


# ----------------------------------------------------------- Verso Blueprint
def test_verso_site():
    bp = read_site(VERSO)
    assert bp.source_kind == "verso" and bp.title == "Squares blueprint"
    # leanDecl previews skipped; a "bodyless" node (stated in Lean only) is a node too
    assert list(bp.nodes) == ["sq_def", "sq_nonneg", "mul_self", "lemma:pyth-triples", "SquareStruct"]
    sq = bp.nodes["sq_nonneg"]
    assert sq.kind == "lemma" and sq.number == "1.2" and sq.name is None
    # chapters come from the contents list, not from the document heading every page repeats
    assert sq.chapter == "Sums of squares" and bp.nodes["lemma:pyth-triples"].chapter == "Pythagorean triples"
    assert sq.uses == ["sq_def"] and sq.proof_uses == ["mul_self"] and sq.lean == ["sq_nonneg"]
    assert sq.lean_refs == ["Real.sqrt"]                  # a use of a Lean declaration is not a missing result
    assert bp.nodes["sq_def"].name == "Square" and bp.nodes["lemma:pyth-triples"].name == "Pythagorean triples"
    assert bp.nodes["lemma:pyth-triples"].deps == ["sq_def", "sq_nonneg", "SquareStruct"]   # «»-quoted names resolved
    assert bp.nodes["sq_def"].deps == ["SquareStruct"] and "stated in Lean only" in bp.nodes["SquareStruct"].statement_html
    assert bp.problems == ["ghost_label is used by 1 result (lemma:pyth-triples) but is not a result of this blueprint"]
    # status from the captured assessment (manifest.nodes), which wins over declaration-level status
    assert (sq.stmt_ok, sq.proof_ok) == (True, True)
    assert (bp.nodes["mul_self"].stmt_ok, bp.nodes["mul_self"].proof_ok) == (True, True)       # "waiting" counts
    assert (bp.nodes["lemma:pyth-triples"].stmt_ok, bp.nodes["lemma:pyth-triples"].proof_ok) == (False, False)
    assert (bp.nodes["sq_def"].stmt_ok, bp.nodes["sq_def"].proof_ok) == (True, True)          # implementation slot

    assert sq.lean_urls == {"sq_nonneg": "https://github.com/example/squares/blob/abc123/Squares/Basic.lean#L12"}
    assert bp.macros == {"\\NN": "\\mathbb{N}"}
    assert r"\(x^2 \ge 0\)" in sq.statement and r"\[x^2 = x \cdot x\]" in sq.proof
    assert 'data-ref="mul_self"' in sq.proof_html and 'data-ref="sq_def"' in sq.statement_html
    assert 'data-ref="sq_nonneg"' in bp.nodes["lemma:pyth-triples"].proof_html
    for bad in ("script", "onclick", "alert", "img", "evil"):
        assert bad not in sq.proof_html + bp.nodes["lemma:pyth-triples"].statement_html


def test_verso_node_without_page_joins_its_users_chapter(tmp_path):
    shutil.copytree(VERSO, tmp_path / "s")
    p = tmp_path / "s" / "-verso-data" / "blueprint-manifest.json"
    d = json.loads(p.read_text())
    for r in d["nodes"]:
        if "bodyless" in r:
            r["bodyless"]["href"] = None
    p.write_text(json.dumps(d))
    bp = read_site(tmp_path / "s")
    assert bp.nodes["SquareStruct"].chapter == "Sums of squares"            # chapter of sq_def, its first user
    assert len({n.chapter for n in bp.nodes.values()}) == 2


def test_verso_page_uses_site_links_and_titles():
    bp = read_site(VERSO)
    page = build_page(bp, {}, CFG)
    data = json.loads(re.search(r"const DATA=(.*?);</script>", page, re.S).group(1).replace("<\\/", "</"))
    n = data["nodes"]["sq_nonneg"]
    assert n["t"] == "Lemma 1.2"                           # blueprint heading until explained
    assert n["lean"][0]["url"].endswith("Basic.lean#L12") and n["lean_refs"] == ["Real.sqrt"]
    assert sorted(c["title"] for c in data["chapters"]) == ["Pythagorean triples", "Sums of squares"]


def test_verso_without_assessments_uses_declaration_status(tmp_path):
    shutil.copytree(VERSO, tmp_path / "s")
    p = tmp_path / "s" / "-verso-data" / "blueprint-manifest.json"
    d = json.loads(p.read_text())
    d["nodes"] = [r for r in d["nodes"] if "bodyless" in r]
    for r in d["nodes"]:
        del r["assessment"]
    p.write_text(json.dumps(d))
    bp = read_site(tmp_path / "s")
    assert (bp.nodes["mul_self"].stmt_ok, bp.nodes["mul_self"].proof_ok) == (True, False)     # sorry
    assert (bp.nodes["lemma:pyth-triples"].stmt_ok, bp.nodes["lemma:pyth-triples"].proof_ok) == (False, False)
    assert bp.nodes["SquareStruct"].stmt_ok is None                                           # nothing recorded


def test_verso_unknown_schema_is_reported(tmp_path):
    shutil.copytree(VERSO, tmp_path / "s")
    p = tmp_path / "s" / "-verso-data" / "blueprint-manifest.json"
    d = json.loads(p.read_text())
    d["vbpInternalSchemaVersion"] = 99
    p.write_text(json.dumps(d))
    bp = read_site(tmp_path / "s")
    assert any("schema 99" in x for x in bp.problems) and len(bp.nodes) == 5


def test_verso_reads_upstream_fixture_wrapper(tmp_path):
    """The manifest test fixture shipped in verso-blueprint wraps the manifest in {"manifest": …}."""
    (tmp_path / "-verso-data").mkdir()
    (tmp_path / "-verso-data" / "blueprint-manifest.json").write_text(json.dumps({"abiVersion": 1, "manifest": {
        "vbpInternalSchemaVersion": 31, "previews": [
            {"key": "alpha--statement", "targetKind": "block", "label": "alpha", "facet": "statement",
             "title": "Alpha statement", "href": "Chapter/#alpha--statement"}]}}))
    bp = read_site(tmp_path)
    assert list(bp.nodes) == ["alpha"] and bp.nodes["alpha"].kind == "theorem"


# ------------------------------------------------------------- sanitizing
@pytest.mark.parametrize("src,absent,present", [
    ('<p>x<script>alert(1)</script></p>', ["script", "alert"], ["<p>x</p>"]),
    ('<p onmouseover="x()">t</p>', ["onmouseover"], ["<p>t</p>"]),
    ('<a href="javascript:alert(1)">t</a>', ["javascript", "<a"], ["t"]),
    ('<a href="https://ok.example/a">t</a>', [], ['<a href="https://ok.example/a">t</a>']),
    ('<a href="sect0001.html">local</a>', ["<a"], ["local"]),
    ('<iframe src="https://evil.example"></iframe><p>k</p>', ["iframe", "evil"], ["<p>k</p>"]),
    ('<p style="color:red" class="x">s</p>', ["style", "class"], ["<p>s</p>"]),
    ('<p>&lt;b&gt; stays text</p>', ["<b>"], ["&lt;b&gt;"]),
])
def test_sanitize(src, absent, present):
    out = sanitize(parse_html(src))
    for a in absent:
        assert a not in out
    for p in present:
        assert p in out


def test_to_text_keeps_tex():
    assert to_text(sanitize(parse_html(r"<p>Let \(x&lt;y\).</p><ul><li>one</li></ul>"))) == "Let \\(x<y\\).\n- one"


# ------------------------------------------------------------ whole pipeline
def test_build_page_from_site_with_example_explanations():
    bp = read_site(PLASTEX)
    st = json.loads((HERE.parent / "examples" / "flt-regular" / "explanations.json").read_text())
    page = build_page(bp, st, CFG)
    data = json.loads(re.search(r"const DATA=(.*?);</script>", page, re.S).group(1).replace("<\\/", "</"))
    n = data["nodes"]["theorem:FLT_case_one"]
    assert n["t"] == "Case I" and r"\(p\)" in n["stmt"]
    assert '<a class="ref" href="#n-lemma-ideals-mult-to-power">' in n["proof"]
    assert data["meta"]["source_kind"] == "plastex"


def test_cli_with_site(tmp_path, monkeypatch, capsys):
    from greenprint.cli import main
    monkeypatch.chdir(tmp_path)
    main(["init", str(VERSO)])
    assert "Verso Blueprint" in capsys.readouterr().out
    main(["check"])
    out = capsys.readouterr().out
    assert "published Verso Blueprint site" in out and "5 results" in out and "2 chapters" in out
    assert "Marked formalised: 4" in out
    main(["build"])
    assert (tmp_path / "greenprint" / "index.html").stat().st_size > 15_000
