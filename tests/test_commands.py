import subprocess
from types import SimpleNamespace

import pytest

from nemotron_agent import commands
from nemotron_agent.commands import build_docker_argv, parse_test_command, run_command
from nemotron_agent.tools import ToolContext, execute_tool


@pytest.mark.parametrize(
    "command",
    [
        "pytest", "pytest -x tests/test_a.py", "python -m pytest -q", "npm test", "npm run build",
        "npx vitest run", "cargo test", "go test ./...", "go test ...", "dotnet test", "PYTEST -q",
    ],
)  # fmt: skip
def test_allowed_commands(command):
    assert parse_test_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "", "pytest; rm -rf /", "pytest && whoami", "pytest | cat", "pytest > out.txt",
        "pytest $(whoami)", "pytest `id`", "pytest\nwhoami", "pytest ../other",
        "pytest --rootdir=/etc", "pytest C:\\Windows", "npm test --foo", "npm install",
        "python -c print", "rm -rf /", "go test ./cmd", "pytestx", "pytest 'a b'",
    ],
)  # fmt: skip
def test_rejected_commands(command):
    with pytest.raises(ValueError):
        parse_test_command(command)


def test_project_can_allow_extra_exact_commands():
    assert parse_test_command("make test", ("make test",))
    with pytest.raises(ValueError):
        parse_test_command("make test -j4", ("make test",))
    with pytest.raises(ValueError):
        parse_test_command("make; ls", ("make",))  # metacharacters still blocked


def test_run_tests_rejects_injection_without_asking(ctx, no_prompt):
    out = execute_tool("run_tests", {"command": "pytest; echo hacked"}, ctx)
    assert out.startswith("Rejected")


def test_run_tests_runs_without_shell_and_hides_api_key(ctx, project, approve, monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setenv("NVIDIA_API_KEY", "super-secret")
    monkeypatch.setattr(commands.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(commands.subprocess, "run", fake_run)
    out = execute_tool("run_tests", {"command": "pytest -q"}, ctx)
    assert out.startswith("Exit code: 0")
    assert seen["argv"] == ["/bin/pytest", "-q"] and not seen.get("shell")
    assert "NVIDIA_API_KEY" not in seen["env"] and seen["cwd"] == ctx.root


def test_run_tests_masks_secrets_in_output(ctx, approve, monkeypatch):
    token = "ghp_" + "a1B2" * 9
    monkeypatch.setattr(commands.shutil, "which", lambda n: n)
    monkeypatch.setattr(
        commands.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout=f"token {token}", stderr=""),
    )
    out = execute_tool("run_tests", {"command": "pytest"}, ctx)
    assert token not in out and "REDACTED" in out


def test_run_tests_declined_and_missing_executable(ctx, project, monkeypatch, deny):
    monkeypatch.setattr(commands.shutil, "which", lambda n: n)
    assert "declined" in execute_tool("run_tests", {"command": "pytest"}, ctx)
    monkeypatch.setattr(commands.shutil, "which", lambda n: None)
    assert "not found on PATH" in run_command(["pytest"], project)


def test_run_command_timeout_and_os_error(project, monkeypatch):
    monkeypatch.setattr(commands.shutil, "which", lambda n: n)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("x", 1)

    monkeypatch.setattr(commands.subprocess, "run", boom)
    assert "timed out" in run_command(["pytest"], project)

    def oops(*a, **k):
        raise OSError("nope")

    monkeypatch.setattr(commands.subprocess, "run", oops)
    assert "Could not start" in run_command(["pytest"], project)


def test_docker_argv_is_locked_down(project):
    argv = build_docker_argv("docker", "img:1", project, ["pytest", "-q"], "none", "n1")
    assert argv[:3] == ["docker", "run", "--rm"]
    assert argv[argv.index("--network") + 1] == "none"
    assert "--cap-drop" in argv and "no-new-privileges" in argv
    assert argv[-3:] == ["img:1", "pytest", "-q"] and f"{project}:/work" in argv


def test_sandboxed_run_uses_docker_and_kills_on_timeout(project, monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(argv, 1)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(commands.shutil, "which", lambda n: "/usr/bin/docker")
    monkeypatch.setattr(commands.subprocess, "run", fake_run)
    out = run_command(["pytest"], project, sandbox="docker", image="img", network="none")
    assert "timed out" in out
    assert calls[0][0][0] == "/usr/bin/docker" and calls[0][1]["env"] is None
    assert calls[1][0][1] == "kill"  # the container is stopped explicitly


def test_sandbox_without_docker_or_image_is_rejected(project, monkeypatch):
    monkeypatch.setattr(commands.shutil, "which", lambda n: None)
    assert "Docker sandbox" in run_command(["pytest"], project, sandbox="docker", image="img")
    monkeypatch.setattr(commands.shutil, "which", lambda n: "/usr/bin/docker")
    assert "Docker sandbox" in run_command(["pytest"], project, sandbox="docker", image=None)


def test_project_extra_commands_flow_through_tool(project, make, approve, monkeypatch):
    make(project, {".nemotron.toml": '[agent]\nextra_test_commands = ["make test"]\n'})
    ctx = ToolContext.create(project)
    monkeypatch.setattr(commands.shutil, "which", lambda n: n)
    monkeypatch.setattr(
        commands.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="fine", stderr="")
    )
    assert "fine" in execute_tool("run_tests", {"command": "make test"}, ctx)
