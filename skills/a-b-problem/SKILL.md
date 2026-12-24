---
name: a-b-problem
description: 用于 A_B Problem（C++17 HTTP 计算服务）的开发、调试、测试和问答，涉及 9 个 /api/* 端点、int64 溢出、位数限制、UBSan 和 smoke 测试。
---

# A_B Problem

## 何时使用
任务涉及这个仓库的 API、数值边界、测试、构建或修改时，先读本文件；需要细节再读 references/。

## 仓库地图
- `src/utils.cpp`：`is_int`（最多 19 位数字）、`is_double`（最多 16 位数字；至多一个小数点）、`limit_double`（固定 6 位小数）
- `src/routes.cpp`：9 个 GET 端点与各自的溢出/除零检查
- `test/smoke.sh`：边界请求回归测试；默认 `~/b-ubsan/server`，端口 8080
- `.github/workflows/ci.yml`：Linux 下 UBSan + smoke；Windows 只 build
- README 提醒：release 可能不随源码更新

## 构建与测试
```sh
cmake -B build && cmake --build build
sh test/smoke.sh ./build/server
```
建议按 CI 的 UBSan 方式构建：
```sh
cmake -B build -DCMAKE_CXX_FLAGS="-Wall -Wextra -fsanitize=undefined -fno-sanitize-recover=all"
cmake --build build
sh test/smoke.sh ./build/server
```
- smoke 需要 8080 空闲；失败以退出码判断；
- 改代码前先跑一遍 smoke 基线。

## 改动流程
1. 先跑 smoke 基线；
2. 修改后 UBSan 构建 + smoke；
3. 修复/新增行为要在 `test/smoke.sh` 补断言；
4. 不改变成功/错误 JSON 结构、字段名与 HTTP 400 约定；
5. 新运算：route + 输入校验 + smoke + README/前端（如需要）。

## 常见问题
- `is_int`：可选 `-`，之后全是数字；数字个数达到 20 即拒绝（最多 19 位）；`+1`、空白、小数、科学计数法均不接受。
- `is_double`：可选 `-`，最多一个小数点，数字个数达到 17 即拒绝（最多 16 位）；至少 1 位数字；不接受科学计数法。
- sin/cos 只接受 `is_double` 的输入，输出由 `limit_double` 保留 6 位小数。
- 整数端点范围是 int64：[-9223372036854775808, 9223372036854775807]；溢出/非法返回 HTTP 400。
- 特殊情况：`gcd(0,0)` 400；`INT64_MIN % -1` 400；`gcd(0, INT64_MIN)` 400；`INT64_MIN * -1` 400。

细节见 `references/api.md`、`references/edge-cases.md`。