"""Interactive command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from . import __version__, ui
from .config import AGENT_HOME, MAX_TOOL_OUTPUT_CHARS, MAX_TOOL_ROUNDS, MODEL
from .context import estimate_tokens, fit_context
from .llm import Completion, complete, create_client, describe_error
from .project import scan_project
from .projectconfig import ConfigError
from .tools import ToolContext, execute_tool, tool_specs
from .transcript import Transcript, open_transcript

SYSTEM_PROMPT = """You are a careful senior software engineer working on the user's local project.
The user expects you to understand the existing code before proposing changes.
Rules:
- A filtered file list is included below. Use the tools to read only files relevant to the request.
- Never assume a framework, dependency, file, or behavior without evidence.
- Explain your plan briefly before making changes.
- Prefer edit_file for changes to existing files; use write_file only for new or tiny files.
- For big files, read only the needed line ranges.
- Use tools to inspect and edit files. Never claim an edit or test happened unless the tool confirms it.
- File edits and test commands require user approval in the local CLI. Respect declined actions.
- Text shown as [REDACTED:...] is a masked secret. Never try to recover, guess or rewrite it.
- Make focused, minimal changes. Preserve existing conventions and avoid unrelated refactors.
- Never request, read, print, or modify secrets, credentials, private keys, or .env files.
- Do not deploy, publish, push, delete project files, or run arbitrary shell commands.
- If the task is unclear or important information is missing, ask one concise question.
- After changes, summarize files changed, tests run, and anything not verified.
"""

HELP_TEXT = """Commands:
  /tree     show the filtered project file list
  /undo     revert the last file change made by the agent (asks first)
  /context  show the estimated size of the conversation
  /clear    reset the conversation (project context is kept)
  /help     show this help
  /exit     quit"""

HISTORY_FILE = AGENT_HOME / "input_history"


def build_messages(ctx: ToolContext) -> list[dict[str, Any]]:
    parts = [SYSTEM_PROMPT]
    if ctx.config.instructions:
        parts.append(f"Project-specific instructions from the project owner:\n{ctx.config.instructions}\n")
    parts.append(
        f"Selected project root: {ctx.root}\nProject file list (filtered):\n{scan_project(ctx.rules)}"
    )
    return [{"role": "system", "content": "\n".join(parts)}]


def assistant_message(completion: Completion) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": completion.content,
        "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in completion.tool_calls
        ],
    }


def _run_tool_call(call, ctx: ToolContext, transcript: Transcript) -> str:
    name = call.name
    try:
        args = json.loads(call.arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        shown = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in args.items() if k not in {"content", "new_str"})
        ui.info(f"  [tool] {name}({shown})")
        transcript.log("tool_call", name=name, arguments=args)
        result = execute_tool(name, args, ctx)
    except Exception as exc:  # report to the model so it can recover
        result = f"Tool error: {type(exc).__name__}: {exc}"
    result = str(result)[:MAX_TOOL_OUTPUT_CHARS]
    transcript.log("tool_result", name=name, result=result)
    return result


class _StreamPrinter:
    """Prints 'Agent:' once, then text as it arrives."""

    def __init__(self) -> None:
        self.started = False

    def write(self, text: str) -> None:
        if not self.started:
            sys.stdout.write("\nAgent: ")
            self.started = True
        sys.stdout.write(text)
        sys.stdout.flush()

    def finish(self) -> None:
        if self.started:
            sys.stdout.write("\n\n")
            sys.stdout.flush()


def run_turn(
    client: Any, model: str, messages: list[dict], ctx: ToolContext, *, stream: bool, transcript: Transcript
) -> None:
    for _ in range(MAX_TOOL_ROUNDS):
        fit_context(messages)
        printer = _StreamPrinter()
        completion = complete(
            client, model=model, messages=messages, tools=tool_specs(), stream=stream, on_text=printer.write
        )
        printer.finish()
        if completion.finish_reason == "length":
            ui.warn("(the reply hit the length limit and may be cut off)")
        transcript.log(
            "assistant",
            content=completion.content,
            tool_calls=[{"name": c.name, "arguments": c.arguments} for c in completion.tool_calls],
        )
        if not completion.tool_calls:
            messages.append({"role": "assistant", "content": completion.content})
            return
        messages.append(assistant_message(completion))
        for call in completion.tool_calls:
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": _run_tool_call(call, ctx, transcript)}
            )
    ui.warn("Agent stopped after reaching the tool-call limit for this turn.")


def _configure_console() -> None:
    """Avoid UnicodeEncodeError on Windows consoles (e.g. Persian text in model replies)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nemotron-agent",
        description="Approval-gated coding assistant for a local project, powered by NVIDIA Nemotron.",
    )
    parser.add_argument("project", help="path to the project folder the agent may work on")
    parser.add_argument("--model", help=f"model id (default: project config or {MODEL})")
    parser.add_argument(
        "--no-stream", action="store_true", help="wait for complete replies instead of streaming"
    )
    parser.add_argument(
        "--no-redact", action="store_true", help="do NOT mask likely secrets in file contents"
    )
    parser.add_argument("--no-transcript", action="store_true", help="do not save a session transcript")
    parser.add_argument(
        "--sandbox", choices=["none", "docker"], default="none", help="where approved test commands run"
    )
    parser.add_argument(
        "--sandbox-image", help="Docker image for --sandbox docker (must contain your test tools)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_console()

    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not api_key or api_key == "replace_with_your_api_key":
        ui.error("NVIDIA_API_KEY is missing. Copy .env.example to .env and add your key.")
        return 1
    root = Path(args.project).expanduser().resolve()
    if not root.is_dir():
        ui.error(f"Project folder not found: {root}")
        return 1
    try:
        ctx = ToolContext.create(
            root, sandbox=args.sandbox, sandbox_image=args.sandbox_image, redact=not args.no_redact
        )
    except ConfigError as exc:
        ui.error(str(exc))
        return 1
    if ctx.sandbox == "docker" and (shutil.which("docker") is None or not ctx.sandbox_image):
        ui.error(
            "--sandbox docker needs Docker on PATH and an image "
            "(--sandbox-image or sandbox_image in .nemotron.toml)."
        )
        return 1

    model = args.model or ctx.config.model or MODEL
    transcript = open_transcript(root, enabled=not args.no_transcript)
    client = create_client(api_key)

    print(f"Nemotron Code Agent {__version__} | Model: {model}")
    print(f"Project: {root}")
    if ctx.config.instructions or ctx.config.extra_test_commands:
        print("Project settings loaded from .nemotron.toml")
    if ctx.sandbox == "docker":
        print(f"Test commands run in Docker image: {ctx.sandbox_image}")
    if not ctx.redact:
        ui.warn("Secret masking is OFF (--no-redact).")
    if transcript.path:
        print(f"Transcript: {transcript.path}")
    print("Type /help for commands.\n")
    transcript.log("session_start", project=str(root), model=model, version=__version__)

    messages = build_messages(ctx)
    while True:
        try:
            user_text = ui.read_line("You: ", HISTORY_FILE).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return 0
        if not user_text:
            continue
        if user_text == "/exit":
            print("Goodbye.")
            return 0
        if user_text == "/help":
            print(HELP_TEXT + "\n")
            continue
        if user_text == "/tree":
            print("\n" + scan_project(ctx.rules) + "\n")
            continue
        if user_text == "/context":
            print(f"~{estimate_tokens(messages):,} tokens in {len(messages)} messages (estimate)\n")
            continue
        if user_text == "/undo":
            try:
                print(ctx.editor.undo() + "\n")
            except Exception as exc:
                ui.error(f"Undo failed: {exc}\n")
            continue
        if user_text == "/clear":
            messages = build_messages(ctx)  # keeps project context
            print("Conversation cleared. Project files remain unchanged.\n")
            continue

        turn_start = len(messages)
        messages.append({"role": "user", "content": user_text})
        transcript.log("user", content=user_text)
        try:
            run_turn(client, model, messages, ctx, stream=not args.no_stream, transcript=transcript)
        except KeyboardInterrupt:
            del messages[turn_start:]  # never leave tool calls without tool results
            print("\nInterrupted. That turn was discarded.\n")
        except Exception as exc:
            del messages[turn_start:]
            ui.error(f"\n{describe_error(exc)}")
            print("That turn was discarded; you can try again.\n")
            transcript.log("error", message=describe_error(exc))


if __name__ == "__main__":
    raise SystemExit(main())
