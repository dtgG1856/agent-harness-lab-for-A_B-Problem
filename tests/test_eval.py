from eval.run_eval import skill_loads, tool_calls


def test_tool_calls_tolerates_malformed_arguments():
    events = [
        {"event": "tool_call", "name": "load_skill",
         "arguments": "not valid json"},
        {"event": "tool_call", "name": "add",
         "arguments": {"a": 1, "b": 2}},
        {"event": "tool_call", "name": "now_time", "arguments": None},
    ]
    calls = tool_calls(events)
    assert calls == [
        ("load_skill", {}),
        ("add", {"a": 1, "b": 2}),
        ("now_time", {}),
    ]
    assert skill_loads(events) == []
    assert skill_loads([
        {"event": "tool_call", "name": "load_skill",
         "arguments": {"name": "tetr-io"}},
    ]) == ["tetr-io"]
