import subprocess
from pathlib import Path

import pytest

from greenprint.fetch import FetchError, clone, parse, resolve


def test_parse_plain_repo():
    assert parse("https://github.com/openai/math") == ("openai", "math", None, "")
    assert parse("https://github.com/openai/math.git") == ("openai", "math", None, "")
    assert parse("https://github.com/openai/math/") == ("openai", "math", None, "")


def test_parse_subtree():
    url = "https://github.com/openai/math/tree/main/lean/OAI/NumberTheory/ABC"
    assert parse(url) == ("openai", "math", "main", "lean/OAI/NumberTheory/ABC")


def test_parse_commit_and_blob():
    assert parse("https://github.com/a/b/tree/82134501e/lean") == ("a", "b", "82134501e", "lean")
    assert parse("https://github.com/a/b/blob/v1/x/y.lean") == ("a", "b", "v1", "x/y.lean")


def test_parse_rejects_other_hosts():
    assert parse("https://gitlab.com/a/b") is None
    assert parse("/tmp/somewhere") is None
    assert parse("https://github.com/onlyowner") is None


def test_resolve_local_folder(tmp_path):
    assert resolve(str(tmp_path)) == (tmp_path, "", "", "")


def test_resolve_rejects_nonexistent():
    with pytest.raises(FetchError):
        resolve("/no/such/folder/here")


def test_clone_subtree_of_a_local_repo(tmp_path):
    """The whole flow, against a repository on disk: only the named subtree is checked out."""
    src = tmp_path / "src"
    (src / "lean" / "Deep" / "Corner").mkdir(parents=True)
    (src / "lean" / "Deep" / "Corner" / "A.lean").write_text("theorem a : True := trivial\n")
    (src / "elsewhere.txt").write_text("not wanted\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"],
              ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"]):
        subprocess.run(["git", *c], cwd=src, check=True, capture_output=True)

    # clone() takes the URL apart; point the clone at the local repository instead of the network
    import greenprint.fetch as F
    real = F.parse
    F.parse = lambda u: ("o", "r", "main", "lean/Deep/Corner") if u == "URL" else real(u)
    try:
        F.GITHUB_BASE = None
        orig_run = F._run

        def run(cmd, cwd=None):
            cmd = [str(src) if c == "https://github.com/o/r" else c for c in cmd]
            return orig_run(cmd, cwd)
        F._run = run
        root, url, commit, sub = clone("URL", tmp_path / "cache", log=lambda *a: None)
    finally:
        F.parse, F._run = real, orig_run
    assert root == tmp_path / "cache" / "r" / "lean" / "Deep" / "Corner"
    assert (root / "A.lean").is_file()
    assert not (tmp_path / "cache" / "r" / "elsewhere.txt").exists()   # sparse: nothing else
    assert sub == "lean/Deep/Corner" and len(commit) == 40 and url == "https://github.com/o/r"
