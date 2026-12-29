import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from harness.client import ChatResult
from harness.tools import TOOLS, dispatch

PARALLEL_SAFE = {"add", "read_file", "grep", "now_time", "load_skill",
                 "tetra_league", "weather_forecast"}
MAX_WORKERS = 4


@dataclass
class RunResult:
    messages: list
    steps: int
    final: str | None
    last: ChatResult | None


def _execute(tc, args, root, skills_dir=None, disabled_tools=None):
    if args is None:
        return "ERROR: invalid JSON arguments"
    name = tc["function"]["name"]
    if disabled_tools and name in disabled_tools:
        return f"ERROR: tool '{name}' is disabled"
    return dispatch(name, args, root=root, skills_dir=skills_dir)

DEFAULT_SYSTEM = "你是一个 Agent。工具有 add、read_file、grep、now_time、load_skill、tetra_league、weather_forecast， \
    请自行阅读 description。如果有数据权威性需求，优先调用工具。"

def run_agent(prompt, client, *, max_steps=12, emit=None, system=None,
               root=None, skills_dir=None, disabled_tools=None):
    disabled = set(disabled_tools or ())
    tools = [t for t in TOOLS if t["function"]["name"] not in disabled]
    emit = emit or (lambda e: None)
    messages = [
        {"role": "system",
         "content": system or DEFAULT_SYSTEM},
        {"role": "user", "content": prompt},
    ]
    emit({
        "event": "run_start",
        "prompt": prompt,
        "root": root,
        "provider": getattr(client, "provider", None),
        "model": getattr(client, "model", None),
    })
    last = None

    for step in range(1, max_steps + 1):
        emit({"event": "step_start", "step": step})
        emit({"event": "llm_request", "step": step, "messages": messages,
              "tools": [t["function"]["name"] for t in tools]})
        r = client.chat(messages, tools=tools, temperature=0)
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

        # 1) 解析参数 + 发 tool_call 事件
        prepared = []
        for tc in tool_calls:
            raw = tc["function"].get("arguments") or "{}"
            try:
                args = json.loads(raw)
            except json.JSONDecodeError:
                args = None
            prepared.append((tc, args))
            emit({"event": "tool_call", "step": step, "call_id": tc.get("id"),
                  "name": tc["function"]["name"],
                  "arguments": args if args is not None else raw})

        # 2) 全部是并行安全工具 → 并发；否则（写/执行类）串行
        if all(tc["function"]["name"] in PARALLEL_SAFE for tc, _ in prepared):
            with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(prepared))) as pool:
                outputs = list(pool.map(
                    lambda p: _execute(p[0], p[1], root, skills_dir, disabled),
                    prepared))
        else:
            outputs = [_execute(tc, args, root, skills_dir, disabled)
                       for tc, args in prepared]

        # 3) 按原顺序回填（每个 tool_call 都必须有一条 tool 消息）
        for (tc, _), out in zip(prepared, outputs):
            emit({"event": "tool_result", "step": step, "call_id": tc.get("id"),
                  "name": tc["function"]["name"], "ok": not out.startswith("ERROR:"),
                  "result": out[:4000]})
            messages.append({"role": "tool", "tool_call_id": tc.get("id"), "content": out})

    emit({"event": "run_end", "steps": max_steps, "final": None, "reason": "max_steps"})
    return RunResult(messages=messages, steps=max_steps, final=None, last=last)
