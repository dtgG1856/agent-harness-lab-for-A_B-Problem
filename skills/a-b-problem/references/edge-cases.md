# 边界
- 输入校验规则、int64 边界、INT64_MIN 特殊路径（见上面 SKILL.md）
- `is_int` 19 位语法合法但值可能超过 INT64_MAX，stoll 会抛 out_of_range → 400
- smoke 的 chk 比较完整 body，code 只看 HTTP 状态；CI 用 UBSan，Windows 只 build
- 历史修复：gcd(0, INT64_MIN)、gcd(1, INT64_MIN)、UB、极端数据测试（见 git log）