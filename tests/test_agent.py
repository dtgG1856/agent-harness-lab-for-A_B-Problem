import json
from harness.agent import run_agent
from harness.client import ChatResult


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def chat(self, messages, tools=None, **kw):
        self.requests.append([dict(m) for m in messages])
        return self.replies.pop(0)


def make_result(message, finish="stop"):
    return ChatResult(message=message, usage=None, timings=None,
                      finish_reason=finish, wall_ms=1.0)


def test_tool_roundtrip():
    events = []
    tool_call = {"id": "c1", "type": "function",
                 "function": {"name": "add", "arguments": json.dumps({"a": 1, "b": 2})}}
    client = FakeClient([
        make_result({"role": "assistant", "content": None, "tool_calls": [tool_call]}, "tool_calls"),
        make_result({"role": "assistant", "content": "1+2=3"}, "stop"),
    ])
    result = run_agent("1+2=?", client, emit=events.append)

    assert result.final == "1+2=3"
    assert result.steps == 2
    tool_msgs = [m for m in client.requests[1] if m.get("role") == "tool"]
    assert tool_msgs and tool_msgs[0]["content"] == "3"
    names = [e["event"] for e in events]
    assert names[0] == "run_start"
    assert names.count("tool_call") == 1 and names.count("tool_result") == 1
    assert names[-1] == "run_end"


def test_max_steps():
    def tc_result():
        return make_result({"role": "assistant", "content": None, "tool_calls": [
            {"id": "c", "type": "function",
             "function": {"name": "add", "arguments": json.dumps({"a": 1, "b": 1})}}]}, "tool_calls")

    client = FakeClient([tc_result() for _ in range(3)])
    events = []
    result = run_agent("loop", client, max_steps=3, emit=events.append)
    assert result.final is None
    assert result.steps == 3
    assert events[-1]["event"] == "run_end"
    assert events[-1].get("reason") == "max_steps"


def test_unknown_tool():
    client = FakeClient([
        make_result({"role": "assistant", "content": None, "tool_calls": [
            {"id": "c", "type": "function",
             "function": {"name": "nope", "arguments": "{}"}}]}, "tool_calls"),
        make_result({"role": "assistant", "content": "ok"}, "stop"),
    ])
    result = run_agent("x", client)
    tool_msgs = [m for m in result.messages if m.get("role") == "tool"]
    assert tool_msgs and tool_msgs[0]["content"].startswith("ERROR: unknown tool")