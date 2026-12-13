# Nemotron Code Agent

A command-line coding assistant for **local projects**, powered by NVIDIA's OpenAI-compatible API
(default model: `nvidia/nemotron-3-ultra-550b-a55b`).

It explores a project, searches code, proposes precise edits and runs allowlisted test commands.
**Every edit and every command needs your explicit approval.**

![Demo: the agent reads a file, proposes a diff and applies it after approval](docs/demo.gif)

*The demo above is a real run of the program, driven by a scripted stand-in for the model so it is reproducible.*

## Features

- **Precise edits**: `edit_file` replaces a unique snippet; you see a colored diff and approve it. `/undo` reverts the last change.
- **Handles big files**: line-numbered, ranged reads and regex search with context lines.
- **Streaming replies** and a token-aware context budget (old tool output is compacted, old turns dropped).
- **Safe by default**: path rules, `.gitignore` support, secret masking, a command allowlist without a shell, optional Docker sandbox.
- **Per-project settings** in `.nemotron.toml` (instructions, extra ignores, extra test commands).
- **Debuggable**: JSONL session transcripts (secrets masked), friendly API errors, automatic retries.
- Works on Windows, macOS and Linux (Python 3.11+).

## Quick start

### Windows

1. Run `setup.bat`
2. Open `.env` and set `NVIDIA_API_KEY` (get a key at <https://build.nvidia.com>)
3. Run `run_agent.bat "C:\path\to\your\project"`

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env        # then edit .env and add your key
nemotron-agent /path/to/your/project
```

Also available as `python -m nemotron_agent /path/to/project`.

## Commands inside the chat

| Command    | What it does                                            |
|------------|---------------------------------------------------------|
| `/tree`    | Show the filtered project file list                     |
| `/undo`    | Revert the last file change made by the agent (asks)    |
| `/context` | Show the estimated size of the conversation             |
| `/clear`   | Reset the conversation (project context is kept)        |
| `/help`    | Show the command list                                   |
| `/exit`    | Quit                                                    |

## Command-line options

| Option                    | Meaning                                                              |
|---------------------------|----------------------------------------------------------------------|
| `--model ID`              | Model to use (overrides `.nemotron.toml` and `NVIDIA_MODEL`)         |
| `--no-stream`             | Wait for complete replies instead of streaming                       |
| `--no-redact`             | Do **not** mask likely secrets in file contents                      |
| `--no-transcript`         | Do not save a session transcript                                     |
| `--sandbox docker`        | Run approved test commands in a Docker container                     |
| `--sandbox-image IMAGE`   | Image for the sandbox (must contain your test tools and dependencies)|

## Tools available to the model

| Tool                 | Purpose                                                                    |
|----------------------|----------------------------------------------------------------------------|
| `list_project_files` | Filtered file listing                                                      |
| `read_file`          | Numbered lines; `start_line` / `end_line` for large files                  |
| `search_code`        | Literal or regex search, case option, context lines, path filter           |
| `edit_file`          | Replace a unique snippet (needs approval)                                  |
| `write_file`         | Create a new file or replace a small one (needs approval)                  |
| `run_tests`          | Run an allowlisted test/build command (needs approval)                     |

## Configuration

Environment variables / `.env`:

| Variable                      | Default                                  |
|-------------------------------|------------------------------------------|
| `NVIDIA_API_KEY`              | *(required)*                             |
| `NVIDIA_MODEL`                | `nvidia/nemotron-3-ultra-550b-a55b`      |
| `NVIDIA_BASE_URL`             | `https://integrate.api.nvidia.com/v1`    |
| `NEMOTRON_MAX_CONTEXT_TOKENS` | `100000` (estimated tokens kept in the conversation) |
| `NEMOTRON_AGENT_HOME`         | `~/.nemotron-agent` (transcripts, input history) |

### Per-project settings: `.nemotron.toml`

Put this file in the root of the project the agent works on (see [`.nemotron.toml.example`](.nemotron.toml.example)):

```toml
[agent]
instructions = "Use type hints. Run the tests after every change."
ignore_dirs = ["vendor"]
ignore_globs = ["*.min.js"]
extra_test_commands = ["make test"]   # exact commands, in addition to the built-in allowlist
sandbox_image = "my-project-test:latest"
```

The agent can read this file but can never modify it.

## Safety model

- **Approval for everything that changes something.** Edits show the full diff; commands show the exact command and where they run.
- **Project boundary.** `..`, absolute paths and symlinks pointing outside the project are rejected.
- **Hidden files.** `.env*`, keys, certificates, `.git`, `node_modules`, `.venv`, build output and everything in your `.gitignore` (plus `.nemotron.toml` settings) are never listed, read, searched or written.
- **Secret masking.** Tokens and keys found inside file contents or command output (AWS, GitHub, Slack, OpenAI/Anthropic/NVIDIA-style keys, Telegram bot tokens, JWTs, private keys, `password = "..."` style assignments) are replaced with `[REDACTED:...]` before being sent to the API, and masked placeholders can never be written back into files. This is pattern based and best effort.
- **Command allowlist, no shell.** Only `pytest`, `python -m pytest`, `npm test`, `npm run build`, `npx vitest`, `cargo test`, `go test ./...`, `dotnet test` (and commands you list in `.nemotron.toml`). Shell characters, quotes and paths outside the project are rejected. `NVIDIA_API_KEY` is removed from the command's environment.
- **Optional Docker sandbox** (`--sandbox docker`): no network by default, all capabilities dropped, memory/CPU/process limits, project mounted at `/work`. The image must already contain your dependencies. Note the project folder is mounted read-write, so tests can still change files inside it.
- The agent never pushes, deploys, publishes or touches remote repositories.

### What you should still know

- **File contents the agent reads are sent to the NVIDIA API.** Do not point it at code you are not allowed to share.
- Running tests executes project code. Use `--sandbox docker` for projects you do not trust.
- Files in a project can contain text that tries to steer the model (prompt injection). The approval prompts are your protection: read every diff and command.
- LLMs make mistakes. Review every change.

## Session transcripts

Each session is logged as JSONL in `~/.nemotron-agent/transcripts/` (outside your project, secrets masked, long values truncated). Handy for debugging and bug reports; disable with `--no-transcript`.

## Development

```bash
pip install -e ".[dev]"
pre-commit install
ruff check . && ruff format --check . && mypy && pytest
```

CI runs the same checks on Windows and Linux (Python 3.11-3.13) and verifies the package builds.
See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [CHANGELOG.md](CHANGELOG.md).

```
nemotron_agent/
  cli.py          interactive loop and slash commands
  llm.py          streaming, tool-call assembly, error messages
  tools.py        tool schemas and dispatch (ToolContext)
  editing.py      approved edits, backups, undo
  commands.py     test-command allowlist, local and Docker execution
  project.py      listing, ranged reading, search
  safety.py       path rules (ignored / sensitive / protected)
  redact.py       secret masking
  context.py      token budget and history trimming
  projectconfig.py  .nemotron.toml
  transcript.py   session logs
  ui.py           colored diffs, input line, prompts
  config.py       settings and limits
tests/
```

## License

MIT, see [LICENSE](LICENSE).
