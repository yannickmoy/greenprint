"""Find where the Lean declarations named in a blueprint live, and link to them reliably.

Every link points at a source line in a fixed commit, so it cannot go stale:

1. the project's own sources (``repo_dir``)          -> repo_url/blob/<commit>/<file>#L<line>
2. its dependencies in ``.lake/packages/<name>``     -> <package url>/blob/<rev pinned in lake-manifest.json>/<file>#L<line>
3. a links file (``greenprint links`` writes one)    -> whatever URL it gives (null hides the link)

A blueprint name in Lean 3 style (``ideal.foo``, ``is_primitive_root.bar``) is retried in Lean 4 style
(``Ideal.foo``, ``IsPrimitiveRoot.bar``). A name found nowhere gets no link rather than a guessed one.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

DECL = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|nonrec|partial|unsafe|scoped)\s+)*"
    r"(?:theorem|lemma|def|abbrev|structure|class|instance|inductive|opaque|axiom)\s+([^\s(:{\[]+)")
NS = re.compile(r"^\s*namespace\s+(\S+)")
END = re.compile(r"^\s*end\s+(\S+)")
SKIP = {".lake", "lake-packages", "build", ".git"}


def git_head(repo: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip() or None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def web_url(url: str | None) -> str | None:
    """git URL -> https URL of the repository's web page."""
    if not url:
        return None
    url = url.strip().removesuffix(".git").rstrip("/")
    if url.startswith("git@github.com:"):
        url = "https://github.com/" + url.split(":", 1)[1]
    return url if url.startswith("http") else None


def scan(root: Path) -> dict[str, tuple[str, int]]:
    """Full declaration name -> (path relative to root, line)."""
    out: dict[str, tuple[str, int]] = {}
    for f in sorted(root.rglob("*.lean")):
        rel = f.relative_to(root)
        if any(part in SKIP for part in rel.parts[:-1]):
            continue
        ns: list[str] = []
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            if m := NS.match(line):
                ns += m.group(1).split(".")
            elif (m := END.match(line)) and ns:
                parts = m.group(1).split(".")
                if ns[-len(parts):] == parts:
                    del ns[-len(parts):]
            elif m := DECL.match(line):
                name = m.group(1)
                full = name[len("_root_."):] if name.startswith("_root_.") else ".".join(ns + [name])
                out.setdefault(full, (rel.as_posix(), i))
    return out


def lean4_spelling(name: str) -> str | None:
    """'is_primitive_root.zeta_pow' -> 'IsPrimitiveRoot.zeta_pow' (namespaces only)."""
    parts = name.split(".")
    if len(parts) < 2 or not any(p[:1].islower() for p in parts[:-1]):
        return None
    ns = ["".join(w[:1].upper() + w[1:] for w in p.split("_")) for p in parts[:-1]]
    new = ".".join(ns + [parts[-1]])
    return new if new != name else None


class Source:
    def __init__(self, label: str, root: Path, url: str | None, rev: str | None):
        self.label, self.url, self.rev = label, web_url(url), rev
        self.decls = scan(root)
        self.short: dict[str, list[str]] = {}
        for full in self.decls:
            self.short.setdefault(full.split(".")[-1], []).append(full)

    def find(self, name: str):
        if name in self.decls:
            return name
        cands = [c for c in self.short.get(name.split(".")[-1], []) if c == name or c.endswith("." + name)]
        return cands[0] if len(cands) == 1 else None

    def link(self, full: str) -> str | None:
        if not (self.url and self.rev):
            return None
        path, line = self.decls[full]
        return f"{self.url}/blob/{self.rev}/{path}#L{line}"


class LeanIndex:
    """The project's declarations, then those of its Lake dependencies."""

    def __init__(self, repo: Path | None, repo_url: str | None = None, commit: str | None = None,
                 overrides: dict | None = None, packages: bool = True):
        self.overrides = overrides or {}
        self.sources: list[Source] = []
        if repo and Path(repo).is_dir():
            repo = Path(repo)
            project = Source("project", repo, repo_url, commit or git_head(repo))
            if project.decls or any((repo / f).exists() for f in ("lakefile.lean", "lakefile.toml")):
                self.sources.append(project)        # only a folder that really holds Lean code
            if packages:
                self.sources += self._packages(repo)

    @staticmethod
    def _packages(repo: Path) -> list[Source]:
        pkdir = repo / ".lake" / "packages"
        if not pkdir.is_dir():
            return []
        pinned = {}
        mf = repo / "lake-manifest.json"
        if mf.is_file():
            try:
                for p in json.loads(mf.read_text()).get("packages", []):
                    pinned[p.get("name")] = (p.get("url"), p.get("rev"))
            except (ValueError, AttributeError):
                pass
        out = []
        for d in sorted(pkdir.iterdir()):
            if d.is_dir():
                url, rev = pinned.get(d.name, (None, None))
                out.append(Source(d.name, d, url, rev or git_head(d)))
        return out

    def resolve(self, name: str) -> dict:
        """{name, url (or None), where, note}"""
        if name in self.overrides:          # a saved decision, including a deliberate "no link"
            o = self.overrides[name]
            if isinstance(o, dict):
                return dict(name=name, url=o.get("url"), where=o.get("where", ""), note=o.get("note", ""), saved=True)
            return dict(name=name, url=o, where="", note="", saved=True)
        for candidate, note in ((name, ""), (lean4_spelling(name), "")):
            if not candidate:
                continue
            for src in self.sources:
                full = src.find(candidate)
                if full:
                    if candidate != name:
                        note = f"the blueprint uses the Lean 3 name; in Lean 4 it is {full}"
                    elif full != name:
                        note = f"full name {full}"
                    return dict(name=name, url=src.link(full), where=src.label, note=note)
        if not self.sources:
            return dict(name=name, url=None, where="", note="")    # nothing was searched: say nothing
        return dict(name=name, url=None, where="", note="not found in the code; the blueprint's name may be out of date")


def lean_links(names, index: LeanIndex):
    return [index.resolve(nm) for nm in names]
