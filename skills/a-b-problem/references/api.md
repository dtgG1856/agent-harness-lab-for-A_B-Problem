# API
所有端点 GET；成功 200 `{"result":...}`，失败 400 `{"error":"..."}`，JSON。
| 端点 | 参数 | 说明 |
| /api/add /api/sub /api/mul | a,b | int64 运算；溢出 → 400 "计算结果溢出" |
| /api/mod | a,b | b=0 → "模数不能为 0"；INT64_MIN%-1 → "计算结果溢出" |
| /api/xor /api/or | a,b | 按位运算 |
| /api/gcd | a,b | 最大公因数；(0,0) → "您输入的数字不合法" |
| /api/sin /api/cos | a | is_double 输入，6 位小数输出 |