"""Tools the model can call. Edits and commands always need interactive approval."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import ui
from .commands import parse_test_command, run_command
from .editing import Editor
from .project import read_project_file, scan_project, search_project
from .projectconfig import ProjectConfig, load_project_config
from .redact import redact
from .safety import Rules


@dataclass
class ToolContext:
    """Everything the tools need for one project and one session."""

    rules: Rules
    config: ProjectConfig
    editor: Editor
    sandbox: str = "none"  # "none" or "docker"
    sandbox_image: str | None = None
    redact: bool = True

    @property
    def root(self) -> Path:
        return self.rules.root

    @classmethod
    def create(
        cls,
        root: Path,
        *,
        sandbox: str = "none",
        sandbox_image: str | None = None,
        redact: bool = True,
    ) -> ToolContext:
        config = load_project_config(root.resolve())
        rules = Rules(
            root,
            ignore_dirs=config.ignore_dirs,
            ignore_globs=config.ignore_globs,
            sensitive_names=config.sensitive_names,
            respect_gitignore=config.respect_gitignore,
        )
        return cls(rules, config, Editor(rules), sandbox, sandbox_image or config.sandbox_image, redact)


def tool_specs() -> list[dict[str, Any]]:
    def spec(name: str, description: str, properties: dict, required: list[str]) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": properties, "required": required},
            },
        }

    text = {"type": "string"}
    integer = {"type": "integer"}
    boolean = {"type": "boolean"}
    return [
        spec(
            "list_project_files",
            "List source files in the selected project. Ignored, sensitive and dependency "
            "files are excluded.",
            {},
            [],
        ),
        spec(
            "read_file",
            "Read a UTF-8 text file by path relative to the project root. Output has line "
            "numbers ('  12<TAB>code'); never include that prefix in edit_file. Large files "
            "must be read in pieces with start_line and end_line (1-based, inclusive).",
            {"path": text, "start_line": integer, "end_line": integer},
            ["path"],
        ),
        spec(
            "search_code",
            "Search source files. Literal and case-insensitive by default. Set regex=true for "
            "a regular expression, context_lines (0-5) for surrounding lines, and path to "
            "limit the search to a file or folder.",
            {
                "query": text,
                "regex": boolean,
                "case_sensitive": boolean,
                "context_lines": integer,
                "path": text,
            },
            ["query"],
        ),
        spec(
            "edit_file",
            "Preferred way to change an existing file: replace old_str with new_str. old_str "
            "must match the file exactly (whitespace included) and be unique, unless "
            "replace_all is true. The user sees a diff and must approve.",
            {"path": text, "old_str": text, "new_str": text, "replace_all": boolean},
            ["path", "old_str", "new_str"],
        ),
        spec(
            "write_file",
            "Create a new file, or completely replace a small one. For changes to existing "
            "files use edit_file. The user sees a diff and must approve.",
            {"path": text, "content": text},
            ["path", "content"],
        ),
        spec(
            "run_tests",
            "Run a test/build command from the safe allowlist (pytest, npm test, cargo test, "
            "go test ./..., dotnet test, plus any the project allows). User approval is "
            "required. Not for arbitrary shell commands.",
            {"command": text},
            ["command"],
        ),
    ]


def _require_str(args: dict, key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Missing or invalid argument: {key!r} must be a string.")
    return value


def _opt_int(args: dict, key: str) -> int | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Argument {key!r} must be an integer.")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Argument {key!r} must be an integer.") from None


def _opt_bool(args: dict, key: str) -> bool:
    value = args.get(key, False)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return bool(value)


def _mask(ctx: ToolContext, text: str) -> str:
    """Hide likely secrets before text goes back to the model."""
    if not ctx.redact:
        return text
    masked, count = redact(text)
    if count:
        ui.warn(f"  (masked {count} possible secret value(s) before sending to the model)")
        masked += f"\n[note: {count} possible secret value(s) were masked]"
    return masked


def _run_tests(args: dict, ctx: ToolContext) -> str:
    command = _require_str(args, "command")
    try:
        argv = parse_test_command(command, ctx.config.extra_test_commands)
    except ValueError as exc:
        return f"Rejected: {exc}"

    where = (
        f"in Docker image '{ctx.sandbox_image}' (network: {ctx.config.sandbox_network})"
        if ctx.sandbox == "docker"
        else "on this computer (no sandbox)"
    )
    print(f"\nRequested test command: {command.strip()}\nIt would run {where}.")
    print("Note: this executes code from the project.")
    if not ui.confirm("Run this command? [y/N]: "):
        return "User declined command execution."
    report = run_command(
        argv,
        ctx.root,
        sandbox=ctx.sandbox,
        image=ctx.sandbox_image,
        network=ctx.config.sandbox_network,
    )
    return _mask(ctx, report)


def execute_tool(name: str, args: dict, ctx: ToolContext) -> str:
    if name == "list_project_files":
        return scan_project(ctx.rules)
    if name == "read_file":
        text = read_project_file(
            ctx.rules, _require_str(args, "path"), _opt_int(args, "start_line"), _opt_int(args, "end_line")
        )
        return _mask(ctx, text)
    if name == "search_code":
        path = args.get("path")
        text = search_project(
            ctx.rules,
            _require_str(args, "query"),
            regex=_opt_bool(args, "regex"),
            case_sensitive=_opt_bool(args, "case_sensitive"),
            context_lines=_opt_int(args, "context_lines") or 0,
            path=path if isinstance(path, str) and path else None,
        )
        return _mask(ctx, text)
    if name == "edit_file":
        return ctx.editor.edit(
            _require_str(args, "path"),
            _require_str(args, "old_str"),
            _require_str(args, "new_str"),
            _opt_bool(args, "replace_all"),
        )
    if name == "write_file":
        return ctx.editor.write(_require_str(args, "path"), _require_str(args, "content"))
    if name == "run_tests":
        return _run_tests(args, ctx)
    return "Unknown tool."
