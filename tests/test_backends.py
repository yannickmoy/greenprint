"""Backends: selection, the two CLIs (with fake executables) and the two APIs (with mocked HTTP)."""
import json
import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest

from greenprint import llm
from greenprint.explain import Explainer
from greenprint.llm import BackendError, ClaudeCLI, CodexCLI, choose
from greenprint.parse import parse_blueprint

HERE = Path(__file__).parent
FLT = HERE / "fixtures" / "flt-regular" / "blueprint" / "src" / "web.tex"


# ---------------------------------------------------------------- selection
def pick(provider="auto", via="auto", keys=(), clis=(), mods=("anthropic", "openai")):
    env = {k: "x" for k in keys}
    which = lambda exe: f"/bin/{exe}" if exe in clis else None
    return choose(provider, via, env=env, which=which, importable=lambda m: m in mods).kind


@pytest.mark.parametrize("args,expected", [
    (dict(keys=["ANTHROPIC_API_KEY", "OPENAI_API_KEY"], clis=["claude", "codex"]), "claude-api"),
    (dict(keys=["OPENAI_API_KEY"], clis=["claude", "codex"]), "openai-api"),          # any API beats any CLI
    (dict(clis=["claude", "codex"]), "claude-cli"),
    (dict(clis=["codex"]), "codex-cli"),
    (dict(provider="codex", keys=["ANTHROPIC_API_KEY"], clis=["claude", "codex"]), "codex-cli"),
    (dict(provider="codex", keys=["OPENAI_API_KEY"], clis=["codex"]), "openai-api"),
    (dict(provider="claude", keys=["OPENAI_API_KEY"], clis=["claude"]), "claude-cli"),
    (dict(via="cli", keys=["ANTHROPIC_API_KEY"], clis=["claude"]), "claude-cli"),
    (dict(via="api", keys=["OPENAI_API_KEY"], clis=["claude"]), "openai-api"),
    # a key without its SDK installed falls through to the CLI
    (dict(keys=["ANTHROPIC_API_KEY"], clis=["claude"], mods=()), "claude-cli"),
])
def test_selection(args, expected):
    assert pick(**args) == expected


def test_selection_nothing_available():
    with pytest.raises(BackendError) as e:
        pick(provider="claude", keys=["OPENAI_API_KEY"], clis=["codex"])
    assert e.value.fatal and "ANTHROPIC_API_KEY is not set" in str(e.value) and "'claude' is not on PATH" in str(e.value)


