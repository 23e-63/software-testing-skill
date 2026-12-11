# Profile: Python Web API（Flask / FastAPI / Django）

## 必检清单
1. **语义与上下文一致性**：核对路由入参/出参与接口契约一致；枚举/状态值对齐模型定义；错误返回统一走项目封装（如 `fail()`）；日志走统一 logger，严禁拼接 SQL 字符串或 `eval/exec`。
2. **静态与过时 API**：运行 `ruff check --select E,F,B,S,UP`；抽跑 `pytest -W error::DeprecationWarning`（按需仅针对项目包过滤）排查近期废弃 API。
3. **畸形入参与极值**：空 body、缺字段、类型错配、超长字符串、`NaN/inf`、负数、闰年/跨零点时间、损坏上传文件 → 严禁 500，不写脏数据。
4. **权限与多租户隔离**：未登录拦截、越级管理接口拦截、用户 B 访问/改/删用户 A 的资源 ID 必须 100% 拒绝；删行复核重点盯住鉴权装饰器与 `user_id` 过滤条件。
5. **并发幂等与状态流转**：重复/并发提交只计一次；删除或状态切换验证级联清理派生表与缓存；核心纯逻辑用 `hypothesis` 固定 seed 测数学不变式。
6. **数据库基线**：表/列变更必须同步验证迁移与 DB 基线测试。

## 常用命令
- `ruff check <src> --select E,F,B,S,UP --ignore S101`
- `pytest -q <tests> --hypothesis-seed=20261210`
