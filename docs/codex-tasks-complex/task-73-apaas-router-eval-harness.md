# Task-73: aPaaS 路由离线评测与回归门控

## 目标

为 aPaaS 路由建立离线评测与回归门控，降低改动引入的误路由。

## 改动点

1. 建立路由评测数据集与基线分数（准确率/召回/拒绝率）。
2. 提供离线评测脚本与 CI 门控阈值。
3. 输出误判样本清单与特征摘要，便于调参。

## 涉及文件

- `marsagent/eval/apaas_router_eval.py`
- `marsagent/eval/data/apaas_cases.jsonl`
- `marsagent/core/planner.py`
- `tests/test_apaas_router_eval.py`

## 验收标准

- 评测脚本可独立运行并产出指标。
- 回归阈值不达标时测试失败。
- 误判样本可定位到路由特征。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_router_eval.py
```
