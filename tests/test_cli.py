from nemotron_agent.cli import build_messages, trim_history


def convo(turns):
    msgs = [{"role": "system", "content": "s"}]
    for i in range(turns):
        msgs += [
            {"role": "user", "content": f"u{i}"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": str(i)}]},
            {"role": "tool", "tool_call_id": str(i), "content": "r"},
            {"role": "assistant", "content": f"a{i}"},
        ]
    return msgs


def test_trim_keeps_system_and_cuts_on_user_boundary():
    msgs = convo(10)
    trim_history(msgs, limit=12)
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    assert len(msgs) <= 12
    assert msgs[-1]["content"] == "a9"


def test_trim_noop_when_short():
    msgs = convo(2)
    before = list(msgs)
    trim_history(msgs, limit=60)
    assert msgs == before


def test_build_messages_contains_project_context(tmp_path):
    (tmp_path / "a.py").write_text("x")
    msgs = build_messages(tmp_path)
    assert len(msgs) == 1 and "a.py" in msgs[0]["content"]
