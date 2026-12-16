from pathlib import Path

from greenprint.leanscan import Project
from greenprint.skeleton import build, dominators

MINI = Path(__file__).parent / "fixtures" / "lean-mini"


def test_dominators_diamond():
    #   r -> a, b ; a -> c ; b -> c ; c -> d
    succ = {"r": ["a", "b"], "a": ["c"], "b": ["c"], "c": ["d"]}
    idom, order = dominators(succ, "r")
    assert idom["a"] == "r" and idom["b"] == "r"
    assert idom["c"] == "r"          # reached by two paths
    assert idom["d"] == "c"
    assert set(order) == {"r", "a", "b", "c", "d"}


def test_scan_resolves_names():
    p = Project(MINI)
    assert "Mini.sq" in p.decls and "Mini.Level.Gm" in p.decls
    assert p.decls["Mini.sq"].doc.startswith("The square")
    both = p.decls["both"]
    assert {"Mini.sq", "Mini.sq_nonneg"} <= p.uses("both")
    assert "Mini.sq" in both.uses_statement
    assert "both" in p.uses("first_part")       # projection .1 is dropped
    assert p.decls["unfinished"].escapes or "sorry" in p.decls["unfinished"].body


def test_closure_and_skeleton():
    p = Project(MINI)
    assert p.closure(["first_part"]) >= {"first_part", "both", "Mini.sq", "Mini.sq_nonneg"}
    sk = build(p, ["first_part"], size=10, title="mini", undocumented=0)
    ids = {n["id"] for n in sk["nodes"]}
    assert "first_part" in ids
    assert any(n["decl"] == "Mini.sq" for n in sk["nodes"])   # used in the statement of a root
    assert all(e.get("from_lean") for e in sk["edges"])


def test_skeleton_command(tmp_path):
    import json
    from greenprint.cli import main
    out = tmp_path / "sk.json"
    main(["skeleton", str(MINI), "--main", "first_part", "--size", "5", "--undocumented", "0", "-o", str(out)])
    sk = json.loads(out.read_text())
    assert sk["schema"] == "greenprint-skeleton/1"
    assert {n["decl"] for n in sk["nodes"]} >= {"first_part", "Mini.sq"}
    assert sk["sources"][0]["reuse"] == "paraphrase"        # no licence given


def test_skeleton_from_an_existing_blueprint(tmp_path):
    """--from-blueprint: the blueprint's text and claims, checked against the code."""
    import json
    from greenprint.blueprint import analyse, load_skeleton
    from greenprint.cli import main
    out = tmp_path / "sk.json"
    main(["skeleton", str(MINI), "--from-blueprint", str(MINI / "blueprint" / "web.tex"), "-o", str(out)])
    raw = json.loads(out.read_text())
    by = {n["id"]: n for n in raw["nodes"]}
    assert by["sq-nonneg"]["given"]["statement"] == "Every square is nonnegative."
    assert by["sq-nonneg"]["file"] == "Mini/Basic.lean" and by["two-sq"]["file"] == "Mini/Use.lean"
    assert "file" not in by["gone"] and raw["graph"] == "authors"
    s = load_skeleton(out)
    decls, deps, rep = analyse(s)
    claims = dict(rep.claims)
    assert "not in the code" in claims["gone"]
    assert "sorry" in claims["nine"]
    assert "not marked \\leanok" in claims["two-sq"]
    assert "sq" not in claims and "sq-nonneg" not in claims
    assert any("Mini.gone" in m for m in rep.missing)
