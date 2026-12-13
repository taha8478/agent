"""Tools the model can call. Edits and commands always need interactive approval."""

import difflib
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from .config import MAX_WRITE_BYTES, SECRET_ENV_VARS, TEST_TIMEOUT_SECONDS
from .project import read_project_file, scan_project, search_project
from .safety import safe_project_path

# --- Test-command allowlist -------------------------------------------------------------
# Commands are validated token by token and run WITHOUT a shell, so `pytest; rm -rf .`
# or `pytest && curl ...` cannot sneak through (the old regex allowed both).

FORBIDDEN_CHARS = set(";&|<>`$()\"'^%!\n\r\0")
PREFIX_COMMANDS = [  # (command prefix, extra arguments allowed)
    (("pytest",), True),
    (("python", "-m", "pytest"), True),
    (("npx", "vitest"), True),
    (("cargo", "test"), True),
    (("dotnet", "test"), True),
]
EXACT_COMMANDS = [
    ("npm", "test"),
    ("npm", "run", "test"),
    ("npm", "run", "build"),
    ("go", "test", "./..."),
    ("go", "test", "..."),
]


def _escapes_project(token: str) -> bool:
    value = token.split("=", 1)[-1]  # also catches --opt=../x
    win = PureWindowsPath(value)
    if win.is_absolute() or win.drive or PurePosixPath(value).is_absolute():
        return True
    return ".." in value.replace("\\", "/").split("/")


def parse_test_command(command: str) -> list[str]:
    """Return argv for an allowed test command, or raise ValueError explaining why not."""
    command = command.strip()
    if not command:
        raise ValueError("Empty command.")
    if any(ch in FORBIDDEN_CHARS for ch in command):
        raise ValueError("Shell metacharacters and quotes are not allowed.")
    tokens = command.split()
    lowered = [t.lower() for t in tokens]
    allowed = tuple(lowered) in EXACT_COMMANDS or any(
        lowered[: len(prefix)] == list(prefix) and (extra or len(lowered) == len(prefix))
        for prefix, extra in PREFIX_COMMANDS
    )
    if not allowed:
        raise ValueError("Command is not in the test-command allowlist.")
    if any(_escapes_project(t) for t in tokens[1:]):
        raise ValueError("Arguments may not point outside the project folder.")
    return tokens


# --- Tool definitions -------------------------------------------------------------------


def tool_specs():
    def spec(name, description, properties, required):
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": properties, "required": required},
            },
        }

    text = {"type": "string"}
    return [
        spec(
            "list_project_files",
            "List source files in the selected project. Sensitive files and dependency "
            "folders are excluded.",
            {},
            [],
        ),
        spec(
            "read_file",
            "Read one UTF-8 source/text file using a path relative to the project root.",
            {"path": text},
            ["path"],
        ),
        spec(
            "search_code",
            "Search for a literal, case-insensitive text string in project source files.",
            {"query": text},
            ["query"],
        ),
        spec(
            "write_file",
            "Propose a complete replacement for a project text file (or a new file). The user "
            "will see a diff and must approve before writing.",
            {"path": text, "content": text},
            ["path", "content"],
        ),
        spec(
            "run_tests",
            "Run a test/build command from the safe allowlist (pytest, npm test, cargo test, "
            "go test ./..., dotnet test, ...). User approval is required. Not for arbitrary "
            "shell commands.",
            {"command": text},
            ["command"],
        ),
    ]


def confirm(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def _require_str(args: dict, key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Missing or invalid argument: {key!r} must be a string.")
    return value


def _read_text(path: Path) -> str:
    """Read UTF-8 text without translating line endings."""
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            return fh.read()
    except UnicodeDecodeError:
        raise ValueError("Existing file is not valid UTF-8 text; refusing to overwrite.") from None


def _write_file(args: dict, root: Path) -> str:
    rel = _require_str(args, "path")
    content = _require_str(args, "content")
    path = safe_project_path(root, rel)
    if path.is_dir():
        raise ValueError("Path is a directory.")
    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        return f"Rejected: content is larger than {MAX_WRITE_BYTES} bytes."

    existed = path.exists()
    old_raw = _read_text(path) if existed else ""
    # Keep the file's existing line endings (CRLF on Windows) instead of silently converting.
    use_crlf = "\r\n" in old_raw
    old = old_raw.replace("\r\n", "\n")
    new = content.replace("\r\n", "\n")

    diff_text = "".join(
        difflib.unified_diff(
            old.splitlines(True),
            new.splitlines(True),
            fromfile=f"a/{rel}" if existed else "/dev/null",
            tofile=f"b/{rel}",
        )
    )
    if not diff_text:
        return "No changes needed; file is already identical."

    # The WHOLE diff is shown (it used to be cut at 24k chars while approval covered all of it).
    print("\n" + "=" * 72 + "\nPROPOSED FILE CHANGE\n" + diff_text + "\n" + "=" * 72)
    if not confirm("Apply this change? [y/N]: "):
        return "User declined the edit. No file was changed."

    backup_note = ""
    if existed:
        backup_dir = root.resolve() / ".agent_backups"
        backup_dir.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = backup_dir / f"{stamp}_{path.name}.bak"
        shutil.copy2(path, backup)
        backup_note = f" Backup: {backup.relative_to(root.resolve()).as_posix()}."
    else:
        path.parent.mkdir(parents=True, exist_ok=True)

    final = new.replace("\n", "\r\n") if use_crlf else new
    tmp = path.with_name(path.name + ".agent-tmp")
    try:
        tmp.write_text(final, encoding="utf-8", newline="")
        os.replace(tmp, path)  # atomic: no half-written file if something fails
    finally:
        tmp.unlink(missing_ok=True)
    return f"File updated: {rel}.{backup_note}"


def _run_tests(args: dict, root: Path) -> str:
    command = _require_str(args, "command")
    try:
        argv = parse_test_command(command)
    except ValueError as exc:
        return f"Rejected: {exc}"
    exe = shutil.which(argv[0])  # resolves npm.cmd etc. on Windows
    if exe is None:
        return f"Rejected: '{argv[0]}' was not found on PATH."
    argv[0] = exe

    print(f"\nRequested test command: {command.strip()}")
    print("Note: this executes code from the project.")
    if not confirm("Run this command? [y/N]: "):
        return "User declined command execution."

    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV_VARS}
    try:
        result = subprocess.run(
            argv,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return f"Command timed out after {TEST_TIMEOUT_SECONDS} seconds."
    except OSError as exc:
        return f"Could not start command: {exc}"
    output = (result.stdout or "") + (result.stderr or "")
    return f"Exit code: {result.returncode}\n{output[-12000:]}"


def execute_tool(name: str, args: dict, root: Path) -> str:
    if name == "list_project_files":
        return scan_project(root)
    if name == "read_file":
        return read_project_file(root, _require_str(args, "path"))
    if name == "search_code":
        return search_project(root, _require_str(args, "query"))
    if name == "write_file":
        return _write_file(args, root)
    if name == "run_tests":
        return _run_tests(args, root)
    return "Unknown tool."
