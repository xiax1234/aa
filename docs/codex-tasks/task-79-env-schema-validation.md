# Task 79: 安全 — .env 配置 Schema 校验与启动诊断

## 方向
安全加固 / 开发体验

## 优先级
P0

## 预估
0.5d

## 目标
启动时自动校验 `.env` 配置完整性，输出缺失/格式错误的环境变量诊断报告，避免运行时才发现配置问题。

## 背景
`.env.example` 有 134 个变量，但启动时不检查哪些必填、哪些格式有误。常见问题：
- API Key 为空导致 LLM 调用失败
- 数据库 URL 格式错误导致连接超时
- 端口冲突未提前检测

## 改动范围
- `marsagent/config/settings.py`（增加 Pydantic validator）
- `marsagent/lifespan.py`（启动诊断输出）
- `marsagent/config/config_validator.py`（新建）

## 实现要点

### 1. 配置分级
```python
class ConfigLevel(Enum):
    REQUIRED = "required"      # 缺失则阻断启动
    RECOMMENDED = "recommended"  # 缺失则 warning
    OPTIONAL = "optional"      # 缺失则静默
```

### 2. 校验规则
| 配置项 | 级别 | 校验规则 |
|--------|------|----------|
| MARS_LLM_API_KEY | REQUIRED | 非空 |
| MARS_SECURITY_SECRET_KEY | REQUIRED (prod) | 非空且非默认值 |
| MARS_MYSQL_HOST | RECOMMENDED | 可达性检测（TCP probe） |
| MARS_REDIS_URL | RECOMMENDED | URL 格式校验 |
| MARS_CHROMA_HOST | OPTIONAL | 格式校验 |
| MARS_SMTP_* | OPTIONAL | 如 host 非空则校验 port 合法性 |

### 3. 诊断报告格式
```
╔══════════════════════════════════════╗
║     MarsAgent 配置诊断报告          ║
╠══════════════════════════════════════╣
║ ✅ LLM API Key       已配置         ║
║ ✅ MySQL 连接         可达           ║
║ ⚠️  Redis URL         不可达（降级） ║
║ ❌ Secret Key         未配置         ║
╚══════════════════════════════════════╝
```

### 4. 配置兼容性检查
- 当 `MARS_LLM_PROVIDER=anthropic` 时 `base_url` 应指向 Anthropic
- 当 `MARS_CHROMA_HOST` 配置了但端口默认 8001 时提醒确认

## 验收标准
- [ ] 启动时输出配置诊断摘要（成功/警告/错误）
- [ ] REQUIRED 级别缺失在生产模式阻断启动
- [ ] 新增 `config_validator.py` 有对应单元测试
- [ ] 不影响现有 `conftest.py` 中的测试配置
