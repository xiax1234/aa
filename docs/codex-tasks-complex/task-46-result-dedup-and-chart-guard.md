# Task-46: 结果去重与图表渲染兜底

## 背景

出现重复报表、空图表、`row.map is not a function` 等前端渲染问题。

## 目标

保证结果输出稳定，避免重复块和图表崩溃。

## 改动点

1. 后端 merge 阶段新增重复块去重（按标题+数据签名）
2. 前端表格渲染严格校验数据结构，非数组自动降级
3. 图表组件增加空数据提示与 fallback 文案
4. 输出中标注“基于上一轮结果复用”与“重新查询”来源

## 涉及文件

- `marsagent/core/orchestrator.py`
- `frontend/src/components/TableRenderer.tsx`
- `frontend/src/components/ChartRenderer.tsx`
- `tests/test_orchestrator_merge_dedup.py`（新增）

## 验收标准

- 同一回答不再出现两份同构表格
- 图表数据异常不再导致页面崩溃
- 前端出现异常时显示可读错误

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
npm run test --prefix frontend
.venv/bin/pytest -q tests/test_orchestrator_merge_dedup.py
```

