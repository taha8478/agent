# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.3.0]

### Added
- `edit_file` tool: replace a unique piece of text instead of rewriting the whole file.
- `read_file` accepts `start_line` / `end_line` and returns numbered lines, so large files can be read in pieces.
- `search_code` supports regular expressions, case sensitivity, context lines and a path filter.
- Streaming replies (disable with `--no-stream`).
- Token-based context budget: old tool outputs are compacted, then old turns are dropped.
- `/undo` reverts the last change made by the agent; `/context` shows the estimated conversation size.
- Colored diffs and an input line with history (`rich`, `prompt_toolkit`).
- Friendly API error messages; automatic retries with backoff for rate limits and timeouts.
- Session transcripts (`~/.nemotron-agent/transcripts/`, secrets masked); `--no-transcript` turns them off.
- Per-project settings in `.nemotron.toml`: instructions, model, extra ignores, extra test commands, sandbox.
- The project's `.gitignore` is respected.
- Likely secrets inside file contents and command output are masked before reaching the model (`--no-redact` disables).
- `--sandbox docker` runs approved test commands in a locked-down container.
- Tests with 90%+ coverage, mypy, ruff format, pre-commit, and CI on Windows and Linux.

### Changed
- File and search tools take a `Rules` object; the package layout was split into focused modules.
- `write_file` is now meant for new or tiny files; the agent prefers `edit_file`.

## [0.2.0]

### Fixed
- Command injection through `run_tests` (commands now run without a shell and are validated token by token).
- `NVIDIA_MODEL` from `.env` was ignored.
- Silent CRLF to LF conversion when editing files on Windows.
- Diff shown to the user was truncated while the approval covered the full change.
- Projects located under a folder named `build` or `dist` were treated as fully ignored.
- `/clear` lost the project context; failed API calls corrupted the history.

### Changed
- Package renamed from `agent` to `nemotron_agent`.
