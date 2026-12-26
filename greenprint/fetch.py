"""Turn a GitHub URL into a folder on disk, so `--lean-root` can name a project by its URL.

A URL that points inside a repository (`.../tree/main/lean/OAI/NumberTheory/ABC`) names both the
repository to clone and the folder to read, which is what a reader has in hand when a formalisation
lives in a corner of a monorepo. The clone is blobless and sparse: only the subtree is fetched, so
a 4 GB repository costs what its corner costs.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

# https://github.com/owner/repo[.git][/tree|blob/<ref>[/<subpath>]]
GITHUB = re.compile(r"https://(?:www\.)?github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?"
                    r"(?:/(?:tree|blob)/([^/\s]+)(?:/([^\s?#]*))?)?/?(?:[?#].*)?$")


class FetchError(RuntimeError):
    pass


def parse(url: str) -> tuple[str, str, str | None, str] | None:
    """(owner, repo, ref or None, subpath) for a GitHub URL, else None."""
    m = GITHUB.match(url.strip())
    return (m.group(1), m.group(2), m.group(3), (m.group(4) or "").strip("/")) if m else None


def _run(cmd: list[str], cwd: Path | None = None) -> str:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise FetchError(f"{' '.join(cmd[:3])}... failed: {(p.stderr or p.stdout).strip().splitlines()[-1:]}")
    return p.stdout.strip()


def clone(url: str, into: Path, log=print) -> tuple[Path, str, str, str]:
    """Clone the repository a GitHub URL names. Returns (lean root, repo url, commit, subpath).

    The subtree the URL points at is the Lean root; the clone itself is the repository, so uses
    that reach outside the subtree can still be resolved by passing a wider `--folder`.
    """
    parts = parse(url)
    if not parts:
        raise FetchError(f"not a GitHub URL: {url}")
    owner, repo, ref, sub = parts
    repo_url = f"https://github.com/{owner}/{repo}"
    dest = Path(into) / repo
    if not (dest / ".git").is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        log(f"Cloning {repo_url} into {dest} (blobless; this takes a while for a large repository) ...")
        cmd = ["git", "clone", "--filter=blob:none", "--no-checkout"]
        if ref:
            cmd += ["--branch", ref]        # a branch or tag; a bare sha is fetched below instead
        try:
            _run(cmd + [repo_url, str(dest)])
        except FetchError:
            if not ref:
                raise
            _run(["git", "clone", "--filter=blob:none", "--no-checkout", repo_url, str(dest)])
            _run(["git", "fetch", "origin", ref], dest)
            _run(["git", "checkout", ref], dest)
    if sub:
        _run(["git", "sparse-checkout", "set", "--no-cone", sub], dest)
    _run(["git", "checkout"], dest)
    commit = _run(["git", "rev-parse", "HEAD"], dest)
    root = dest / sub if sub else dest
    if not root.is_dir():
        raise FetchError(f"{sub or '/'} is not a folder in {repo_url} at {commit[:9]}")
    return root, repo_url, commit, sub


def resolve(spec: str, cache: str | Path = ".greenprint-cache", log=print):
    """A local folder or a GitHub URL -> (path, repo_url or '', commit or '', subpath or '')."""
    if parse(spec):
        return clone(spec, Path(cache), log)
    p = Path(spec)
    if p.is_dir():
        return p, "", "", ""
    raise FetchError(f"no folder at {spec}, and not a GitHub URL either")
