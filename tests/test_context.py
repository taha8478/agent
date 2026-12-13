from nemotron_agent.context import PLACEHOLDER, compact_old_tool_outputs, estimate_tokens, fit_context


def convo(turns, tool_chars=1000):
    msgs = [{"role": "system", "content": "s"}]
    for i in range(turns):
        msgs += [
            {"role": "user", "content": f"u{i}"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": str(i), "function": {"name": "f", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": str(i), "content": "r" * tool_chars},
            {"role": "assistant", "content": f"a{i}"},
        ]
    return msgs


def test_estimate_grows_with_content():
    assert estimate_tokens(convo(2)) > estimate_tokens(convo(1)) > 0


def test_old_tool_outputs_are_compacted_but_recent_ones_are_kept():
    msgs = convo(5)
    assert compact_old_tool_outputs(msgs, keep_turns=2) == 3
    tools = [m["content"] for m in msgs if m["role"] == "tool"]
    assert tools[0] == PLACEHOLDER.format(n=1000) and tools[-1] == "r" * 1000
    assert compact_old_tool_outputs(convo(2), keep_turns=2) == 0


def test_fit_context_noop_when_small():
    msgs = convo(2, tool_chars=10)
    before = [dict(m) for m in msgs]
    fit_context(msgs, max_tokens=10_000)
    assert msgs == before


def test_fit_context_compacts_then_drops_old_turns():
    msgs = convo(8)
    fit_context(msgs, max_tokens=800)
    assert msgs[0]["role"] == "system" and msgs[1]["role"] == "user"
    assert msgs[-1]["content"] == "a7"  # latest turn survives
    assert estimate_tokens(msgs) <= 800 or sum(m["role"] == "user" for m in msgs) == 1
    # every assistant tool call is still followed by its tool result
    for i, m in enumerate(msgs):
        if m.get("tool_calls"):
            assert msgs[i + 1]["role"] == "tool"


def test_fit_context_never_drops_the_only_turn():
    msgs = convo(1, tool_chars=50_000)
    fit_context(msgs, max_tokens=100)
    assert len(msgs) == 5
