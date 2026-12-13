import json

import pytest

from nemotron_agent import cli, ui
from tests.fakes import FakeClient, reply, tool_call


@pytest.fixture
def session(monkeypatch, project, make, approve):
    """Run cli.main with scripted user input and a scripted model."""
    make(project, {"a.py": "x = 1\n"})
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")

    def run(inputs, replies, *extra):
        client = FakeClient(replies)
        lines = iter(inputs)

        def read_line(prompt, history_file=None):
            try:
                return next(lines)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr(cli, "create_client", lambda key: client)
        monkeypatch.setattr(ui, "read_line", read_line)
        code = cli.main([str(project), "--no-transcript", *extra])
        return code, client

    return run


def test_full_turn_streams_edits_and_answers(session, project, capsys):
    edit = tool_call("edit_file", json.dumps({"path": "a.py", "old_str": "x = 1", "new_str": "x = 2"}))
    code, client = session(
        ["change x", "/exit"],
        [reply("I will edit it.", [edit], "tool_calls"), reply("Done, x is now 2.")],
    )
    out = capsys.readouterr().out
    assert code == 0
    assert (project / "a.py").read_text() == "x = 2\n"
    assert "Agent: I will edit it." in out and "Done, x is now 2." in out
    assert "[tool] edit_file(path='a.py', old_str='x = 1')" in out and "PROPOSED FILE CHANGE" in out
    # second request carries the assistant tool call and its tool result
    roles = [m["role"] for m in client.requests[1]["messages"]]
    assert roles == ["system", "user", "assistant", "tool"]
    assert client.requests[0]["stream"] is True


def test_no_stream_mode(session, capsys):
    code, client = session(["hi", "/exit"], [reply("plain answer")], "--no-stream")
    assert code == 0 and "plain answer" in capsys.readouterr().out
    assert "stream" not in client.requests[0]


