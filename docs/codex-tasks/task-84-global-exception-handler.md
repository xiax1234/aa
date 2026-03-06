# Task 84: 质量 — 全局异常处理统一与 HTTP 错误映射

## 方向
代码质量 / 错误处理

## 优先级
P1

## 预估
0.5d

## 目标
建立 FastAPI 全局异常处理器，将自定义异常体系（`exceptions.py`）统一映射为结构化 HTTP 响应，消除裸异常吞没。

## 背景
`marsagent/utils/exceptions.py` 定义了 13 种自定义异常，但：
- 大部分 Agent 直接返回 `AgentResult(success=False)` 而非抛异常
- 没有全局 FastAPI `exception_handler` 将异常映射为标准 HTTP 响应
- 中间件中 `request.client` 可能为 `None`（反代/负载均衡场景），缺少空值保护
- WebSocket 连接中的异常缺少统一处理

## 改动范围
- `marsagent/main.py` — 注册 exception handler
- `marsagent/utils/exceptions.py` — 增加 HTTP 状态码映射
- `marsagent/middleware.py` — 修复 client None 问题
- `marsagent/utils/error_response.py`（新建）— 错误响应构建器

## 实现要点

### 1. 异常 → HTTP 状态码映射
```python
EXCEPTION_STATUS_MAP = {
    AgentNotFoundError: 404,
    DataSourceNotFoundError: 404,
    CredentialError: 401,
    SecurityError: 403,
    TaskPlanningError: 422,
    QueryExecutionError: 400,
    AgentExecutionError: 500,
    BrowserError: 502,
    MCPError: 502,
    FileProcessingError: 400,
    NotificationError: 502,
}
```

### 2. 全局异常处理器
```python
@app.exception_handler(MarsAgentError)
async def marsagent_exception_handler(request: Request, exc: MarsAgentError):
    status_code = EXCEPTION_STATUS_MAP.get(type(exc), 500)
    return JSONResponse(
        status_code=status_code,
        content={
            "error": type(exc).__name__,
            "message": exc.message,
            "detail": exc.detail,
        },
    )

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", error=str(exc), path=request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "InternalServerError", "message": "服务内部错误"},
    )
```

### 3. 中间件修复
```python
# middleware.py
client_ip = request.client.host if request.client else request.headers.get("X-Forwarded-For", "unknown")
```

### 4. 错误响应构建器
统一所有 router 中的错误响应格式：
```python
def build_error_response(error: MarsAgentError) -> dict:
    return {
        "success": False,
        "error_code": type(error).__name__,
        "message": error.message,
        "detail": error.detail,
        "timestamp": datetime.utcnow().isoformat(),
    }
```

## 验收标准
- [ ] 所有自定义异常有对应的 HTTP 状态码映射
- [ ] 未捕获异常返回 500 + 结构化 JSON（非 stack trace）
- [ ] `request.client` 为 None 时不会 crash
- [ ] 现有 API 测试通过
- [ ] 新增异常处理器的单元测试
