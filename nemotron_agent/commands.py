"""Allowlisted test/build commands, run locally or inside a Docker sandbox."""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath

from .config import SECRET_ENV_VARS, TEST_TIMEOUT_SECONDS

# Commands are validated token by token and run WITHOUT a shell, so `pytest; rm -rf .`
# or `pytest && curl ...` cannot sneak through.
FORBIDDEN_CHARS = set(";&|<>`$()\"'^%!\n\r\0")
PREFIX_COMMANDS: list[tuple[tuple[str, ...], bool]] = [  # (prefix, extra arguments allowed)
    (("pytest",), True),
    (("python", "-m", "pytest"), True),
    (("npx", "vitest"), True),
    (("cargo", "test"), True),
    (("dotnet", "test"), True),
]
EXACT_COMMANDS: list[tuple[str, ...]] = [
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


def parse_test_command(command: str, extra: tuple[str, ...] = ()) -> list[str]:
    """Return the token list of an allowed command, or raise ValueError explaining why not.

    ``extra`` are whole commands the project owner allowed in .nemotron.toml (exact match).
    """
    command = command.strip()
    if not command:
        raise ValueError("Empty command.")
    if any(ch in FORBIDDEN_CHARS for ch in command):
        raise ValueError("Shell metacharacters and quotes are not allowed.")
    tokens = command.split()
    lowered = tuple(t.lower() for t in tokens)
    extra_exact = {tuple(c.lower().split()) for c in extra}
    allowed = (
        lowered in EXACT_COMMANDS
        or lowered in extra_exact
        or any(
            lowered[: len(prefix)] == prefix and (more or len(lowered) == len(prefix))
            for prefix, more in PREFIX_COMMANDS
        )
    )
    if not allowed:
        raise ValueError("Command is not in the test-command allowlist.")
    if any(_escapes_project(t) for t in tokens[1:]):
        raise ValueError("Arguments may not point outside the project folder.")
    return tokens


def build_docker_argv(
    docker: str, image: str, root: Path, argv: list[str], network: str, name: str
) -> list[str]:
    return [
        docker, "run", "--rm", "--name", name,
        "--network", network,
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--pids-limit", "512", "--memory", "2g", "--cpus", "2",
        "-v", f"{root}:/work", "-w", "/work",
        image, *argv,
    ]  # fmt: skip


def run_command(
    argv: list[str],
    root: Path,
    *,
    sandbox: str = "none",
    image: str | None = None,
    network: str = "none",
) -> str:
    """Run an already-validated command and return a text report for the model."""
    if sandbox == "docker":
        docker = shutil.which("docker")
        if docker is None or not image:
            return "Rejected: Docker sandbox is enabled but docker or the sandbox image is missing."
        name = f"nemotron-agent-{uuid.uuid4().hex[:12]}"
        final = build_docker_argv(docker, image, root, argv, network, name)
        env = None  # nothing from the host environment reaches the container anyway
    else:
        exe = shutil.which(argv[0])  # resolves npm.cmd etc. on Windows
        if exe is None:
            return f"Rejected: '{argv[0]}' was not found on PATH."
        final = [exe, *argv[1:]]
        env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV_VARS}
        name = ""

    try:
        result = subprocess.run(
            final,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        if name:  # killing the docker client does not stop the container
            subprocess.run([final[0], "kill", name], capture_output=True, check=False)
        return f"Command timed out after {TEST_TIMEOUT_SECONDS} seconds."
    except OSError as exc:
        return f"Could not start command: {exc}"
    output = (result.stdout or "") + (result.stderr or "")
    return f"Exit code: {result.returncode}\n{output[-12000:]}"
