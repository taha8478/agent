import json

from nemotron_agent import ui
from nemotron_agent.transcript import Transcript, open_transcript


def test_transcript_writes_redacted_truncated_jsonl(project):
    t = open_transcript(project)
    assert t.path and t.path.parent.name == "transcripts"
    token = "ghp_" + "a1B2" * 9
    t.log("user", content=f"my token is {token}", nested=[{"x": "y" * 9000}], number=3)
    record = json.loads(t.path.read_text(encoding="utf-8").splitlines()[0])
    assert token not in json.dumps(record) and "REDACTED" in record["content"]
    assert (
        record["nested"][0]["x"].endswith("[truncated]")
        and record["number"] == 3
        and record["kind"] == "user"
    )


def test_transcript_can_be_disabled_and_survives_io_errors(project, tmp_path):
    assert open_transcript(project, enabled=False).path is None
    Transcript(None).log("x")  # no-op
    broken = Transcript(tmp_path / "missing-dir" / "t.jsonl")
    broken.log("x")
    assert broken.path is None


def test_print_diff_shows_all_lines(capsys):
    ui.print_diff("--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n context")
    out = capsys.readouterr().out
    assert "PROPOSED FILE CHANGE" in out and "-old" in out and "+new" in out and "@@" in out


def test_messages_print(capsys):
    ui.info("i")
    ui.warn("w")
    ui.error("e")
    assert capsys.readouterr().out.split() == ["i", "w", "e"]


def test_confirm_and_read_line_fallbacks(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _p: " YES ")
    assert ui.confirm("?") is True
    monkeypatch.setattr("builtins.input", lambda _p: "n")
    assert ui.confirm("?") is False

    def eof(_p):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert ui.confirm("?") is False
    monkeypatch.setattr("builtins.input", lambda _p: "typed")
    assert ui.read_line("You: ") == "typed"  # not a TTY under pytest -> plain input()