def test_slash_commands(session, project, capsys):
    write = tool_call("write_file", json.dumps({"path": "new.py", "content": "y = 1\n"}))
    code, _ = session(
        ["/help", "/tree", "/context", "/undo", "make a file", "/undo", "/clear", "", "/exit"],
        [reply("", [write], "tool_calls"), reply("created")],
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Commands:" in out and "a.py" in out and "tokens in" in out
    assert "Nothing to undo." in out and "Deleted new.py" in out
    assert not (project / "new.py").exists() and "Conversation cleared" in out


def test_clear_keeps_project_context(session):
    code, client = session(["one", "/clear", "two", "/exit"], [reply("r1"), reply("r2")])
    assert code == 0
    first_system = client.requests[1]["messages"][0]["content"]
    assert "a.py" in first_system and len(client.requests[1]["messages"]) == 2  # system + new user only


def test_api_error_discards_the_turn_and_continues(session, capsys):
    err = RuntimeError("network down")
    code, client = session(["first", "second", "/exit"], [err, reply("ok now")])
    out = capsys.readouterr().out
    assert code == 0 and "RuntimeError: network down" in out and "ok now" in out
    # the failed user message was removed, so the retry only has system + "second"
    assert [m["content"] for m in client.requests[1]["messages"][1:]] == ["second"]


def test_keyboard_interrupt_discards_the_turn(session, capsys):
    code, _ = session(["go", "/exit"], [KeyboardInterrupt()])
    assert code == 0 and "Interrupted" in capsys.readouterr().out


def test_tool_errors_are_reported_to_the_model(session):
    bad = tool_call("read_file", json.dumps({"path": "../secret.py"}))
    not_json = tool_call("read_file", "{oops", id="call2")
    not_obj = tool_call("read_file", "[1]", id="call3")
    _, client = session(["go", "/exit"], [reply("", [bad, not_json, not_obj], "tool_calls"), reply("ok")])
    results = [m["content"] for m in client.requests[1]["messages"] if m["role"] == "tool"]
    assert len(results) == 3 and all(r.startswith("Tool error") for r in results)
    assert "outside the selected project" in results[0] and "JSON object" in results[2]


def test_tool_round_limit(session, monkeypatch, capsys):
    monkeypatch.setattr(cli, "MAX_TOOL_ROUNDS", 2)
    loop = tool_call("list_project_files", "{}")
    session(["go", "/exit"], [reply("", [loop], "tool_calls")] * 2)
    assert "tool-call limit" in capsys.readouterr().out


def test_length_warning(session, capsys):
    session(["go", "/exit"], [reply("cut off", finish="length")])
    assert "length limit" in capsys.readouterr().out


def test_project_instructions_reach_the_model(session, project, make):
    make(project, {".nemotron.toml": '[agent]\ninstructions = "Always use type hints."\nmodel = "x/y"\n'})
    _, client = session(["hi", "/exit"], [reply("ok")])
    assert "Always use type hints." in client.requests[0]["messages"][0]["content"]
    assert client.requests[0]["model"] == "x/y"


def test_model_flag_wins_over_project_config(session, project, make):
    make(project, {".nemotron.toml": '[agent]\nmodel = "x/y"\n'})
    _, client = session(["hi", "/exit"], [reply("ok")], "--model", "cli/model")
    assert client.requests[0]["model"] == "cli/model"


def test_transcript_is_written(session, monkeypatch, project, isolated_home):
    client = FakeClient([reply("ok")])
    monkeypatch.setattr(cli, "create_client", lambda key: client)
    lines = iter(["hello", "/exit"])
    monkeypatch.setattr(ui, "read_line", lambda p, h=None: next(lines))
    assert cli.main([str(project)]) == 0
    logs = list((isolated_home / "transcripts").glob("*.jsonl"))
    kinds = [json.loads(line)["kind"] for line in logs[0].read_text(encoding="utf-8").splitlines()]
    assert kinds == ["session_start", "user", "assistant"]


def test_context_is_trimmed_inside_a_long_turn(session, monkeypatch):
    monkeypatch.setattr(
        cli, "fit_context", lambda messages: messages.__setitem__(slice(1, None), messages[-1:])
    )
    _, client = session(["a", "b", "/exit"], [reply("r1"), reply("r2")])
    assert len(client.requests[1]["messages"]) == 2  # fit_context was applied before each request


@pytest.mark.parametrize("flag", [["--no-redact"]])
def test_no_redact_warning(session, capsys, flag):
    session(["/exit"], [], *flag)
    assert "Secret masking is OFF" in capsys.readouterr().out


class TestStartupErrors:
    def test_missing_key(self, monkeypatch, project, capsys):
        monkeypatch.setenv("NVIDIA_API_KEY", "")
        assert cli.main([str(project)]) == 1 and "NVIDIA_API_KEY is missing" in capsys.readouterr().out

    def test_placeholder_key(self, monkeypatch, project):
        monkeypatch.setenv("NVIDIA_API_KEY", "replace_with_your_api_key")
        assert cli.main([str(project)]) == 1

    def test_missing_project(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setenv("NVIDIA_API_KEY", "k")
        assert cli.main([str(tmp_path / "nope")]) == 1 and "not found" in capsys.readouterr().out

    def test_bad_project_config(self, monkeypatch, project, make, capsys):
        monkeypatch.setenv("NVIDIA_API_KEY", "k")
        make(project, {".nemotron.toml": "[agent\n"})
        assert cli.main([str(project)]) == 1 and ".nemotron.toml" in capsys.readouterr().out

    def test_docker_sandbox_needs_docker_and_image(self, monkeypatch, project, capsys):
        monkeypatch.setenv("NVIDIA_API_KEY", "k")
        monkeypatch.setattr(cli.shutil, "which", lambda n: None)
        assert cli.main([str(project), "--sandbox", "docker", "--sandbox-image", "img"]) == 1
        assert "--sandbox docker needs" in capsys.readouterr().out

    def test_docker_sandbox_banner(self, monkeypatch, project, capsys):
        monkeypatch.setenv("NVIDIA_API_KEY", "k")
        monkeypatch.setattr(cli.shutil, "which", lambda n: "/usr/bin/docker")
        monkeypatch.setattr(cli, "create_client", lambda key: FakeClient([]))
        monkeypatch.setattr(ui, "read_line", lambda p, h=None: "/exit")
        code = cli.main([str(project), "--no-transcript", "--sandbox", "docker", "--sandbox-image", "img"])
        assert code == 0 and "Docker image: img" in capsys.readouterr().out


def test_eof_and_ctrl_c_exit_cleanly(monkeypatch, project, capsys):
    monkeypatch.setenv("NVIDIA_API_KEY", "k")
    monkeypatch.setattr(cli, "create_client", lambda key: FakeClient([]))

    def raise_eof(p, h=None):
        raise EOFError

    monkeypatch.setattr(ui, "read_line", raise_eof)
    assert cli.main([str(project), "--no-transcript"]) == 0 and "Goodbye" in capsys.readouterr().out


def test_undo_failure_is_reported(session, monkeypatch, capsys):
    def broken(self):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr("nemotron_agent.editing.Editor.undo", broken)
    code, _ = session(["/undo", "/exit"], [])
    assert code == 0 and "Undo failed: disk on fire" in capsys.readouterr().out


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as info:
        cli.main(["--version"])
    assert info.value.code == 0 and cli.__version__ in capsys.readouterr().out
