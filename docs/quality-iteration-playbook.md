# MarsAgent 自检自测与迭代作战手册

目标：把“能跑”升级为“持续稳定、可度量、可回归”。

## 1. 一键质量入口

```bash
cd /Users/mars/Vibe Coding/Cursor/MarsAgent
./scripts/run_quality_loop.sh
```

可选分档：

```bash
# 快速档（本地开发前后）
PROFILE=quick ./scripts/run_quality_loop.sh

# 标准档（每日）
PROFILE=standard ./scripts/run_quality_loop.sh

# 全量档（版本前）
PROFILE=full ./scripts/run_quality_loop.sh --skip-regression
```

产物：

- `reports/quality/quality-*.json`：结构化报告（适合机器读）
- `reports/quality/quality-latest.md`：人工可读摘要
- `reports/quality/quality-trend-latest.md`：最近质量趋势与下一步建议

## 2. 门禁分级

- `critical`：必须通过。失败则禁止发布。
- `major`：允许降级运行，但必须进入修复队列，24h 内处理。
- `optional`：不阻塞发布，纳入每周修复池。

当前分级映射：

- `critical`：后端健康检查、核心对话冒烟、编译检查、核心 pytest。
- `major`：agent-matrix 套件、phase1 gate（full 档）。
- `optional`：OpenClaw E2E 验证。

## 3. 日/周迭代节奏

每日（建议 2 次）：

1. 上午合并前跑 `quick`。
2. 晚上固定跑 `standard`，查看 `quality-latest.md`。
3. 若 `critical_failed > 0`，当日必须修复并补回归。

每周（固定半天）：

1. 汇总最近 7 天 `quality-*.json` 的失败 TopN。
2. 将 TopN 拆成 P0/P1/P2。
3. 至少完成 1 个“高频失败点”的根治（不是临时绕过）。

版本发布前：

1. 跑 `full`。
2. 必须满足 `critical_failed=0` 且 `major_failed=0`。
3. 输出一份发布质量结论（附报告路径）。

## 4. 任务安排模板

P0（当天）：

- 启动失败/登录失败/主对话链路失败。
- 处理方式：立即修复 + 增加回归 + 复跑 `quick`。

P1（本周）：

- aPaaS 查询偏差、OpenClaw 调度错误、多模态识别降级。
- 处理方式：补“意图样本 + 路由规则 + 回归用例”。

P2（持续优化）：

- 响应时延、提示词鲁棒性、文案与交互体验。
- 处理方式：做 A/B 或灰度，不阻塞主干。

## 5. “更智能且准确”的落地原则

1. 每修一个线上问题，至少补 1 条可自动执行的回归。
2. 路由问题优先加“确定性约束”（系统/菜单/技能绑定）再加模型提示。
3. 所有兜底分支必须返回可执行下一步，不返回空泛话术。
4. 关键场景（aPaaS 查询、OpenClaw 技能调用、图像理解）必须有独立冒烟用例。
