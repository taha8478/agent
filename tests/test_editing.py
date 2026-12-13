import pytest

from nemotron_agent.tools import execute_tool


def call(ctx, name, **args):
    return execute_tool(name, args, ctx)


def test_write_new_file_then_overwrite_makes_backup(ctx, project, approve):
    assert "File updated" in call(ctx, "write_file", path="pkg/a.py", content="x = 1\n")
    assert (project / "pkg" / "a.py").read_text() == "x = 1\n"
    assert "Backup: .agent_backups/" in call(ctx, "write_file", path="pkg/a.py", content="x = 2\n")
    assert len(list((project / ".agent_backups").iterdir())) == 1
    assert not list(project.rglob("*.agent-tmp"))


def test_write_preserves_crlf(ctx, project, approve):
    (project / "a.txt").write_bytes(b"a\r\nb\r\n")
    call(ctx, "write_file", path="a.txt", content="a\nc\n")
    assert (project / "a.txt").read_bytes() == b"a\r\nc\r\n"


def test_declined_and_identical_changes(ctx, project, deny):
    (project / "a.txt").write_text("old")
    assert "declined" in call(ctx, "write_file", path="a.txt", content="new")
    assert (project / "a.txt").read_text() == "old"
    assert "No changes" in call(ctx, "write_file", path="a.txt", content="old")


def test_write_blocks(ctx, approve, project):
    for path in (".env", "../evil.py", "node_modules/x.js", ".nemotron.toml"):
        with pytest.raises(ValueError):
            call(ctx, "write_file", path=path, content="x")
    (project / "d").mkdir()
    with pytest.raises(ValueError, match="directory"):
        call(ctx, "write_file", path="d", content="x")
    with pytest.raises(ValueError, match="content"):
        call(ctx, "write_file", path="a.py")
    assert call(ctx, "write_file", path="big.txt", content="x" * 600_000).startswith("Rejected")


def test_write_refuses_non_utf8_target(ctx, project, approve):
    (project / "a.py").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValueError, match="UTF-8"):
        call(ctx, "write_file", path="a.py", content="x")


def test_edit_replaces_unique_text(ctx, project, approve):
    (project / "a.py").write_text("a = 1\nb = 2\n")
    assert "File updated" in call(ctx, "edit_file", path="a.py", old_str="b = 2", new_str="b = 3")
    assert (project / "a.py").read_text() == "a = 1\nb = 3\n"


def test_edit_errors(ctx, project, approve):
    (project / "a.py").write_text("x\nx\n")
    assert "not found" in call(ctx, "edit_file", path="a.py", old_str="nope", new_str="y")
    assert "[REDACTED" in call(ctx, "edit_file", path="a.py", old_str="[REDACTED:jwt]", new_str="y")
    assert "matches 2 places" in call(ctx, "edit_file", path="a.py", old_str="x", new_str="y")
    with pytest.raises(ValueError, match="empty"):
        call(ctx, "edit_file", path="a.py", old_str="", new_str="y")
    with pytest.raises(ValueError, match="does not exist"):
        call(ctx, "edit_file", path="missing.py", old_str="a", new_str="b")
    with pytest.raises(ValueError, match="protected"):
        call(ctx, "edit_file", path=".nemotron.toml", old_str="a", new_str="b")


def test_edit_replace_all_and_crlf(ctx, project, approve):
    (project / "a.py").write_bytes(b"x\r\nx\r\n")
    call(ctx, "edit_file", path="a.py", old_str="x\r\nx", new_str="y\ny", replace_all=False)
    assert (project / "a.py").read_bytes() == b"y\r\ny\r\n"
    (project / "b.py").write_text("x x x")
    call(ctx, "edit_file", path="b.py", old_str="x", new_str="z", replace_all=True)
    assert (project / "b.py").read_text() == "z z z"


def test_masked_placeholders_can_never_be_written_back(ctx, project, approve):
    (project / "a.py").write_text("k = 1\n")
    with pytest.raises(ValueError, match="REDACTED"):
        call(ctx, "write_file", path="a.py", content='k = "[REDACTED:credential]"\n')
    with pytest.raises(ValueError, match="REDACTED"):
        call(ctx, "edit_file", path="a.py", old_str="1", new_str="[REDACTED:jwt]")
    # A placeholder that is literally in the file may stay.
    (project / "doc.md").write_text("see [REDACTED:jwt]\n")
    assert "File updated" in call(ctx, "edit_file", path="doc.md", old_str="see", new_str="look at")


def test_undo_restores_previous_version(ctx, project, approve):
    (project / "a.py").write_text("old\n")
    call(ctx, "write_file", path="a.py", content="new\n")
    assert "Restored a.py" in ctx.editor.undo()
    assert (project / "a.py").read_text() == "old\n"
    assert ctx.editor.undo() == "Nothing to undo."


def test_undo_deletes_files_created_by_the_agent(ctx, project, approve):
    call(ctx, "write_file", path="new.py", content="x\n")
    assert "Deleted new.py" in ctx.editor.undo()
    assert not (project / "new.py").exists()


def test_undo_can_be_cancelled_and_warns_about_later_edits(ctx, project, monkeypatch):
    from nemotron_agent import ui

    prompts = []
    monkeypatch.setattr(ui, "confirm", lambda p: prompts.append(p) or p.startswith("Apply"))
    (project / "a.py").write_text("old\n")
    call(ctx, "write_file", path="a.py", content="new\n")
    (project / "a.py").write_text("edited by hand\n")
    assert ctx.editor.undo() == "Undo cancelled."
    assert "WARNING" in prompts[-1]
    assert len(ctx.editor.undo_stack) == 1  # still undoable later
