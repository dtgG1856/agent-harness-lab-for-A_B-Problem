import sys

from harness.agent import run_agent, DEFAULT_SYSTEM
from harness.client import ModelClient
from harness.trace import Trace
from harness.config import load_config, system_prompt, repo_path
from harness.skills import discover, index_text, SKILLS_DIR


def main():
    prompt = sys.argv[1] if len(sys.argv) > 1 else \
        "请读取 src/utils.cpp 全文，然后用一句话说明 is_int 里 numcnt 的上限是多少、 \
        limit_double 中限制小数输出的位数。"
    trace = Trace("runs/demo/trace.jsonl")
    cfg = load_config()
    client = ModelClient(cfg=cfg)
    root = repo_path(cfg)
    system = system_prompt(cfg, DEFAULT_SYSTEM)
    found = discover(SKILLS_DIR)
    if found:
        system += "\n\n可用 skills：\n" + index_text(found) + \
                "\n需要时调用 load_skill(name) 加载 SKILL.md；参考资料用 load_skill(name, file=\"references/xxx.md\")。"
    try:
        result = run_agent(prompt, client, system=system, root=root,
                   skills_dir=str(SKILLS_DIR), emit=trace.write)
    finally:
        trace.close()
    print("\n=== 回答 ===")
    print(result.final)


if __name__ == "__main__":
    main()