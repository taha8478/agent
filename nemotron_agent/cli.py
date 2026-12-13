"""Interactive command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from openai import OpenAI

from . import __version__
from .config import BASE_URL, MAX_HISTORY_MESSAGES, MAX_TOOL_OUTPUT_CHARS, MAX_TOOL_ROUNDS, MODEL
from .project import scan_project
from .tools import execute_tool, tool_specs

SYSTEM_PROMPT = """You are a careful senior software engineer working on the user's local project.
The user expects you to understand the existing code before proposing changes.
Rules:
- A filtered file list is included below. Use the tools to read only files relevant to the request.
- Never assume a framework, dependency, file, or behavior without evidence.
- Explain your plan briefly before making changes.
- Use tools to inspect and edit files. Never claim an edit or test happened unless the tool confirms it.
- File edits and test commands require user approval in the local CLI. Respect declined actions.
- Make focused, minimal changes. Preserve existing conventions and avoid unrelated refactors.
- Never request, read, print, or modify secrets, credentials, private keys, or .env files.
- Do not deploy, publish, push, delete project files, or run arbitrary shell commands.
- If the task is unclear or important information is missing, ask one concise question.
- After changes, summarize files changed, tests run, and anything not verified.
"""

HELP_TEXT = """Commands:
  /tree   show the filtered project file list
  /clear  reset the conversation (project context is kept)
  /help   show this help
  /exit   quit"""


def build_messages(root: Path) -> list[dict]:
    context = f"Selected project root: {root}\nProject file list (filtered):\n{scan_project(root)}"
    return [{"role": "system", "content": f"{SYSTEM_PROMPT}\n{context}"}]


def trim_history(messages: list[dict], limit: int = MAX_HISTORY_MESSAGES) -> None:
    """Drop the oldest turns (never the system message) so the context cannot grow forever.

    Always cuts at a user message so assistant tool calls never lose their tool results.
    """
    while len(messages) > limit:
        cut = next((i for i in range(2, len(messages)) if messages[i]["role"] == "user"), None)
        if cut is None:
            break
        del messages[1:cut]


def _assistant_message(msg) -> dict:
    return {
        "role": "assistant",
        "content": msg.content or "",
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.function.name, "arguments": call.function.arguments or "{}"},
            }
            for call in msg.tool_calls
        ],
    }


def _run_tool_call(call, root: Path) -> str:
    try:
        args = json.loads(call.function.arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        shown = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in args.items() if k != "content")
        print(f"  [tool] {call.function.name}({shown})")
        result = execute_tool(call.function.name, args, root)
    except Exception as exc:  # report to the model so it can recover
        result = f"Tool error: {type(exc).__name__}: {exc}"
    return str(result)[:MAX_TOOL_OUTPUT_CHARS]


def run_turn(client: OpenAI, model: str, messages: list[dict], root: Path) -> None:
    for _ in range(MAX_TOOL_ROUNDS):
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tool_specs(),
            tool_choice="auto",
            temperature=0.2,
            max_tokens=6000,
        )
        msg = response.choices[0].message
        if msg.content:
            print(f"\nAgent: {msg.content}\n")
        if not msg.tool_calls:
            messages.append({"role": "assistant", "content": msg.content or ""})
            return
        messages.append(_assistant_message(msg))
        for call in msg.tool_calls:
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": _run_tool_call(call, root)}
            )
    print("Agent stopped after reaching the tool-call limit for this turn.")


def _configure_console() -> None:
    """Avoid UnicodeEncodeError on Windows consoles (e.g. Persian text in model replies)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nemotron-agent",
        description="Approval-gated coding assistant for a local project, powered by NVIDIA Nemotron.",
    )
    parser.add_argument("project", help="path to the project folder the agent may work on")
    parser.add_argument("--model", default=MODEL, help=f"model id (default: {MODEL})")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    _configure_console()
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not api_key or api_key == "replace_with_your_api_key":
        print("NVIDIA_API_KEY is missing. Copy .env.example to .env and add your key.")
        return 1
    root = Path(args.project).expanduser().resolve()
    if not root.is_dir():
        print(f"Project folder not found: {root}")
        return 1

    client = OpenAI(base_url=BASE_URL, api_key=api_key)
    print(f"Nemotron Code Agent {__version__} | Model: {args.model}")
    print(f"Project: {root}")
    print("Type /help for commands.\n")

    messages = build_messages(root)
    while True:
        try:
            user_text = input("You: ").strip()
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
            print("\n" + scan_project(root) + "\n")
            continue
        if user_text == "/clear":
            messages = build_messages(root)  # keeps project context (it used to be lost)
            print("Conversation cleared. Project files remain unchanged.\n")
            continue

        trim_history(messages)
        turn_start = len(messages)
        messages.append({"role": "user", "content": user_text})
        try:
            run_turn(client, args.model, messages, root)
        except KeyboardInterrupt:
            del messages[turn_start:]  # never leave tool calls without tool results
            print("\nInterrupted. That turn was discarded.\n")
        except Exception as exc:
            del messages[turn_start:]
            print(f"\nAPI/tool error: {type(exc).__name__}: {exc}")
            print("That turn was discarded; you can try again.\n")


if __name__ == "__main__":
    raise SystemExit(main())
