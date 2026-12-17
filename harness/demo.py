import os
import sys

from harness.agent import run_agent
from harness.client import ModelClient
from harness.trace import Trace


def main():
    prompt = sys.argv[1] if len(sys.argv) > 1 else \
        "请读取 src/utils.cpp 全文，然后用一句话说明 is_int 里 numcnt 的上限是多少。"
    trace = Trace("runs/demo/trace.jsonl")
    try:
        result = run_agent(prompt, ModelClient(), emit=trace.write)
    finally:
        trace.close()
    print("\n=== 回答 ===")
    print(result.final)


if __name__ == "__main__":
    main()