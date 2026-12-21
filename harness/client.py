import os
import time
from dataclasses import dataclass

from openai import OpenAI


@dataclass
class ChatResult:
    message: dict            # role / content / reasoning_content / tool_calls
    usage: dict | None
    timings: dict | None
    finish_reason: str | None
    wall_ms: float


class ModelClient:
    def __init__(self, provider=None, base_url=None, api_key=None, model=None, cfg=None):
        c = (cfg or {}).get("client") or {}
        self.provider = provider or os.environ.get("HARNESS_PROVIDER") or c.get("provider") or "llamacpp"
        if self.provider == "deepseek":
            self.base_url = base_url or os.environ.get("HARNESS_BASE_URL") or c.get("base_url") or "https://api.deepseek.com"
            self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY") or c.get("api_key") or ""
            self.model = model or os.environ.get("HARNESS_MODEL") or c.get("model") or "deepseek-flash"
        else:
            self.base_url = base_url or os.environ.get("HARNESS_BASE_URL") or c.get("base_url") or "http://127.0.0.1:8080/v1"
            self.api_key = api_key or os.environ.get("HARNESS_API_KEY") or c.get("api_key") or "llama"
            self.model = model or os.environ.get("HARNESS_MODEL") or c.get("model") or self._auto_model()
        self._client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=300)

    def _auto_model(self):
        try:
            import requests
            r = requests.get(self.base_url.rstrip("/") + "/models", timeout=5).json()
            return r["data"][0]["id"]
        except Exception:
            return "qwen3-8b"

    def chat(self, messages, tools=None, **kw) -> ChatResult:
        t0 = time.perf_counter()
        kwargs = dict(model=self.model, messages=messages, tools=tools, **kw)
        if self.provider == "llamacpp":
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        raw = self._client.chat.completions.with_raw_response.create(**kwargs)
        wall_ms = (time.perf_counter() - t0) * 1000

        resp = raw.parse()
        try:
            payload = raw.http_response.json()
        except Exception:
            payload = {}
        msg = resp.choices[0].message
        return ChatResult(
            message=msg.model_dump(exclude_none=True),
            usage=resp.usage.model_dump() if resp.usage else None,
            timings=payload.get("timings"),
            finish_reason=resp.choices[0].finish_reason,
            wall_ms=wall_ms,
        )

    def chat_stream(self, messages, tools=None, **kw):
        """流式：yield {"type":"delta","channel":"content"|"reasoning","text":...}
        最后 yield {"type":"done","result":ChatResult,"ttft_ms":...}"""
        t0 = time.perf_counter()
        kwargs = dict(model=self.model, messages=messages, tools=tools,
                      stream=True, **kw)
        if self.provider == "llamacpp":
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}

        content, reasoning = [], []
        timings = usage = finish_reason = None
        ttft_ms = None

        stream = self._client.chat.completions.create(**kwargs)
        for chunk in stream:
            data = chunk.model_dump(exclude_none=True)
            if data.get("timings"):
                timings = data["timings"]
            if data.get("usage"):
                usage = data["usage"]
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            if choice.finish_reason:
                finish_reason = choice.finish_reason
            delta = choice.delta
            if delta is None:
                continue
            r = getattr(delta, "reasoning_content", None)
            if r:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000
                reasoning.append(r)
                yield {"type": "delta", "channel": "reasoning", "text": r}
            c = delta.content
            if c:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000
                content.append(c)
                yield {"type": "delta", "channel": "content", "text": c}

        result = ChatResult(
            message={"role": "assistant",
                     "content": "".join(content),
                     "reasoning_content": "".join(reasoning) or None},
            usage=usage, timings=timings, finish_reason=finish_reason,
            wall_ms=(time.perf_counter() - t0) * 1000,
        )
        yield {"type": "done", "result": result, "ttft_ms": ttft_ms}