"""单轮流式 CLI：python -m harness.cli "问题" """
import argparse
import sys

from harness.client import ModelClient
from harness.config import load_config, system_prompt


def print_stats(timings, wall_ms=None, ttft_ms=None):
    parts = []
    if ttft_ms is not None:
        parts.append(f"ttft {ttft_ms:.0f} ms")
    if timings:
        parts.append(f"prefill {timings.get('prompt_per_second', 0):.1f} tok/s")
        parts.append(f"decode {timings.get('predicted_per_second', 0):.1f} tok/s")
    if wall_ms is not None:
        parts.append(f"wall {wall_ms:.0f} ms")
    if parts:
        print("[" + " | ".join(parts) + "]", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="单轮模型交互")
    ap.add_argument("prompt", nargs="*")
    ap.add_argument("--provider", choices=["llamacpp", "deepseek"], default=None)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--no-stream", action="store_true")
    ap.add_argument("--system", default=None, help="覆盖 config 里的 system prompt")
    ap.add_argument("--config", default=None, help="配置文件路径（默认 config.yaml）")
    args = ap.parse_args()

    prompt = " ".join(args.prompt).strip() or sys.stdin.read().strip()
    if not prompt:
        print('usage: python -m harness.cli "你的问题"', file=sys.stderr)
        sys.exit(2)

    cfg = load_config(args.config)
    client = ModelClient(provider=args.provider, cfg=cfg)
    DEFAULT_SYSTEM = "You are a helpful model. Answer the user's question."

    system = args.system or system_prompt(cfg, DEFAULT_SYSTEM)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]

    if args.no_stream:
        r = client.chat(messages, temperature=args.temperature)
        print(r.message.get("content") or "")
        print_stats(r.timings, r.wall_ms)
        return

    result = None
    ttft = None
    for ev in client.chat_stream(messages, temperature=args.temperature):
        if ev["type"] == "delta":
            if ev["channel"] == "content":
                sys.stdout.write(ev["text"])
                sys.stdout.flush()
            else:
                sys.stderr.write(ev["text"])
                sys.stderr.flush()
        elif ev["type"] == "done":
            result = ev["result"]
            ttft = ev.get("ttft_ms")
    print()
    if result:
        print_stats(result.timings, result.wall_ms, ttft)


if __name__ == "__main__":
    main()