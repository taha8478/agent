from pathlib import Path

import pytest

from nemotron_agent import ui
from nemotron_agent.tools import ToolContext


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory, monkeypatch):
    """Keep transcripts / input history out of the real home folder."""
    home = tmp_path_factory.mktemp("agent-home")
    monkeypatch.setattr("nemotron_agent.transcript.AGENT_HOME", home)
    monkeypatch.setattr("nemotron_agent.cli.HISTORY_FILE", home / "input_history")
    return home


@pytest.fixture
def project(tmp_path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    return root


@pytest.fixture
def make():
    def _make(root: Path, files: dict[str, str]) -> None:
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    return _make


@pytest.fixture
def ctx(project) -> ToolContext:
    return ToolContext.create(project)


@pytest.fixture
def approve(monkeypatch):
    monkeypatch.setattr(ui, "confirm", lambda _prompt: True)


@pytest.fixture
def deny(monkeypatch):
    monkeypatch.setattr(ui, "confirm", lambda _prompt: False)


@pytest.fixture
def no_prompt(monkeypatch):
    def fail(_prompt):
        raise AssertionError("must not prompt")

    monkeypatch.setattr(ui, "confirm", fail)
