# agent-harness-lab-for-A_B-Problem

- not only A_B Problem.

- Better City, Better Life.

一个从 [A_B-Problem](https://github.com/dtgG1856/A_B-Problem) 起步的最小 Agent harness demo，
当前用于 **personal intelligence** 实验：本地/私有模型、按需 skills、可验证评测。

> Repo: `agent-harness-lab-for-A_B-Problem`
>
> 这是 demo/研究原型，不是通用 Agent 框架：当前包含工具循环、skills、trace、配置、WebUI、监控与 eval；
> 还没有 sandbox、写文件。

## 现在的功能

- **Agent 工具循环**：`run_agent` — 工具 `read_file`（行号区间）、`grep`、`add`、`now_time`、`load_skill`、`tetra_league`、`weather_forecast`；`max_steps` 上限；并行安全的工具会并发执行；
- **Skills**：`skills/<name>/SKILL.md`（frontmatter + 正文）；system prompt 只放名称+描述，模型按需调用
  `load_skill` 加载正文或 `references/`；当前示例：`skills/a-b-problem`、`skills/tetr-io`；
- **Eval**：`eval/run_eval.py` 批量运行 JSONL 任务，记录 pass@1、skill_loaded、steps、tokens；
  支持 `--no-skills`、`--disable-tools`、`--repeat`；
- **WebUI**：`python -m harness.webui`（FastAPI + 原生单页）；对话 SSE、provider 临时切换、
  skills 查看/选择、配置设置、监控调度/编辑、eval 查看、待办编辑与系统资源监控；
- **单轮流式 CLI**：`python -m harness.cli "问题"`，支持 `--provider --system --config --no-stream --temperature`
  （CLI 不带 tools；工具循环用 `harness.demo`）；
- **事件 trace**：JSONL（`run_start / step_start / llm_request / llm_result / tool_call / tool_result / run_end`）；
- **YAML 配置**：`config.yaml`（默认，提交）+ `config.local.yaml`（个人，gitignore）；支持按 provider
  分 profile，WebUI 设置页用表单或原始 YAML 编辑 **config.local.yaml**；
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
providers:
  deepseek:
    api_key: 'sk-...'
    model: deepseek-flash
    base_url: https://api.deepseek.com
```

也可以临时用环境变量覆盖（优先级见下）：
```bash
set "HARNESS_PROVIDER=deepseek"
set "DEEPSEEK_API_KEY=sk-..."
```

### 3) 配置 config.yaml / config.local.yaml

`config.yaml` 是仓库默认值；个人配置写在 `config.local.yaml`（优先级更高）。WebUI 设置页编辑的是
**config.local.yaml**，不会修改 `config.yaml`。可以直接编辑这些文件，也可以：

```yaml
repo: 'D:\A_B Problem'

agent:
  system_prompt: |
    You are a helpful agent.
    Respond to the user's question in the same language as the user's prompt.

client:
  provider: deepseek

providers:
  deepseek:
    base_url: https://api.deepseek.com
    model: deepseek-flash
  llamacpp:
    base_url: http://127.0.0.1:8080/v1
    model: Qwen3-8B
```

API key 不放进 config.yaml，请放在 `config.local.yaml`：

```yaml
providers:
  deepseek:
    api_key: 'sk-...'
```

旧的扁平 `client.provider / base_url / model / api_key` 仍然兼容；`provider: llama` 也会被识别为
`llamacpp`。WebUI 表单保存时只会写 `config.local.yaml`，并把本地旧的扁平 `client.api_key`
迁移到 `providers.<provider>.api_key`；写入的 `repo`、`agent.system_prompt`、provider 的
`base_url/model` 会成为本地覆盖。YAML 模式同样只编辑 `config.local.yaml`，其中已有 API key
显示为掩码；新增或修改 API key 请使用表单。

也可以用环境变量 `HARNESS_REPO`（优先级：`config` > `HARNESS_REPO` 兜底）。

配置优先级：**显式参数 > 环境变量 > config.local.yaml > config.yaml > 默认值**；
`config.local.yaml` 已在 .gitignore 中，`api_key` 只放在这里或环境变量里，不要写进会被提交的 `config.yaml`。

### 4) 运行

```bash
python -m harness.cli "用一句话解释 KV Cache"    # 单轮流式对话
python -m harness.demo                            # 工具循环 demo（读 utils.cpp）
python -m harness.webui                           # 本地 WebUI（默认 127.0.0.1:8000）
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

eval 运行示例：

```bash
python -m eval.run_eval --tasks eval/tasks/a-b-problem.jsonl --repeat 1 --provider deepseek
python -m eval.run_eval --tasks eval/tasks/tetr-io.jsonl --repeat 1 --provider deepseek --disable-tools tetra_league
```

## 命令一览

| 命令 | 作用 |
|---|---|
| `python -m harness.cli "..."` | 单轮流式对话，无 tools（+ timings） |
| `python -m harness.demo [prompt]` | Agent 工具循环 demo（含 skills/load_skill） |
| `python -m harness.webui [--host 127.0.0.1] [--port 8000]` | 本地 WebUI：对话 / skills / eval / 待办 / 监控 / 系统 / 设置 |
| `python -m pytest -q` | 单元测试 |
| `git config core.hooksPath .githooks` | 启用 pre-commit |
| `python -m eval.run_eval --tasks ...` | 批量评测（pass@1、skill_loaded、steps、tokens） |

## 架构

```
config.yaml + config.local.yaml
            │ load_config()
            ▼
          cfg ──┬── system_prompt / repo_path
                ├── ModelClient(cfg=cfg) ──────► providers[provider] → llama.cpp / DeepSeek
                └── discover(skills/) → name+description 索引 → system prompt
demo.py ── run_agent(system, root, skills_dir, emit)
                ├── client.chat(tools=TOOLS)
                ├── tools: read_file / grep / add / now_time / load_skill / tetra_league / weather_forecast
                └── trace.py → runs/demo/trace.jsonl
cli.py ── ModelClient(cfg=cfg) 单轮流式（无 tools）

```
- `harness/client.py`：`ModelClient(..., cfg=cfg).chat()` → `ChatResult(...)`；
  优先读取 `cfg["providers"][provider]`，兼容旧的 `cfg["client"]` 扁平字段（环境变量可覆盖）；
- `harness/skills.py`：`SKILLS_DIR`、`discover(skills_dir)`、`index_text(skills)`；
- `harness/tools.py`：工具 schema + `dispatch(name, args, root, skills_dir)`；
  `read_file`/`grep`/`add`/`now_time`/`load_skill`/`tetra_league`/`weather_forecast` 属于并行安全工具，
  由 `run_agent` 决定并发或串行执行；
- `harness/agent.py`：`run_agent(prompt, client, *, max_steps=12, system, root, skills_dir, disabled_tools, emit)`；
- `harness/trace.py`：`Trace(path).write(event)`，每次事件加 `ts`；
- `skills/`：`skills/a-b-problem/`、`skills/tetr-io/`；
- `eval/run_eval.py`：JSONL 任务 × repeat；结果与 trace 写入 `runs/eval/<timestamp>/`（`runs/` 已 gitignore）；
- `harness/webui.py` + `web/index.html`：FastAPI WebUI；SSE 对话、provider 切换、配置设置、监控调度、
  skills/eval 查看、待办与系统资源 API；
- `harness/monitors.py`：监控定义的 JSON 持久化、后台调度、立即运行和并发执行。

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
  加载和索引统一以目录名为身份，`name` 与目录名不一致时会记录 warning 并使用目录名；
- frontmatter 无法解析或不是映射的 skill 会被跳过并记录 warning，不会拖垮其他 skill；
- 正文写“何时使用、仓库地图、构建/测试、改动流程”，细节放进 `references/`；
- 系统提示只放 `name: description` 索引；模型需要时调用 `load_skill(name)`，读参考文件用
  `load_skill(name, file="references/api.md")`；
- `.gitignore` 只跟踪 `skills/a-b-problem/` 和 `skills/tetr-io/`，其他研究用 skill 留在本地。

### TETR.IO / TETRA LEAGUE

- `tetra_league(user)` 调用 TETRA CHANNEL API（`https://ch.tetr.io/api`，无需账号）；不要调用主游戏 API；
- **遵守 API 的缓存（约 5 分钟）与限速**；API 的 `cache.cached_at` / `cache.cached_until` 是毫秒时间戳，
  工具会转换成 UTC ISO 8601 放在返回值的 `cache` 字段里，并按这个时间让本地缓存过期；
- 返回 `rank`、`tr`、`glicko`、`rd`、`gxe`、`apm`、`pps`、`vs` 等，
  并附带 `apm_x`、`vs_x`（`apm/pps/24`、`vs*3/5/pps/24` 的两位小数值）；
- 术语解释与展示规则在 `skills/tetr-io/SKILL.md`：
  **APM = Attack Per Minute，PPS = Pieces Per Second，VS = Versus Score**。

### 天气查询

- 工具：`weather_forecast(location, days=3)` 或 `weather_forecast(latitude, longitude, days=3)`；
  城市名和经纬度二选一；`days` 默认 3，范围 1–7；
- 数据源 [Open-Meteo](https://open-meteo.com/)：地理编码 + 当前天气 + 逐日预报，**不需要 API key**；
- 输出包含：
  - `current`：当前温度、体感温度、湿度、风速、天气描述/代码；
  - `daily`：从今天起的逐日高低温、降水概率、最大风速、天气描述/代码；
- WMO 天气代码会映射为中文描述；天气结果缓存 5 分钟，地理编码缓存 24 小时，单个请求超时 10 秒；
- 网络或接口失败时返回 `ERROR:` 文本，不会让 agent 崩溃。

## Eval

- 任务：`eval/tasks/a-b-problem.jsonl`（10 题）与 `eval/tasks/tetr-io.jsonl`（6 题术语）；
- 支持的选项：`--tasks`（必填）、`--repeat`、`--no-skills`、`--provider/--model/--base-url`、
  `--max-steps`、`--disable-tools`、`--out`、`--no-trace`；
- `--disable-tools tetra_league` 会同时从工具 schema 移除并阻止 dispatch，TETR 术语评测不会访问 API；
- 指标：pass@1、skill_loaded、平均 steps、平均累计 prompt/completion tokens；
- 结果和 trace 在 `runs/eval/<timestamp>/`，不会被提交。

当前结果（1 repeat；tokens 是同一任务所有步骤的累计平均值）：

| Batch | 模型 | Skills | pass@1 | skill_loaded | avg steps | avg prompt tokens | avg completion tokens |
|---|---|---|---|---:|---:|---:|---:|
| A_B Problem | Qwen3-8B | no-skills | 1/10 (10%) | 0/10 | 3.70 | 6,200 | 1,222 |
| A_B Problem | Qwen3-8B | skills | 7/10 (70%) | 6/10 | 2.40 | 6,299 | 1,166 |
| A_B Problem | DeepSeek V4.1 Flash | no-skills | 10/10 (100%) | 0/10 | 5.80 | 39,062 | 944 |
| A_B Problem | DeepSeek V4.1 Flash | skills | 10/10 (100%) | 10/10 | 3.90 | 12,319 | 604 |
| TETR.IO | Qwen3-8B | no-skills | 1/6 (17%) | 0/6 | 1.67 | 1,548 | 683 |
| TETR.IO | Qwen3-8B | skills | 6/6 (100%) | 5/6 | 2.00 | 3,455 | 601 |
| TETR.IO | DeepSeek V4.1 Flash | no-skills | 5/6 (83%) | 0/6 | 3.00 | 11,253 | 1,950 |
| TETR.IO | DeepSeek V4.1 Flash | skills | 6/6 (100%) | 6/6 | 2.00 | 3,277 | 316 |

说明：

- Qwen3-8B 的 A_B skills 条件有 3 题失败是 **4096 context 截断**（`ab-sin`、`ab-ci`、`ab-xor-or`），不是答案错误；
- DeepSeek TETR no-skills 的唯一失败是 `GXE`，它把 GXE 误称为 “Global eXpertise Estimate”，skill 纠正为 GLIXARE score；
- TETR 数据是在 `--disable-tools tetra_league` 可用之前采样的；模型偶尔会主动调用 `tetra_league`。现在的复现命令使用 `--disable-tools tetra_league`，重跑数字可能略有变化；
- 10/6 题、1 repeat，样本还小；扩大 `--repeat` 后再当作稳定结论。

## WebUI

```bash
python -m harness.webui
# 浏览器打开 http://127.0.0.1:8000
# API 文档：http://127.0.0.1:8000/docs
```

- **对话**：勾选要启用的 skills（默认全部可用 skill），发送后以 SSE 展示每一步的
  `reasoning_content`、工具调用、工具结果和最终回复；每次发送是一次独立的 agent run，
  不保留多轮上下文；当前是步骤级 SSE，不是 token 级流式；发送时还可以临时选择本次
  provider（跟随全局默认 / DeepSeek / 本地 Qwen）；
- **Skills**：列表来自 `skills/*/SKILL.md`（只显示有 description 的条目），可查看正文；
- **Eval**：只读查看 `eval/tasks/*.jsonl` 和 `runs/eval/*/results.jsonl`；
  不会从页面启动评测；
- **待办**：`/api/todos` CRUD，页面支持勾选完成、原地编辑文本和删除；数据保存在
  `data/todos.json`（已 gitignore）；
- **监控**：监控定义保存在 `data/monitors.json`；后台调度器每 5 秒检查一次到期任务，
  新启用任务数秒后首次运行；每个任务按 interval 调用一次 `run_agent` 并保存最近结果；
  任务提示会带上仓库根目录，提到文件路径时要求先用 `read_file` 读取实际内容；首次运行
  输出完整基线，后续输出按任务说明；结果只在监控页展示（没有外部推送）；调度器只在
  WebUI 服务运行期间工作；监控卡片支持编辑名称、间隔和任务说明；
- **设置**：表单和原始 YAML 都编辑 `config.local.yaml`（优先级高于 `config.yaml`，不改
  `config.yaml`）；表单编辑默认 provider、repo、system_prompt 和各 provider 的
  base_url/model/api_key。WebUI 保存的 API key 只写入 `config.local.yaml`，页面只显示“已设置/未设置”；
  YAML 中已有 key 显示为 `***已设置***`，保存时还原，新增/修改 key 必须使用表单；
  配置读取失败时只返回安全的错误摘要，不返回 YAML 片段或 key；如果本地配置损坏，可在
  YAML 编辑器粘贴修复后的完整配置，API key 修复后通过表单重新填写；
- **系统**：CPU、内存、显存、GPU 利用率、GPU 温度；每 2 秒轮询，前端保留最近 60 个点画迷你折线；
  CPU/内存来自 `psutil`，显存/GPU 指标来自 `nvidia-smi`，无 GPU 时显示“不可用”；
- 并发：监控和对话共享 `ProviderGate`；本地 `llamacpp` 同时最多 1 个模型调用，`deepseek`
  最多 4 个；监控调度最多 4 个任务并发；
- 其他 API：`/api/health`、`/api/skills`、`/api/chat`、`/api/config`、`/api/config/yaml`、
  `/api/monitors`、`/api/todos`、`/api/system`、`/api/eval/tasks`、`/api/eval/runs`；
- 服务默认只监听 `127.0.0.1`，没有登录鉴权；不要直接暴露到公网。

## 数据与隐私

以下内容只在本机生效，`.gitignore` 已排除，不会随仓库同步：

| 路径 | 内容 |
|---|---|
| `data/todos.json` | WebUI 待办；首次写入时自动创建 `data/` |
| `data/monitors.json` | 监控定义、prompt、上次结果和错误；包含写进任务说明的内容 |
| `runs/` | demo/eval trace 与评测结果（包含 prompt、模型输出、工具结果） |
| `config.local.yaml`、`.env` | 本地配置与 API key |
| `skills/*`（除 `a-b-problem`、`tetr-io`） | 本地研究用 skill |
| `eval/tasks/*`（除已提交的两个任务文件） | 本地 eval 任务 |
| `*.gguf`、`.venv/`、缓存 | 模型、虚拟环境与缓存 |

- `data/todos.json` 不会被 clone 带过来；备份请单独复制该文件，清空就删除它；
- `data/todos.json` 损坏（非法 JSON 或不是对象数组）时 WebUI 会报错并拒绝覆盖；修复或恢复
  文件后才能继续修改待办；
- WebUI 设置页只写入 `config.local.yaml`，不修改 `config.yaml`；保存表单时本地旧的扁平
  API key 会迁移到 `providers.<provider>.api_key`；YAML 模式只返回掩码 key，直接输入新 key
  会被拒绝；配置解析错误只返回安全摘要，不会把 YAML 片段或 API key 回传给浏览器；
- 天气查询会把 `location`（城市名）或 `latitude`/`longitude` 发送给 Open-Meteo；不需要 API key；
- WebUI 对话不会写入 `runs/`，只保留在当前页面；评测与 demo 的 trace 才会写入 `runs/`；
- `api_key` 只放在 `config.local.yaml` 或环境变量里，不要写进 `config.yaml` / README；
- WebUI 默认只监听 `127.0.0.1` 且无鉴权；改成 `--host 0.0.0.0` 会让 `/api/chat`、`/api/todos` 等对能访问该地址的人开放。

## 环境变量（可选，覆盖 config）

| 变量 | 用途 |
|---|---|
| `HARNESS_PROVIDER` | `llamacpp`（默认）/ `deepseek`（兼容 `llama` 别名） |
| `HARNESS_BASE_URL` | 覆盖所选 provider 的 base_url（两个 provider 通用） |
| `HARNESS_MODEL` | 覆盖所选 provider 的 model（两个 provider 通用） |
| `HARNESS_API_KEY` | llamacpp 的 api key（默认 `llama`） |
| `DEEPSEEK_API_KEY` | DeepSeek 的 api key |
| `HARNESS_REPO` | 仓库路径兜底（`repo` 在 config 中优先） |

> 注意：env 的优先级高于 config；之前 shell 里设置过的 `HARNESS_*` 会盖过 `config.local.yaml`。
> WebUI 设置页会提示哪些环境变量正在覆盖配置；WebUI 的“本次模型”只临时覆盖 provider 选择，
> base_url/model 仍可能被环境变量覆盖。

## 当前不包含

- sandbox / shell 执行、`write_file`/`apply_patch`、`run_tests`、`glob`、`ask_user`；
- 上下文压缩；
- 多 agent / memory。

## 已知限制

- Qwen3-8B（Contributor 本地 4096 context）有时不加载 skill（A_B：6/10，TETR：5/6），且会重复调用 `load_skill`、把 context 撑爆；需要 harness 侧去重、自动加载或工具 gating；
- DeepSeek 在 A_B 上即使没有 skill 也能 10/10，但成本高（约 39k 累计 prompt tokens/题）；skill 对强模型主要是效率优化；
- 监控调度只在 WebUI 进程存活时运行；当前没有基于规则的 diff/阈值触发（每个 interval 都会调用 Agent），
  也还没有 Telegram/邮件/桌面推送；
- 配置表单和 YAML 保存会重写 `config.local.yaml`（可能丢失注释）；`config.yaml` 不会被 WebUI 修改；
  API key 只能通过表单新增或修改；
- 目前只有只读工具，没有 sandbox、写文件与上下文压缩。

## 相关

- 评测任务仓库：[A_B-Problem](https://github.com/dtgG1856/A_B-Problem)

## License

Apache-2.0
