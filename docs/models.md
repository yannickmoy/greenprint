# Choosing the model

greenprint works with four backends. By default (`provider = "auto"`, `via = "auto"`) it takes the first available:

| | Backend | Used when | Model (configurable) |
|---|---|---|---|
| 1 | Claude API | `ANTHROPIC_API_KEY` is set | `claude-sonnet-5-5` |
| 2 | OpenAI API | `OPENAI_API_KEY` is set | `gpt-6.3-astra` |
| 3 | Claude Code CLI | `claude` is on your PATH | Claude Code's default |
| 4 | Codex CLI | `codex` is on your PATH | Codex's default |

Any API key beats any CLI, and Claude is tried before Codex. To narrow it:

```sh
greenprint explain --provider codex               # Codex only
greenprint explain --provider claude --via cli    # force Claude Code even with a key set
greenprint explain --via api --model claude-opus-5-5
```

The same settings live in `greenprint.toml` as `provider`, `via`, and per-backend models under `[models]`.

## Using the CLIs

With no API key, greenprint calls the tool you already use and are signed in to. It is a plain question and answer: the prompt goes in on stdin, the run happens in an empty temporary folder, no session is kept.

- Claude Code: `claude -p --output-format json --system-prompt … --tools "" --no-session-persistence` — all tools off.
- Codex: `codex exec - --sandbox read-only --ephemeral --skip-git-repo-check -o …`

CLI calls count against your Claude or ChatGPT plan. They're slower than API calls, so greenprint runs 2 in parallel instead of 4 — change with `--workers`. If a CLI isn't signed in, greenprint stops at the first call with the CLI's own message. Progress is saved; sign in and run the same command again.

## How many calls

About two per result, plus one per chapter, a story call and a few glossary calls. A 45-result blueprint takes around 100 calls; PFR's 219 results take around 470. Re-runs are incremental — only results whose blueprint text changed are redone.

`greenprint explain --dry-run prompts/` writes the prompts to a folder instead of calling anything, so you can read exactly what would be sent.

## Failures

Temporary errors — overloaded servers, dropped connections — are retried with a growing wait. Sign-in errors, unknown models and missing tools stop the run straight away.

## When a provider declines a request

Safety filters sometimes mistake mathematics about primes or L-functions for something else, such as an attack on cryptography. Two things limit the damage.

**Every prompt says what the work is.** Mathematical exposition of a published proof, by someone doing research in mathematics, with no software exploitation, security or cryptographic attack, and no computation on real data. Change it with `purpose = "..."` under `[explain]`, or set an empty string to remove it.

That text is an accurate description of the task, which can help a model understand the request. It does not switch off a provider's filter, and it should not be used to describe anything other than what you are actually doing.

**A declined request is skipped, not fatal.** greenprint retries once — these filters are inconsistent — then leaves that item out, carries on, and lists what was skipped. Running again retries only what's missing.

If something is declined every time: try another model (`--model claude-sonnet-5-5`), or write that item yourself by editing the explanations file or using `--answers`. If a refusal looks wrong, Claude Code and claude.ai both take feedback on it.