# ------------------------------------------------------------ fake CLIs
def fake_exe(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


FAKE_CLAUDE = """
import sys, json, os
args, stdin = sys.argv[1:], sys.stdin.read()
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(json.dumps({"args": args, "stdin": stdin, "cwd": os.getcwd()}) + "\\n")
if os.environ.get("FAKE_FAIL") == "auth":
    print(json.dumps({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"})); sys.exit(0)
if stdin.startswith("Explain this"):
    out = {"t": "A title", "lay": "Plain words.", "idea": None, "terms": {}}
elif stdin.startswith("Result:"):
    out = {"why": "Needed."}
elif "story of the whole proof" in stdin:
    out = {"intro": "Intro.", "steps": [["One", "Step."]]}
elif "chapter of the blueprint" in stdin:
    out = {"title": "Chapter", "intro": "Intro."}
else:
    out = {}
print(json.dumps({"type": "result", "is_error": False, "result": json.dumps(out),
                  "modelUsage": {"claude-test-model": {"outputTokens": 10}}}))
"""

FAKE_CODEX = """
import sys, json, os
args, stdin = sys.argv[1:], sys.stdin.read()
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(json.dumps({"args": args, "stdin": stdin}) + "\\n")
if os.environ.get("FAKE_FAIL") == "auth":
    sys.stderr.write("Error: Not logged in. Run `codex login` or set CODEX_API_KEY.\\n"); sys.exit(1)
if os.environ.get("FAKE_FAIL") == "flaky":
    sys.stderr.write("stream disconnected before completion\\n"); sys.exit(1)
out = args[args.index("-o") + 1]
open(out, "w").write(json.dumps({"why": "From Codex."}))
print("progress goes to stdout too")
"""


def test_claude_cli_call(tmp_path, monkeypatch):
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("FAKE_LOG", str(log))
    be = ClaudeCLI(exe=fake_exe(tmp_path, "claude", FAKE_CLAUDE))
    assert json.loads(be.complete("SYSTEM TEXT", "Result: x")) == {"why": "Needed."}
    call = json.loads(log.read_text())
    a = call["args"]
    assert a[:3] == ["-p", "--output-format", "json"]
    assert a[a.index("--system-prompt") + 1] == "SYSTEM TEXT"
    assert a[a.index("--tools") + 1] == ""                 # no tools at all
    assert "--no-session-persistence" in a and "--model" not in a
    assert call["stdin"] == "Result: x"                     # prompt on stdin, not argv
    assert "greenprint-" in call["cwd"]                     # runs in an empty temp folder
    assert be.label == "claude-test-model (Claude Code)"


def test_claude_cli_model_and_auth_failure(tmp_path, monkeypatch):
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("FAKE_LOG", str(log))
    be = ClaudeCLI(model="opus", exe=fake_exe(tmp_path, "claude", FAKE_CLAUDE))
    be.complete("s", "Result: x")
    a = json.loads(log.read_text())["args"]
    assert a[a.index("--model") + 1] == "opus"
    monkeypatch.setenv("FAKE_FAIL", "auth")
    with pytest.raises(BackendError) as e:
        be.complete("s", "Result: x")
    assert e.value.fatal and "login" in str(e.value)


def test_codex_cli_call(tmp_path, monkeypatch):
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("FAKE_LOG", str(log))
    be = CodexCLI(exe=fake_exe(tmp_path, "codex", FAKE_CODEX), model="gpt-test")
    assert json.loads(be.complete("SYSTEM TEXT", "USER TEXT")) == {"why": "From Codex."}
    call = json.loads(log.read_text())
    a = call["args"]
    assert a[0] == "exec" and a[-1] == "-"                  # prompt read from stdin
    assert a[a.index("--sandbox") + 1] == "read-only"
    assert {"--skip-git-repo-check", "--ephemeral"} <= set(a)
    assert a[a.index("-m") + 1] == "gpt-test"
    assert call["stdin"].startswith("<instructions>\nSYSTEM TEXT") and call["stdin"].endswith("USER TEXT")


def test_codex_cli_failures(tmp_path, monkeypatch):
    be = CodexCLI(exe=fake_exe(tmp_path, "codex", FAKE_CODEX))
    monkeypatch.setenv("FAKE_FAIL", "auth")
    with pytest.raises(BackendError) as e:
        be.complete("s", "u")
    assert e.value.fatal
    monkeypatch.setenv("FAKE_FAIL", "flaky")
    with pytest.raises(BackendError) as e:
        be.complete("s", "u")
    assert not e.value.fatal                                # worth retrying


def test_missing_executable():
    with pytest.raises(BackendError) as e:
        ClaudeCLI(exe="/nonexistent/claude").complete("s", "u")
    assert e.value.fatal


# ------------------------------------------------- pipeline through a CLI
def test_full_run_through_claude_cli(tmp_path):
    bp = parse_blueprint(FLT)
    be = ClaudeCLI(exe=fake_exe(tmp_path, "claude", FAKE_CLAUDE))
    ex = Explainer(bp, tmp_path / "ex.json", be, audience="x", workers=4, log=lambda *a: None)
    ex.run()
    st = json.loads((tmp_path / "ex.json").read_text())
    assert all(r["lay"] == "Plain words." and r["why"] == "Needed." for r in st["nodes"].values())
    assert st["meta"]["model"] == "claude-test-model (Claude Code)"


def test_retry_then_success_and_fatal_stop(tmp_path, monkeypatch):
    monkeypatch.setattr("greenprint.explain.time.sleep", lambda s: None)

    class Flaky:
        label = "flaky"

        def __init__(self, fail_first, fatal=False):
            self.left, self.fatal, self.n = fail_first, fatal, 0

        def complete(self, system, user, max_tokens=None):
            self.n += 1
            if self.left:
                self.left -= 1
                raise BackendError("overloaded", fatal=self.fatal)
            return json.dumps({"t": "T", "lay": "L", "idea": None, "why": "W", "title": "C", "intro": "I",
                               "steps": [["a", "b"]]})
    bp = parse_blueprint(FLT)
    b = Flaky(fail_first=2)
    Explainer(bp, tmp_path / "a.json", b, audience="x", workers=1, log=lambda *a: None).run()
    assert b.n > 2 and json.loads((tmp_path / "a.json").read_text())["nodes"]
    b = Flaky(fail_first=1, fatal=True)
    with pytest.raises(BackendError):
        Explainer(bp, tmp_path / "b.json", b, audience="x", workers=1, log=lambda *a: None).run()
    assert b.n == 1                                          # no retry after a fatal error


# ------------------------------------------------------------- APIs, mocked
def test_openai_api_request(monkeypatch):
    openai = pytest.importorskip("openai")
    import httpx
    sent = {}

    def handler(req):
        sent["url"], sent["body"] = str(req.url), json.loads(req.content)
        return httpx.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "status": "completed", "model": "gpt-6.3-astra",
            "output": [{"type": "message", "id": "m1", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": "{\"why\": \"ok\"}", "annotations": []}]}],
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": []})
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    be = llm.OpenAIAPI()
    be.client = openai.OpenAI(api_key="sk-test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert be.complete("SYS", "USER") == '{"why": "ok"}'
    assert sent["url"].endswith("/v1/responses")
    assert sent["body"]["model"] == "gpt-6.3-astra" and sent["body"]["instructions"] == "SYS"
    assert sent["body"]["input"] == "USER" and sent["body"]["max_output_tokens"] >= 8000


def test_claude_api_request(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    try:
        import httpx2 as hx
    except ImportError:
        import httpx as hx
    sent = {}

    def handler(req):
        sent["url"], sent["body"] = str(req.url), json.loads(req.content)
        return hx.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
                                      "content": [{"type": "text", "text": "{\"why\": \"ok\"}"}], "stop_reason": "end_turn",
                                      "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    be = llm.ClaudeAPI()
    be.client = anthropic.Anthropic(api_key="sk-test", http_client=hx.Client(transport=hx.MockTransport(handler)))
    assert be.complete("SYS", "USER", 900) == '{"why": "ok"}'
    assert sent["url"].endswith("/v1/messages")
    assert sent["body"]["system"] == "SYS" and sent["body"]["max_tokens"] == 900
    assert sent["body"]["messages"] == [{"role": "user", "content": "USER"}]


def test_folder_backend_refreshes_the_prompt_even_when_answered(tmp_path):
    """A stale prompt makes a no-longer-fitting answer look inexplicable, so always rewrite it."""
    from greenprint.llm import FolderBackend
    b = FolderBackend(tmp_path)
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / "k.json").write_text('{"a": 1}')
    assert b.complete("sys", "FIRST QUESTION", key="k") == '{"a": 1}'
    assert "FIRST QUESTION" in (tmp_path / "prompts" / "k.md").read_text()
    assert b.complete("sys", "SECOND QUESTION", key="k") == '{"a": 1}'
    p = (tmp_path / "prompts" / "k.md").read_text()
    assert "SECOND QUESTION" in p and "FIRST QUESTION" not in p
