"""批量评测：python -m eval.run_eval --tasks eval/tasks/ab_problem.jsonl"""
import argparse
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from harness.agent import DEFAULT_SYSTEM, run_agent
from harness.client import ModelClient
from harness.config import load_config, repo_path, system_prompt
from harness.skills import SKILLS_DIR, discover, index_text
from harness.trace import Trace


def compact(s):
    return re.sub(r"\s+", "", (s or "").lower())


def load_tasks(paths):
    tasks = []
    for path in paths:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                tasks.append(json.loads(line))
    return tasks


def build_system(cfg, use_skills):
    system = system_prompt(cfg, DEFAULT_SYSTEM)
    found = discover(SKILLS_DIR) if use_skills else []
    if found:
        system += (
            "\n\n可用 skills：\n" + index_text(found) +
            "\n需要时调用 load_skill(name) 加载 SKILL.md；参考资料用 "
            "load_skill(name, file=\"references/xxx.md\")。"
        )
    return system


def tool_calls(events):
    calls = []
    for e in events:
        if e.get("event") != "tool_call":
            continue
        args = e.get("arguments")
        if not isinstance(args, dict):
            args = {}
        calls.append((e.get("name"), args))
    return calls


def skill_loads(events):
    return [args.get("name") for name, args in tool_calls(events)
            if name == "load_skill" and args.get("name")]


def usage_total(events):
    pt = ct = 0
    for e in events:
        if e.get("event") == "llm_result":
            u = e.get("usage") or {}
            pt += u.get("prompt_tokens") or 0
            ct += u.get("completion_tokens") or 0
    return pt, ct


def tetra_data(events):
    for e in reversed(events):
        if (e.get("event") == "tool_result" and e.get("name") == "tetra_league"
                and e.get("ok")):
            try:
                return json.loads(e["result"])
            except (TypeError, KeyError, json.JSONDecodeError):
                pass
    return None


def grade(task, answer, events):
    text = compact(answer)
    failures = []

    for s in task.get("must_contain", []):
        if compact(s) not in text:
            failures.append(f"missing: {s}")

    any_of = task.get("must_contain_any") or []
    if any_of and not any(compact(s) in text for s in any_of):
        failures.append(f"missing any: {any_of}")

    for s in task.get("must_not_contain", []):
        if compact(s) in text:
            failures.append(f"forbidden: {s}")

    if task.get("type") == "tetr_io_query":
        data = tetra_data(events)
        if data is None:
            failures.append("no tetra_league result")
        else:
            for term in ("Attack Per Minute", "Pieces Per Second", "Versus Score"):
                if compact(term) not in text:
                    failures.append(f"missing term: {term}")
            for key in ("apm_x", "vs_x"):
                val = data.get(key)
                if val is None:
                    failures.append(f"missing derived field: {key}")
                elif compact(f"x{val}") not in text:
                    failures.append(f"missing x{val}")
    return failures


def summarize(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["batch"]].append(r)

    out = []
    for batch, rs in sorted(groups.items()):
        n = len(rs)
        passes = sum(1 for r in rs if r["passed"])
        expected = [r for r in rs if r.get("skill")]
        loaded = sum(1 for r in expected if r["skill_loaded"])
        out.append(
            f"[{batch}] pass@1={passes}/{n} ({passes / n:.0%}); "
            f"skill_loaded={loaded}/{len(expected) if expected else 0}; "
            f"avg_steps={sum(r['steps'] for r in rs) / n:.2f}; "
            f"avg_prompt_tokens={sum(r['prompt_tokens'] for r in rs) / n:.0f}; "
            f"avg_completion_tokens={sum(r['completion_tokens'] for r in rs) / n:.0f}"
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", required=True)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--no-skills", action="store_true")
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--base-url")
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--out")
    ap.add_argument("--no-trace", action="store_true")
    ap.add_argument("--disable-tools", nargs="+", default=[])
    args = ap.parse_args()

    disabled = set(args.disable_tools)
    if args.no_skills:
        disabled.add("load_skill")

    cfg = load_config()
    client = ModelClient(provider=args.provider, base_url=args.base_url,
                         model=args.model, cfg=cfg)
    system = build_system(cfg, not args.no_skills)
    tasks = load_tasks(args.tasks)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    trace_dir = Path("runs/eval") / stamp
    trace_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else trace_dir / "results.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    condition = "no-skills" if args.no_skills else "skills"

    print(f"model={client.provider}/{client.model} condition={condition} "
          f"tasks={len(tasks)} repeat={args.repeat}")

    records = []
    with out_path.open("w", encoding="utf-8") as f:
        for task in tasks:
            for rep in range(1, args.repeat + 1):
                events = []
                trace = None
                if args.no_trace:
                    emit = events.append
                else:
                    run_id = f"{task['id']}-{condition}-r{rep}"
                    trace = Trace(str(trace_dir / f"{run_id}.jsonl"))

                    def emit(e):
                        events.append(e)
                        trace.write(e)

                try:
                    res = run_agent(
                        task["prompt"], client, system=system,
                        root=repo_path(cfg),
                        skills_dir=None if args.no_skills else str(SKILLS_DIR),
                        emit=emit, max_steps=args.max_steps,
                        disabled_tools=disabled or None,
                    )
                    answer = res.final or ""
                    failures = grade(task, answer, events)
                    steps = res.steps
                except Exception as e:
                    answer = ""
                    failures = [f"exception: {e!r}"]
                    steps = 0
                finally:
                    if trace is not None:
                        trace.close()

                loaded = skill_loads(events)
                pt, ct = usage_total(events)
                rec = {
                    "run_id": f"{task['id']}-{condition}-r{rep}",
                    "batch": task.get("batch", "default"),
                    "task_id": task["id"],
                    "skill": task.get("skill"),
                    "condition": condition,
                    "provider": client.provider,
                    "model": client.model,
                    "repeat": rep,
                    "prompt": task["prompt"],
                    "final": answer,
                    "passed": not failures,
                    "failures": failures,
                    "steps": steps,
                    "skill_loaded": bool(task.get("skill") and task["skill"] in loaded),
                    "loaded_skills": loaded,
                    "tool_calls": [n for n, _ in tool_calls(events)],
                    "prompt_tokens": pt,
                    "completion_tokens": ct,
                    "disabled_tools": sorted(disabled),
                }
                records.append(rec)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                print(f"{'PASS' if rec['passed'] else 'FAIL'} {task['id']} r{rep}")

    summary = summarize(records)
    print("\n".join(summary))
    out_path.with_suffix(".summary.txt").write_text(
        "\n".join(summary) + "\n", encoding="utf-8")
    print(f"\nresults: {out_path}")


if __name__ == "__main__":
    main()
