# Task 93: 工程 — 中文硬编码字符串提取与 i18n 基础设施

## 方向
国际化 / 可维护性

## 优先级
P3

## 预估
1-2d

## 目标
将代码中散落的中文硬编码字符串提取到统一的消息文件中，建立 i18n 基础设施，为未来多语言支持做准备。

## 背景
项目中大量中文硬编码字符串散落在各处：
- 错误消息：`"请求过于频繁，请稍后重试"`、`"服务内部错误"`
- Planner prompt：`"你是 MarsAgent 的多智能体协同规划器"`
- 日志标签：`"主路径"、"辅助"、"降级"`
- 用户反馈：`"执行成功"、"执行失败"`
- 业务术语：`"待阅"、"已办"、"我的待办"`

这些字符串：
- 分散在 30+ 个文件中，修改时需要全局搜索
- 无法支持多语言切换
- 测试中难以断言（需匹配中文字符串）

## 改动范围
- `marsagent/i18n/`（新建包）
  - `__init__.py`
  - `messages.py` — 消息常量定义
  - `prompts.py` — LLM Prompt 模板
- 各源文件 — 替换硬编码字符串为常量引用

## 实现要点

### 1. 消息常量文件
```python
# marsagent/i18n/messages.py

class ErrorMessages:
    RATE_LIMIT_EXCEEDED = "请求过于频繁，请稍后重试"
    INTERNAL_ERROR = "服务内部错误"
    AGENT_NOT_FOUND = "智能体未找到: {agent_name}"
    DATASOURCE_NOT_FOUND = "数据源未注册: {name}"
    EXECUTION_SUCCESS = "执行成功"
    EXECUTION_FAILED = "执行失败"

class Labels:
    ROLE_PRIMARY = "主路径"
    ROLE_SUPPLEMENT = "辅助"
    ROLE_FALLBACK = "降级"

class TodoLabels:
    MY_TODO = "我的待办"
    MY_PENDING_READ = "我的待阅"
    MY_DONE = "我的已办"
    MY_INITIATED = "我发起的"
```

### 2. Prompt 模板
```python
# marsagent/i18n/prompts.py

PLANNER_SYSTEM_PROMPT = """你是 MarsAgent 的多智能体协同规划器..."""
# 集中管理所有 LLM prompt，便于调优和版本控制
```

### 3. 渐进式迁移
- Phase 1：提取错误消息和用户反馈消息
- Phase 2：提取 Prompt 模板
- Phase 3：提取业务术语和标签
- 每个 Phase 完成后确保测试通过

### 4. 未来扩展
- 预留 locale 切换机制（如 `get_message("error.rate_limit", locale="en")`）
- 当前只实现中文版本，结构支持多语言

## 验收标准
- [ ] `marsagent/i18n/messages.py` 包含至少 30 个提取的消息常量
- [ ] `marsagent/i18n/prompts.py` 包含 Planner 核心 prompt
- [ ] 至少 5 个文件中的硬编码字符串已替换为常量引用
- [ ] 所有现有测试通过
- [ ] 新的消息常量有清晰的命名和分组
