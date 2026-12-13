from types import SimpleNamespace

import pytest

from nemotron_agent import tools
from nemotron_agent.tools import execute_tool, parse_test_command


@pytest.mark.parametrize("command", [
    "pytest", "pytest -x tests/test_a.py", "python -m pytest -q", "npm test", "npm run build",
    "npx vitest run", "cargo test", "go test ./...", "go test ...", "dotnet test", "PYTEST -q",
])
def test_allowed_commands(command):
    assert parse_test_command(command)


@pytest.mark.parametrize("command", [
    "", "pytest; rm -rf /", "pytest && whoami", "pytest | cat", "pytest > out.txt",
    "pytest $(whoami)", "pytest `id`", "pytest\nwhoami", "pytest ../other",
    "pytest --rootdir=/etc", "pytest C:\\Windows", "npm test --foo", "npm install",
    "python -c print", "rm -rf /", "go test ./cmd", "pytestx", "pytest 'a b'",
])
def test_rejected_commands(command):
    with pytest.raises(ValueError):
        parse_test_command(command)


def test_run_tests_rejects_injection_without_asking(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: pytest.fail("must not prompt"))
    out = execute_tool("run_tests", {"command": "pytest; echo hacked"}, tmp_path)
    assert out.startswith("Rejected")


def test_run_tests_runs_without_shell_and_hides_api_key(tmp_path, monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setenv("NVIDIA_API_KEY", "super-secret")
    monkeypatch.setattr(tools.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(tools.subprocess, "run", fake_run)
    monkeypatch.setattr(tools, "confirm", lambda _: True)
    out = execute_tool("run_tests", {"command": "pytest -q"}, tmp_path)
    assert out.startswith("Exit code: 0")
    assert seen["argv"] == ["/bin/pytest", "-q"]
    assert not seen.get("shell")
    assert "NVIDIA_API_KEY" not in seen["env"]


def test_run_tests_declined(tmp_path, monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(tools, "confirm", lambda _: False)
    assert "declined" in execute_tool("run_tests", {"command": "pytest"}, tmp_path)


def test_write_new_file_and_backup_on_edit(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: True)
    assert "File updated" in execute_tool("write_file", {"path": "pkg/a.py", "content": "x = 1\n"}, tmp_path)
    assert (tmp_path / "pkg" / "a.py").read_text() == "x = 1\n"
    out = execute_tool("write_file", {"path": "pkg/a.py", "content": "x = 2\n"}, tmp_path)
    assert "Backup: .agent_backups/" in out
    assert len(list((tmp_path / ".agent_backups").iterdir())) == 1
    assert not list(tmp_path.rglob("*.agent-tmp"))


def test_write_preserves_crlf(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: True)
    (tmp_path / "a.txt").write_bytes(b"a\r\nb\r\n")
    execute_tool("write_file", {"path": "a.txt", "content": "a\nc\n"}, tmp_path)
    assert (tmp_path / "a.txt").read_bytes() == b"a\r\nc\r\n"


def test_write_declined_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: False)
    (tmp_path / "a.txt").write_text("old")
    out = execute_tool("write_file", {"path": "a.txt", "content": "new"}, tmp_path)
    assert "declined" in out
    assert (tmp_path / "a.txt").read_text() == "old"


def test_write_identical_content_needs_no_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: pytest.fail("must not prompt"))
    (tmp_path / "a.txt").write_text("same\n")
    assert "No changes" in execute_tool("write_file", {"path": "a.txt", "content": "same\n"}, tmp_path)


def test_write_blocks_secrets_escape_and_bad_args(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "confirm", lambda _: True)
    for path in (".env", "../evil.py", "node_modules/x.js"):
        with pytest.raises(ValueError):
            execute_tool("write_file", {"path": path, "content": "x"}, tmp_path)
    with pytest.raises(ValueError):
        execute_tool("write_file", {"path": "a.py"}, tmp_path)  # missing content
    out = execute_tool("write_file", {"path": "big.txt", "content": "x" * 600_000}, tmp_path)
    assert out.startswith("Rejected")


def test_unknown_tool(tmp_path):
    assert execute_tool("nope", {}, tmp_path) == "Unknown tool."
