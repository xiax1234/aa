# Task 90: 性能 — LLM 调用结果缓存

## 方向
性能优化 / 成本控制

## 优先级
P3

## 预估
1d

## 目标
为 LLM 调用建立语义缓存层，对相同或相似的查询复用历史结果，减少 token 消耗和响应延迟。

## 背景
当前每次用户请求均触发 LLM 调用（plan_task、intent 分类、SQL 生成等），存在重复调用：
- 同一用户短时间内重复相同问题
- 不同用户问相同类型的问题（如 "查询今日销售额"）
- Planner 的 intent 分类对相似输入可缓存
- SQL 生成对相同 schema + 相同自然语言可缓存

## 改动范围
- `marsagent/utils/llm_cache.py`（新建）— 缓存层
- `marsagent/config/llm_config.py` — 集成缓存装饰器
- `marsagent/config/settings.py` — 缓存配置项

## 实现要点

### 1. 缓存策略
```python
class LLMCache:
    """基于 Redis 的 LLM 调用缓存"""

    def __init__(self, redis_client, ttl: int = 3600):
        self._redis = redis_client
        self._ttl = ttl

    def _cache_key(self, model: str, messages: list, temperature: float) -> str:
        """生成缓存 key（对消息内容做 hash）"""
        content = json.dumps(
            {"model": model, "messages": [m.content for m in messages], "temp": temperature},
            sort_keys=True,
        )
        return f"llm_cache:{hashlib.sha256(content.encode()).hexdigest()}"

    async def get_or_call(self, llm, messages, **kwargs):
        key = self._cache_key(llm.model_name, messages, kwargs.get("temperature", 0))
        cached = await self._redis.get(key)
        if cached:
            logger.debug("llm_cache_hit", key=key[:20])
            return json.loads(cached)
        result = await llm.ainvoke(messages, **kwargs)
        await self._redis.setex(key, self._ttl, json.dumps(result.content))
        return result
```

### 2. 缓存分级
| 调用类型 | TTL | 缓存条件 |
|----------|-----|----------|
| Intent 分类 | 1h | temperature=0 时缓存 |
| SQL 生成 | 30min | 相同 schema + 相同问题 |
| Plan 生成 | 15min | 相同可用 Agent + 相同问题 |
| 结果汇总 | 不缓存 | 包含动态数据 |

### 3. 缓存失效
- 数据源 schema 变更时清除相关 SQL 缓存
- Agent 注册/注销时清除 Plan 缓存
- 手动刷新接口 `POST /api/v1/system/cache/flush`

### 4. 监控指标
- 缓存命中率
- 缓存节省的 token 数（估算）
- 缓存大小

## 验收标准
- [ ] 相同问题 5s 内再次请求命中缓存，延迟 < 50ms
- [ ] temperature > 0 的调用不缓存
- [ ] 缓存键不泄漏用户敏感信息
- [ ] Redis 不可用时降级为直接调用（不报错）
- [ ] 缓存命中率可在 metrics 中观测
