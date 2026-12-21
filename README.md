# agent-harness-lab-for-A_B-Problem

一个面向 [A_B-Problem](https://github.com/dtgG1856/A_B-Problem) 的**最小 Coding Agent harness Demo**。

> 这是 demo，不是通用 Agent 框架：没有 sandbox、写文件、评测、WebUI。用于理解 LLM 推理、
> 工具调用、上下文 trace、配置与基础工程。

## 现在的功能

- **模型客户端**：`llama.cpp` / `DeepSeek`（OpenAI 兼容），支持 `chat` 与流式 `chat_stream`，记录 usage 与 timings；
- **Agent 工具循环**：`run_agent` — 工具 `read_file`（行号区间）、`grep`、`add`；`max_steps` 上限；
  并行安全的工具（`add/read_file/grep`）会并发执行；
- **单轮流式 CLI**：`python -m harness.cli "问题"`，支持 `--provider --system --config --no-stream --temperature`；
- **事件 trace**：JSONL（`run_start / llm_request / llm_result / tool_call / tool_result / run_end`）；
- **YAML 配置**：`config.yaml`（默认，提交）+ `config.local.yaml`（个人，gitignore）；
- **测试 / CI / pre-commit**：`pytest`、GitHub Actions、`.githooks/pre-commit`。

## 快速开始

### 1) 安装依赖

```bash
python -m pip install -r requirements.txt
```

### 2) 启动模型服务

**llama.cpp**（默认 `http://127.0.0.1:8080/v1`）：

```bash
llama-server -m /path/to/model.gguf -ngl 99 -c 4096 -fa on --jinja \
  --host 127.0.0.1 --port 8080
```

**DeepSeek API**：

```bash
set "HARNESS_PROVIDER=deepseek"     # PowerShell: $env:HARNESS_PROVIDER="deepseek"
set "DEEPSEEK_API_KEY=sk-..."       # PowerShell: $env:DEEPSEEK_API_KEY="sk-..."
```

### 3) 配置仓库路径

复制 `config.yaml` 的写法，新建自己的 `config.local.yaml`（**已在 .gitignore 中，不会提交**）：

```yaml
repo: 'D:\A_B Problem'

agent:
  system_prompt: |
    You are a helpful agent.
    Respond to the user's question in the same language as the user's prompt.
```

也可以用环境变量 `HARNESS_REPO`（优先级：`config` > `HARNESS_REPO` 兜底）。

### 4) 运行

```bash
python -m harness.cli "用一句话解释 KV Cache"    # 单轮流式对话
python -m harness.demo                            # 工具循环 demo（读 utils.cpp）
python -m pytest -q                               # 单元测试（不需要 GPU/模型）
```

启用提交前自动测试（一次即可）：

```bash
git config core.hooksPath .githooks
```

## 命令一览

| 命令 | 作用 |
|---|---|
| `python -m harness.cli "..."` | 单轮流式对话（+ timings） |
| `python -m harness.demo [prompt]` | Agent 工具循环 demo |
| `python -m pytest -q` | 单元测试 |
| `git config core.hooksPath .githooks` | 启用 pre-commit |

## 架构

```
config.yaml + config.local.yaml ──┐
                                  ▼
cli.py ── ModelClient ──────► llama.cpp / DeepSeek
demo.py ── run_agent(system, root, emit)
              │
              ├── client.chat / chat_stream
              ├── tools: read_file / grep / add（root 必填，_safe 防越界）
              └── trace.py → runs/demo/trace.jsonl
```

- `harness/client.py`：`ModelClient.chat()` → `ChatResult(message, usage, timings, finish_reason, wall_ms)`；
- `harness/tools.py`：工具 schema + `dispatch(name, args, root)`；**root 显式传入**（`_safe` 用 `commonpath` 防逃逸）；
- `harness/agent.py`：`run_agent(prompt, client, *, max_steps=12, system, root, emit)`；
- `harness/config.py`：`system_prompt(cfg, fallback)`、`repo_path(cfg)`；
- `harness/trace.py`：`Trace(path).write(event)`，每次事件加 `ts`。

## 环境变量

| 变量 | 用途 |
|---|---|
| `HARNESS_PROVIDER` | `llamacpp`（默认） / `deepseek` |
| `HARNESS_BASE_URL` / `HARNESS_MODEL` / `HARNESS_API_KEY` | llama.cpp 端点 / 模型 / key |
| `DEEPSEEK_API_KEY` | DeepSeek 专用 |
| `HARNESS_REPO` | 仓库路径兜底（config.local 里的 `repo` 优先） |

## 当前不包含

- sandbox / shell 执行、`write_file`/`apply_patch`、`run_tests`、`glob`、`ask_user`；
- eval（`tasks/`、`run_eval.py`、pass@1）、WebUI、上下文压缩；
- 多 agent / memory。

## 相关

- 评测任务仓库：[A_B-Problem](https://github.com/dtgG1856/A_B-Problem)

## License

Apache-2.0