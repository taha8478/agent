"""Terminal UI helpers: colored diffs, input with history, approval prompts."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

console = Console(highlight=False)
_session: Any = None


def print_diff(diff_text: str) -> None:
    """Print a unified diff with colors (plain text when output is not a terminal)."""
    console.print(Text("=" * 72, style="dim"))
    console.print(Text("PROPOSED FILE CHANGE", style="bold"))
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---")):
            style = "bold"
        elif line.startswith("@@"):
            style = "cyan"
        elif line.startswith("+"):
            style = "green"
        elif line.startswith("-"):
            style = "red"
        else:
            style = ""
        console.print(Text(line, style=style))
    console.print(Text("=" * 72, style="dim"))


def info(message: str) -> None:
    console.print(Text(message, style="dim"))


def warn(message: str) -> None:
    console.print(Text(message, style="yellow"))


def error(message: str) -> None:
    console.print(Text(message, style="bold red"))


def confirm(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def read_line(prompt: str, history_file: Path | None = None) -> str:
    """Read one line. Uses prompt_toolkit (history, line editing) on a real terminal."""
    global _session
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            if _session is None:
                from prompt_toolkit import PromptSession
                from prompt_toolkit.history import FileHistory, InMemoryHistory

                if history_file is not None:
                    history_file.parent.mkdir(parents=True, exist_ok=True)
                _session = PromptSession(
                    history=FileHistory(str(history_file)) if history_file else InMemoryHistory()
                )
            return _session.prompt(prompt)
        except ImportError:
            pass
    return input(prompt)
