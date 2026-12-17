import json
from dataclasses import dataclass

from harness.client import ChatResult
from harness.tools import TOOLS, dispatch


@dataclass
class RunResult:
    messages: list
    steps: int
    final: str | None
    last: ChatResult | None


def run_agent(prompt, client, *, max_steps=12, emit=None, system=None, root=None):
    emit = emit or (lambda e: None)
    messages = [
        {"role": "system",
         "content": system or "你是一个 Agent。工具有 add、read_file、grep，请自行阅读 description。遇到计算问题时优先调用工具。"},
        {"role": "user", "content": prompt},
    ]
    emit({"event": "run_start", "prompt": prompt})
    last = None

    for step in range(1, max_steps + 1):
        emit({"event": "step_start", "step": step})
        emit({"event": "llm_request", "step": step, "messages": messages,
              "tools": [t["function"]["name"] for t in TOOLS]})

        r = client.chat(messages, tools=TOOLS, temperature=0)
        last = r
        emit({"event": "llm_result", "step": step, "message": r.message,
              "usage": r.usage, "timings": r.timings,
              "finish_reason": r.finish_reason, "wall_ms": r.wall_ms})
        messages.append(r.message)

        tool_calls = r.message.get("tool_calls") or []
        if not tool_calls:
            emit({"event": "run_end", "steps": step, "final": r.message.get("content")})
            return RunResult(messages=messages, steps=step,
                             final=r.message.get("content"), last=r)

        for tc in tool_calls:
            name = tc["function"]["name"]
            args = json.loads(tc["function"].get("arguments") or "{}")
            emit({"event": "tool_call", "step": step, "call_id": tc.get("id"),
                  "name": name, "arguments": args})
            out = dispatch(name, args, root=root)
            emit({"event": "tool_result", "step": step, "call_id": tc.get("id"),
                  "name": name, "ok": not out.startswith("ERROR:"),
                  "result": out[:4000]})
            messages.append({"role": "tool", "tool_call_id": tc.get("id"), "content": out})

    emit({"event": "run_end", "steps": max_steps, "final": None, "reason": "max_steps"})
    return RunResult(messages=messages, steps=max_steps, final=None, last=last)