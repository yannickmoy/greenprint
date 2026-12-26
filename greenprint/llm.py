"""Ways of calling a language model: Claude or Codex, through an API or a local CLI.

Selection (``provider`` x ``via``, both default to "auto"):

  1. an API, if its key is set:   ANTHROPIC_API_KEY -> Claude API,  OPENAI_API_KEY -> OpenAI API
  2. otherwise a signed-in CLI:   ``claude`` (Claude Code)          ``codex`` (Codex CLI)

With provider "auto", Claude is tried before Codex at each step, so any API beats any CLI.
Every backend has the same interface: ``complete(system, user, max_tokens) -> str``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MODELS = {
    "claude-api": "claude-sonnet-5-5",
    "openai-api": "gpt-6.3-astra",
    "claude-cli": None,          # None: use the CLI's own default model
    "codex-cli": None,
}
AUTH_HINTS = ("not logged in", "not signed in", "isn't signed in", "authentication", "unauthorized", "401",
              "invalid api key", "invalid x-api-key", "codex login", "/login")


class BackendError(RuntimeError):
    """A call failed. ``fatal`` errors (no auth, missing tool) are not worth retrying."""

    def __init__(self, msg: str, fatal: bool = False, refused: bool = False):
        super().__init__(msg)
        self.fatal = fatal
        self.refused = refused    # declined by the provider's safety filter: skip this request, keep going


REFUSAL_HINTS = ("safeguards flagged", "usage policy", "legal/aup", "content policy", "refused to respond")


def _is_refusal(text: str) -> bool:
    """The provider declined this one request (its safety filter), as opposed to a broken setup."""
    t = text.lower()
    return any(h in t for h in REFUSAL_HINTS)


def _is_auth_problem(text: str) -> bool:
    t = text.lower()
    return any(h in t for h in AUTH_HINTS)


# ----------------------------------------------------------------- APIs
class ClaudeAPI:
    kind, default_workers = "claude-api", 4

    def __init__(self, model: str | None = None):
        import anthropic                                  # checked by availability()
        self.client = anthropic.Anthropic()
        self.model = model or DEFAULT_MODELS[self.kind]
        self.label = f"{self.model} (Claude API)"

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        import anthropic
        try:
            r = self.client.messages.create(model=self.model, max_tokens=max_tokens or 1500, system=system,
                                            messages=[{"role": "user", "content": user}])
        except anthropic.AuthenticationError as e:
            raise BackendError(f"Claude API rejected the key: {e}", fatal=True)
        except (anthropic.NotFoundError, anthropic.BadRequestError) as e:
            refused = _is_refusal(str(e))
            raise BackendError(f"Claude API refused the request: {e}", fatal=not refused, refused=refused)
        except anthropic.APIError as e:
            raise BackendError(f"Claude API error: {e}")
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")


class OpenAIAPI:
    kind, default_workers = "openai-api", 4

    def __init__(self, model: str | None = None):
        import openai
        self.client = openai.OpenAI()
        self.model = model or DEFAULT_MODELS[self.kind]
        self.label = f"{self.model} (OpenAI API)"

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        import openai
        try:
            # reasoning models count their thinking against max_output_tokens: leave room
            r = self.client.responses.create(model=self.model, instructions=system, input=user,
                                             max_output_tokens=max(8000, 4 * (max_tokens or 1500)))
        except openai.AuthenticationError as e:
            raise BackendError(f"OpenAI API rejected the key: {e}", fatal=True)
        except (openai.NotFoundError, openai.BadRequestError) as e:
            raise BackendError(f"OpenAI API refused the request: {e}", fatal=True)
        except openai.APIError as e:
            raise BackendError(f"OpenAI API error: {e}")
        if getattr(r, "status", "completed") == "incomplete":
            raise BackendError(f"OpenAI response incomplete: {getattr(r, 'incomplete_details', '')}")
        return r.output_text


# ----------------------------------------------------------------- CLIs
class _CLI:
    default_workers = 2
    timeout = 600

    def _run(self, cmd: list[str], stdin: str, cwd: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=cwd, timeout=self.timeout)
        except FileNotFoundError:
            raise BackendError(f"'{cmd[0]}' was not found", fatal=True)
        except subprocess.TimeoutExpired:
            raise BackendError(f"'{cmd[0]}' did not answer within {self.timeout} s")


class ClaudeCLI(_CLI):
    """Claude Code in print mode, with every tool switched off: a plain question and answer."""
    kind = "claude-cli"

    def __init__(self, model: str | None = None, exe: str = "claude", timeout: int = 600):
        self.exe, self.model, self.timeout = exe, model, timeout
        self.label = f"Claude Code ({model or 'its default model'})"

    def command(self, system: str) -> list[str]:
        cmd = [self.exe, "-p", "--output-format", "json", "--system-prompt", system,
               "--no-session-persistence", "--tools", ""]
        if self.model:
            cmd += ["--model", self.model]
        return cmd

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        with tempfile.TemporaryDirectory(prefix="greenprint-") as tmp:   # empty folder: no project context
            p = self._run(self.command(system), user, tmp)
        out = p.stdout.strip()
        try:
            data = json.loads(out.splitlines()[-1] if out else "")
        except (json.JSONDecodeError, IndexError):
            msg = (p.stderr or out or f"exit code {p.returncode}").strip()[-600:]
            raise BackendError(f"Claude Code failed: {msg}", fatal=_is_auth_problem(msg), refused=_is_refusal(msg))
        if data.get("is_error") or p.returncode != 0:
            msg = str(data.get("result") or data.get("subtype") or p.stderr)[-600:]
            raise BackendError(f"Claude Code failed: {msg}", fatal=_is_auth_problem(msg), refused=_is_refusal(msg))
        if not self.model and data.get("modelUsage"):
            used = max(data["modelUsage"], key=lambda k: data["modelUsage"][k].get("outputTokens", 0))
            self.label = f"{used} (Claude Code)"
        return data.get("result", "")


class CodexCLI(_CLI):
    """``codex exec`` in a read-only sandbox, in an empty folder, keeping no session."""
    kind = "codex-cli"

    def __init__(self, model: str | None = None, exe: str = "codex", timeout: int = 600):
        self.exe, self.model, self.timeout = exe, model, timeout
        self.label = f"Codex CLI ({model or 'its default model'})"

    def command(self, workdir: str, outfile: str) -> list[str]:
        cmd = [self.exe, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
               "--color", "never", "-C", workdir, "-o", outfile]
        if self.model:
            cmd += ["-m", self.model]
        return cmd + ["-"]

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        # codex exec has no system-prompt flag: the instructions go first in the prompt
        prompt = (f"<instructions>\n{system}\n\nThis is a writing task: do not run commands, read files or "
                  f"browse. Reply with the requested JSON only.\n</instructions>\n\n{user}")
        with tempfile.TemporaryDirectory(prefix="greenprint-") as tmp:
            out = Path(tmp) / "last.txt"
            p = self._run(self.command(tmp, str(out)), prompt, tmp)
            text = out.read_text(encoding="utf-8") if out.exists() else ""
        if p.returncode != 0 or not text.strip():
            msg = (p.stderr or p.stdout or f"exit code {p.returncode}").strip()[-600:]
            raise BackendError(f"Codex CLI failed: {msg}", fatal=_is_auth_problem(msg), refused=_is_refusal(msg))
        return text


# ------------------------------------------------------------ by hand
class Pending(Exception):
    """The answer to a prompt is not in the answers folder yet."""


class FolderBackend:
    """Answers come from files, for working without a model or with a model used by hand.

    Each prompt is written to ``<folder>/prompts/<key>.md`` (system message first); its answer is
    read from ``<folder>/answers/<key>.json`` (or ``.txt``). A missing answer raises ``Pending``,
    after the prompt is written, so a run can collect every missing prompt and stop."""

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.waiting: list[str] = []

    def complete(self, system: str, user: str, max_tokens: int | None = None, key: str | None = None) -> str:
        import hashlib
        key = key or hashlib.sha256((system + "\0" + user).encode()).hexdigest()[:16]
        # The prompt is written whether or not an answer exists, so that what is on disk is always
        # what is being asked now. Earlier runs change what later passes ask for -- a term used in
        # the story joins the glossary batch, say -- and a stale prompt makes an answer that no
        # longer fits look inexplicable.
        p = self.folder / "prompts" / (key + ".md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"<!-- system -->\n{system}\n\n<!-- prompt -->\n{user}\n", encoding="utf-8")
        for ext in (".json", ".txt"):
            ans = self.folder / "answers" / (key + ext)
            if ans.exists():
                return ans.read_text(encoding="utf-8")
        self.waiting.append(key)
        raise Pending(key)


# ------------------------------------------------------------- selection
@dataclass
class Choice:
    kind: str
    reason: str
    checked: list[str] = field(default_factory=list)


ORDER = {
    "auto": ["claude-api", "openai-api", "claude-cli", "codex-cli"],
    "claude": ["claude-api", "claude-cli"],
    "codex": ["openai-api", "codex-cli"],
}


def availability(kind: str, env=None, which=shutil.which, exes=None, importable=None) -> tuple[bool, str]:
    """Can this backend be used here? Returns (ok, explanation)."""
    env = os.environ if env is None else env
    exes = exes or {}
    if importable is None:
        def importable(mod):
            try:
                __import__(mod)
                return True
            except ImportError:
                return False
    if kind == "claude-api":
        if not env.get("ANTHROPIC_API_KEY"):
            return False, "ANTHROPIC_API_KEY is not set"
        if not importable("anthropic"):
            return False, "ANTHROPIC_API_KEY is set but the 'anthropic' package is missing (pip install anthropic)"
        return True, "ANTHROPIC_API_KEY is set"
    if kind == "openai-api":
        if not env.get("OPENAI_API_KEY"):
            return False, "OPENAI_API_KEY is not set"
        if not importable("openai"):
            return False, "OPENAI_API_KEY is set but the 'openai' package is missing (pip install openai)"
        return True, "OPENAI_API_KEY is set"
    exe = exes.get(kind) or ("claude" if kind == "claude-cli" else "codex")
    path = which(exe)
    return (True, f"'{exe}' found at {path}") if path else (False, f"'{exe}' is not on PATH")


def choose(provider: str = "auto", via: str = "auto", **kw) -> Choice:
    if provider not in ORDER:
        raise BackendError(f"provider must be auto, claude or codex, not {provider!r}", fatal=True)
    if via not in ("auto", "api", "cli"):
        raise BackendError(f"via must be auto, api or cli, not {via!r}", fatal=True)
    kinds = [k for k in ORDER[provider] if via == "auto" or k.endswith("-" + via)]
    checked = []
    for k in kinds:
        ok, why = availability(k, **kw)
        checked.append(f"{NAMES[k]}: {why}")
        if ok:
            return Choice(k, why, checked)
    raise BackendError("No way to call a model was found. Checked:\n  - " + "\n  - ".join(checked) +
                       "\nSet ANTHROPIC_API_KEY or OPENAI_API_KEY, or install and sign in to Claude Code "
                       "(`claude`) or the Codex CLI (`codex login`).", fatal=True)


NAMES = {"claude-api": "Claude API", "openai-api": "OpenAI API", "claude-cli": "Claude Code CLI",
         "codex-cli": "Codex CLI"}


def make_backend(kind: str, model: str | None = None, exes=None, timeout: int = 600):
    exes = exes or {}
    if kind == "claude-api":
        return ClaudeAPI(model)
    if kind == "openai-api":
        return OpenAIAPI(model)
    if kind == "claude-cli":
        return ClaudeCLI(model, exe=exes.get(kind) or "claude", timeout=timeout)
    if kind == "codex-cli":
        return CodexCLI(model, exe=exes.get(kind) or "codex", timeout=timeout)
    raise BackendError(f"unknown backend {kind}", fatal=True)
