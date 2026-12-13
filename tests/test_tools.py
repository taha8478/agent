import pytest

from nemotron_agent.tools import ToolContext, execute_tool, tool_specs


def test_tool_specs_are_well_formed():
    specs = tool_specs()
    names = [s["function"]["name"] for s in specs]
    assert names == [
        "list_project_files", "read_file", "search_code", "edit_file", "write_file", "run_tests",
    ]  # fmt: skip
    for s in specs:
        params = s["function"]["parameters"]
        assert set(params["required"]) <= set(params["properties"])


def test_read_and_search_tools(ctx, project, make):
    make(project, {"a.py": "one\ntwo\n"})
    assert "a.py" in execute_tool("list_project_files", {}, ctx)
    assert "     2\ttwo" in execute_tool("read_file", {"path": "a.py", "start_line": "2"}, ctx)
    assert (
        execute_tool("search_code", {"query": "TWO", "context_lines": 1}, ctx) == "a.py:1- one\na.py:2: two"
    )
    assert execute_tool("search_code", {"query": "t.o", "regex": "true"}, ctx) == "a.py:2: two"


def test_secrets_are_masked_in_file_contents_and_search(ctx, project, make):
    token = "ghp_" + "a1B2" * 9
    make(project, {"config.py": f'TOKEN_VALUE = "{token}"\nname = 1\n'})
    for name, args in (("read_file", {"path": "config.py"}), ("search_code", {"query": "TOKEN"})):
        out = execute_tool(name, args, ctx)
        assert token not in out and "REDACTED" in out and "were masked" in out


def test_masking_can_be_disabled(project, make):
    token = "ghp_" + "a1B2" * 9
    make(project, {"config.py": f"x = '{token}'\n"})
    ctx = ToolContext.create(project, redact=False)
    assert token in execute_tool("read_file", {"path": "config.py"}, ctx)


def test_bad_arguments(ctx, project, make):
    make(project, {"a.py": "x"})
    with pytest.raises(ValueError, match="path"):
        execute_tool("read_file", {}, ctx)
    with pytest.raises(ValueError, match="integer"):
        execute_tool("read_file", {"path": "a.py", "start_line": "abc"}, ctx)
    with pytest.raises(ValueError, match="integer"):
        execute_tool("read_file", {"path": "a.py", "start_line": True}, ctx)
    assert execute_tool("nope", {}, ctx) == "Unknown tool."


def test_context_applies_project_config(project, make):
    make(
        project,
        {
            ".nemotron.toml": '[agent]\nignore_dirs = ["vendor"]\nsandbox_image = "img"\n',
            "vendor/x.py": "x",
            "ok.py": "x",
        },
    )
    ctx = ToolContext.create(project)
    assert execute_tool("list_project_files", {}, ctx).splitlines() == [".nemotron.toml", "ok.py"]
    assert ctx.sandbox_image == "img"
    assert ToolContext.create(project, sandbox_image="other").sandbox_image == "other"
