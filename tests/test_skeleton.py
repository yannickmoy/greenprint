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


def test_bound_names_does_not_eat_types():
    """`(F E : Type) [Field F]` binds F and E; `Field` and `NumberField` stay uses."""
    from greenprint.leanscan import bound_names
    b = bound_names("theorem h : ∃ C : ℝ, ∀ (F E : Type) [Field F] [NumberField F], True")
    assert {"C", "E", "F"} <= b
    assert "Field" not in b and "NumberField" not in b and "ℝ" not in b


def test_bound_names_quantifiers_and_tactics():
    from greenprint.leanscan import bound_names
    assert {"p", "q"} <= bound_names("theorem g : ∀ p q : ℕ, 0 < p → True")
    assert "ℕ" not in bound_names("theorem g : ∀ p q : ℕ, 0 < p → True")
    assert {"a", "b", "h"} <= bound_names("theorem f (a b : Nat) (h : Nat.Coprime a b) : True")
    assert "Nat.Coprime" not in bound_names("theorem f (h : Nat.Coprime a b) : True")
    assert {"K", "bound"} <= bound_names("  obtain ⟨K, _, bound⟩ := Rational.reduction x")
    assert "x" in bound_names("def k := fun x => Nat.succ x")


def test_binder_does_not_shadow_a_real_use(tmp_path):
    """A global `def p` is not reported as used by a theorem whose statement binds `p`."""
    (tmp_path / "A.lean").write_text(
        "namespace N\n"
        "/-- a global -/\ndef p : Nat := 1\n"
        "/-- uses the global -/\ntheorem uses_it : p = 1 := rfl\n"
        "/-- binds its own p -/\ntheorem binds_it : ∀ p : Nat, p = p := fun _ => rfl\n"
        "end N\n")
    pr = Project(tmp_path)
    assert "N.p" in pr.uses("N.uses_it")
    assert "N.p" not in pr.uses("N.binds_it")


def test_bound_names_keeps_a_dotted_own_name_free(tmp_path):
    """`theorem abc.variants.quality` must not bind `quality`, a declaration it uses."""
    from greenprint.leanscan import bound_names
    b = bound_names("theorem abc.variants.quality (ε : ℝ) : quality 1 1 2 > 1")
    assert "quality" not in b and "ε" in b
