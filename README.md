# Nemotron Code Agent

A small command-line coding assistant for **local projects**, powered by NVIDIA's OpenAI-compatible
API (default model: `nvidia/nemotron-3-ultra-550b-a55b`).

It can explore a project, search code, propose file edits, and run a short allowlist of test
commands. **Every edit and every command needs your explicit approval.**

## Features

- Reads and searches source files inside one selected project folder
- Shows the full diff before any file is written; keeps a backup of the original in `.agent_backups/`
- Preserves a file's existing line endings (CRLF/LF) and writes atomically
- Runs only allowlisted test/build commands, without a shell, after you approve the exact command
- Keeps secrets away from the model: `.env`, private keys, certificates and dependency/build folders are excluded
- Works on Windows, macOS and Linux (Python 3.11+)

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

You can also run it as a module: `python -m nemotron_agent /path/to/project`.

## Commands inside the chat

| Command  | What it does                                       |
|----------|----------------------------------------------------|
| `/tree`  | Show the filtered project file list                |
| `/clear` | Reset the conversation (project context is kept)   |
| `/help`  | Show the command list                              |
| `/exit`  | Quit                                               |

## Example requests

- "Explain the architecture of this project."
- "Find where Telegram messages are handled."
- "Add input validation to the configuration loader."
- "Review this function and suggest a safer implementation."

## Configuration

Set in `.env` or the environment:

| Variable          | Default                                  |
|-------------------|------------------------------------------|
| `NVIDIA_API_KEY`  | *(required)*                             |
| `NVIDIA_MODEL`    | `nvidia/nemotron-3-ultra-550b-a55b`      |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1`    |

`--model` on the command line overrides `NVIDIA_MODEL` for one run. Limits such as file size and
tool rounds live in `nemotron_agent/config.py`.

## Safety model

- File access is limited to the selected project folder; `..`, absolute paths and symlinks pointing outside are rejected.
- Sensitive files (`.env*`, `*.pem`, `*.key`, SSH keys, `.npmrc`, …) and folders such as `.git`, `node_modules`, `.venv`, `build`, `dist` are never read, searched or written.
- Test commands must match a fixed allowlist (`pytest`, `python -m pytest`, `npm test`, `npm run build`, `npx vitest`, `cargo test`, `go test ./...`, `dotnet test`). They run **without a shell**; `;`, `&&`, `|`, redirects, quotes and paths outside the project are rejected. `NVIDIA_API_KEY` is removed from the command's environment.
- The agent never pushes, deploys, publishes or accesses remote repositories.

### What you should still know

- **File contents you let the agent read are sent to the NVIDIA API.** Do not point it at code you are not allowed to share.
- Running tests executes code from the project (that is what tests are). Read the command before approving it.
- LLMs make mistakes. Review every diff.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

CI runs the same checks on Windows and Linux (see `.github/workflows/ci.yml`).

## Project layout

```
nemotron_agent/
  cli.py       interactive loop, tool-call handling
  tools.py     tool schemas, approval prompts, command allowlist
  project.py   listing, reading, searching
  safety.py    path rules (ignored / sensitive / outside-project)
  config.py    settings and limits
tests/
```

## License

MIT, see [LICENSE](LICENSE).
