# agent-harness-lab-for-A_B-Problem

一个面向 [A_B-Problem](https://github.com/dtgG1856/A_B-Problem) 的**最小 Agent harness Demo**。

> 这是 demo，不是通用 Agent 框架：没有 sandbox、写文件、评测、WebUI。用于理解 LLM 推理、
> 工具调用、上下文 trace、配置与基础工程。

## 现在的功能

- **Agent 工具循环**：`run_agent` — 工具 `read_file`（行号区间）、`grep`、`add`、`now_time`、`load_skill`、`tetra_league`；`max_steps` 上限；并行安全的工具会并发执行；
- **Skills**：`skills/<name>/SKILL.md`（frontmatter + 正文）；system prompt 只放名称+描述，模型按需调用
  `load_skill` 加载正文或 `references/`；当前示例：`skills/a-b-problem`、`skills/tetr-io`；
  `load_skill` 加载正文或 `references/`；当前示例：`skills/a-b-problem`；
- **单轮流式 CLI**：`python -m harness.cli "问题"`，支持 `--provider --system --config --no-stream --temperature`
  （CLI 不带 tools；工具循环用 `harness.demo`）；
- **事件 trace**：JSONL（`run_start / step_start / llm_request / llm_result / tool_call / tool_result / run_end`）；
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

**DeepSeek API**：在 `config.local.yaml` 里写（推荐）：

```yaml
client:
  provider: deepseek
  api_key: 'sk-...'
  model: deepseek-flash
```

也可以临时用环境变量覆盖（优先级见下）：
```bash
set "HARNESS_PROVIDER=deepseek"
set "DEEPSEEK_API_KEY=sk-..."
```

### 3) 配置 config.yaml

可以直接在本地的 `config.yaml` 中更改，或是另外创建一个 `config.local.yaml`：

```yaml
repo: 'D:\A_B Problem'

agent:
  system_prompt: |
    You are a helpful agent.
    Respond to the user's question in the same language as the user's prompt.

client:
  provider: llamacpp
  base_url: http://127.0.0.1:8080/v1
  model: qwen3-8b
  # 用 DeepSeek 时改成：
  # provider: deepseek
  # api_key: 'sk-...'
  # model: deepseek-flash
```

也可以用环境变量 `HARNESS_REPO`（优先级：`config` > `HARNESS_REPO` 兜底）。

配置优先级：**显式参数 > 环境变量 > config.local.yaml > config.yaml > 默认值**；
`config.local.yaml` 已在 .gitignore 中，`api_key` 只放在这里或环境变量里，不要写进会被提交的 `config.yaml`。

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

skill 运行示例：

```bash
python -m harness.demo "根据 a-b-problem 这个 skill，回答：limit_double 保留几位小数？"
python -m harness.demo "根据 tetr-io 这个 skill，查一下我 TETR.IO 的 TETRA LEAGUE 段位（用户名：osk）"
```

## 命令一览

| 命令 | 作用 |
|---|---|
| `python -m harness.cli "..."` | 单轮流式对话，无 tools（+ timings） |
| `python -m harness.demo [prompt]` | Agent 工具循环 demo（含 skills/load_skill） |
| `python -m pytest -q` | 单元测试 |
| `git config core.hooksPath .githooks` | 启用 pre-commit |

## 架构

```
config.yaml + config.local.yaml
            │ load_config()
            ▼
          cfg ──┬── system_prompt / repo_path
                ├── ModelClient(cfg=cfg) ──────► llama.cpp / DeepSeek
                └── discover(skills/) → name+description 索引 → system prompt
demo.py ── run_agent(system, root, skills_dir, emit)
                ├── client.chat(tools=TOOLS)
                ├── tools: read_file / grep / add / now_time / load_skill / tetra_league
                └── trace.py → runs/demo/trace.jsonl
cli.py ── ModelClient(cfg=cfg) 单轮流式（无 tools）

```
- `harness/client.py`：`ModelClient(..., cfg=cfg).chat()` → `ChatResult(...)`；
  `cfg["client"]` 的 provider/base_url/model/api_key 会被读取（环境变量可覆盖）；
- `harness/skills.py`：`SKILLS_DIR`、`discover(skills_dir)`、`index_text(skills)`；
- `harness/tools.py`：工具 schema + `dispatch(name, args, root, skills_dir)`；
  只读工具（`read_file`/`grep`/`add`/`now_time`/`load_skill`/`tetra_league`）可并发；
- `harness/agent.py`：`run_agent(prompt, client, *, max_steps=12, system, root, skills_dir, emit)`；
- `harness/trace.py`：`Trace(path).write(event)`，每次事件加 `ts`；
- `skills/`：`skills/a-b-problem/`、`skills/tetr-io/`

## Skills

```
skills/
├── a-b-problem/
│   ├── SKILL.md
│   └── references/
│       ├── api.md
│       └── edge-cases.md
└── tetr-io/
    ├── SKILL.md
    └── references/
        └── ranks.md
```

- `SKILL.md` 必须有 YAML frontmatter：`name` 和 `description`；
- `name` 只能包含小写字母、数字、连字符（≤64 字符，无首尾/连续连字符），目录名与 `name` 一致；
- 正文写“何时使用、仓库地图、构建/测试、改动流程”，细节放进 `references/`；
- 系统提示只放 `name: description` 索引；模型需要时调用 `load_skill(name)`，读参考文件用
  `load_skill(name, file="references/api.md")`；
- `.gitignore` 只跟踪 `skills/a-b-problem/` 和 `skills/tetr-io/`，其他研究用 skill 留在本地。

### TETR.IO / TETRA LEAGUE

- `tetra_league(user)` 调用 TETRA CHANNEL API（`https://ch.tetr.io/api`，无需账号）；不要调用主游戏 API；
- 遵守 API 的缓存（约 5 分钟）与限速；返回 `rank`、`tr`、`glicko`、`rd`、`gxe`、`apm`、`pps`、`vs` 等，
  并附带 `apm_x`、`vs_x`（`apm/pps/24`、`vs*3/5/pps/24` 的两位小数值）；
- 术语解释与展示规则在 `skills/tetr-io/SKILL.md`：
  **APM = Attack Per Minute，PPS = Pieces Per Second，VS = Versus Score**。

## 环境变量（可选，覆盖 config）

| 变量 | 用途 |
|---|---|
| `HARNESS_PROVIDER` | `llamacpp`（默认）/ `deepseek` |
| `HARNESS_BASE_URL` | 覆盖 `client.base_url`（两个 provider 通用） |
| `HARNESS_MODEL` | 覆盖 `client.model`（两个 provider 通用） |
| `HARNESS_API_KEY` | llamacpp 的 api key（默认 `llama`） |
| `DEEPSEEK_API_KEY` | DeepSeek 的 api key |
| `HARNESS_REPO` | 仓库路径兜底（`repo` 在 config 中优先） |

> 注意：env 的优先级高于 config；之前 shell 里设置过的 `HARNESS_*` 会盖过 `config.local.yaml`。

## 当前不包含

- sandbox / shell 执行、`write_file`/`apply_patch`、`run_tests`、`glob`、`ask_user`；
- eval（`tasks/`、`run_eval.py`、pass@1）、WebUI、上下文压缩；
- 多 agent / memory。

## 已知限制

- 小模型（如 Qwen3-8B）在问题未提到 skill 时可能不调用 `load_skill`；即使加载了 skill，也可能回到通用知识作答；
- 目前只有只读工具，没有 sandbox、写文件、评测与 WebUI。
- Qwen3-8B 即使在提示中点名 skill，也可能不调用 `load_skill`（会直接调 `tetra_league`）；DeepSeek V4.1 Flash 1214 会先加载 skill。
  小模型需要 harness 侧自动加载 skill 或工具 gating，待做。

## 相关

- 评测任务仓库：[A_B-Problem](https://github.com/dtgG1856/A_B-Problem)

## License

Apache-2.0