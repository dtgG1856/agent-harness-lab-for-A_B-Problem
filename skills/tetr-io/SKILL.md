---
name: tetr-io
description: 用于 TETR.IO / TETRA LEAGUE 数据查询与术语解释，包括段位、TR、Glicko、RD、GXE、APM、PPS、VS、standing、percentile。用户询问 TETR.IO 数据或术语时，先加载本 skill，再按其中的流程调用 tetra_league；字段含义以本 skill 为准。
---

# TETR.IO / TETRA LEAGUE

## 工作流程

1. 用户问 TETR.IO 的 TETRA LEAGUE 数据时，先调用 `tetra_league(user)`，不要凭记忆编造数据；
2. 用户没给用户名/用户 ID 时先问，不要猜；
3. 只根据工具返回值回答；缩写首次出现时写“全称（中文含义）”；
4. 数据是 TETRA CHANNEL 的缓存快照（约 5 分钟），不是实时；
   工具返回值里的 `cache.cached_at` / `cache.cached_until`（UTC ISO 8601）表示数据的时间范围。

## 字段释义（必须按这个解释）

- **rank**：当前段位；`z` 表示未定级；`bestrank` 表示本赛季最高段位。
- **TR** = Tetra Rating：TETRA LEAGUE 的主评分；段位按 TR 在活跃玩家中的相对排名划分。
- **Glicko**：Glicko-2 评分。
- **RD**：Rating Deviation，偏差值；RD > 100 时未定级（但刚打完定级赛但场次过少也可能无段位）。
- **GXE**：GLIXARE score，对普通玩家的估计胜率（%）。
- **APM** = **Attack Per Minute**：攻击/发送垃圾行的频率（过去 10 局平均）。
  - ❌ 不是 “average plays per minute”。
- **PPS** = **Pieces Per Second**：每秒方块数（过去 10 局平均）。
  - ❌ 不是 “plays per second”。
- **VS** = **Versus Score**：TETR.IO 自定义的对局攻防/表现分（过去 10 局平均）。
  - ❌ 不是 “Victory Star”。
- **gamesplayed / gameswon**：TETRA LEAGUE 局数 / 胜局。
- **standing / standing_local**：全球 / 本地（国家或地区）排行榜名次。
- **percentile**：0 = 最好，1 = 最差；换算成“前百分之几”要 ×100%：
  `0.002045 → 前 0.205%`。
- **decaying**：最近一周没打排位，RD 在上升（不是“TR 正在下降”）。
- **next_rank / prev_rank**：相邻的升级 / 降级段位，不是历史最高。

## 衍生数值（只在 APM / VS 行）

- `tetra_league` 会返回 `apm_x` 和 `vs_x`，已经按
  `apm/pps/24`、`vs*3/5/pps/24` 四舍五入到两位小数；
  **回答时直接使用这两个字段，不要自己再算**。
- APM 行末尾追加 `（x<apm_x>）`；VS 行末尾追加 `（x<vs_x>）`。
- 只在这两行加括号；字段缺失时（如 pps 为 0）不加，不要除以 0。

## 段位顺序

X+ > X > U > SS > S+ > S > S- > A+ > A > A- > B+ > B > B- > C+ > C > C- > D+ > D

- 段位按相对排名划分，TR 切分随赛季变化；以 API 返回的 `rank` 为准；
- X+ 约前 0.2%；
- 详细切分见 `references/ranks.md`。

## 回答模板

- 当前段位：<rank>（本赛季最高 <bestrank>）
- TR（Tetra Rating）：<tr>；Glicko：<glicko>（RD <rd>）；GXE：<gxe>%
- APM（Attack Per Minute）：<apm>（x<apm_x>）
- PPS（Pieces Per Second）：<pps>
- VS（Versus Score）：<vs>（x<vs_x>）
- 战绩：<gameswon> 胜 / <gamesplayed> 局（<winrate>%）
- 全球排名：<standing>；本地排名：<standing_local>；
  百分位：前 <percentile × 100>%

## 禁止

- 把 APM 写成 Average Plays per Minute；
- 把 PPS 写成 Plays per Second；
- 把 VS 写成 Victory Star；
- 把 `percentile=0.002` 说成“0.002%”——它表示前 0.2%；
- 编造工具没返回的数据。
