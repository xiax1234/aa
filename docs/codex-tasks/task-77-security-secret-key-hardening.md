# Task 77: 安全 — Secret Key 硬编码清除与启动校验

## 方向
安全加固

## 优先级
P0

## 预估
0.5d

## 目标
消除 `settings.py` 中硬编码的默认 secret_key，增加生产环境启动时必要密钥缺失的校验与阻断。

## 背景
当前 `SecuritySettings.secret_key` 默认值为 `"dev-secret-key-change-in-production"`。若部署时未覆盖环境变量，JWT 签名使用弱密钥，存在安全隐患。此外多个 API Key（LLM、Embedding）若为空也不会有明确提示。

## 改动范围
- `marsagent/config/settings.py`
- `marsagent/lifespan.py`（启动校验逻辑）
- `.env.example`（补充说明）

## 实现要点

### 1. 移除硬编码默认值
```python
class SecuritySettings(BaseSettings):
    secret_key: str = ""  # 强制要求配置
```

### 2. 启动校验函数
在 `lifespan.py` 的 startup 阶段增加：
```python
def _validate_critical_config():
    errors = []
    if not settings.security.secret_key or settings.security.secret_key == "dev-secret-key-change-in-production":
        if not settings.debug:
            errors.append("MARS_SECURITY_SECRET_KEY 未配置或仍为默认值")
    if not settings.llm.api_key:
        errors.append("MARS_LLM_API_KEY 未配置")
    if errors:
        for e in errors:
            logger.warning("config_validation_warning", message=e)
        if not settings.debug:
            raise SystemExit(f"关键配置缺失: {'; '.join(errors)}")
```

### 3. Debug 模式兜底
- `debug=True` 时仅 warning 不阻断，方便本地开发
- `debug=False`（生产）时缺失关键配置直接阻断启动

## 验收标准
- [ ] 生产模式下未配置 secret_key 无法启动，日志输出明确错误
- [ ] 开发模式下仅 warning，不影响启动
- [ ] `.env.example` 中 secret_key 字段有安全提示注释
- [ ] 现有测试通过（conftest 中设置 debug=True）
