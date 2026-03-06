# Task 86: 质量 — JSON 文件存储并发安全与文件锁

## 方向
数据安全 / 可靠性

## 优先级
P1

## 预估
0.5-1d

## 目标
为所有基于 JSON 文件的配置存储（`*_store.py`）添加文件锁和原子写入，防止并发写入导致数据损坏。

## 背景
项目中多个 store 直接读写 JSON 文件：
- `agent_config_store.py` — Agent 配置
- `agent_instance_store.py` — Agent 实例
- `datasource_config.py` — 数据源配置
- `mcp_catalog.py` — MCP 服务目录
- `trace_store.py` — 执行追踪
- `openclaw_bridge_store.py` / `openclaw_audit_store.py`

多进程（uvicorn workers > 1）或并发请求同时写入同一 JSON 文件可能导致数据丢失或文件损坏。

## 改动范围
- `marsagent/utils/json_store.py`（新建）— 通用安全 JSON 存储基类
- 上述所有 `*_store.py` — 继承或使用基类

## 实现要点

### 1. 通用 JSON 存储基类
```python
import fcntl
import json
import tempfile
from pathlib import Path

class SafeJsonStore:
    def __init__(self, file_path: Path):
        self._path = file_path
        self._lock_path = file_path.with_suffix(".lock")

    def read(self) -> dict:
        if not self._path.exists():
            return {}
        with open(self._path, "r") as f:
            fcntl.flock(f, fcntl.LOCK_SH)  # 共享锁（读）
            try:
                return json.load(f)
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def write(self, data: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # 原子写入：先写临时文件，再 rename
        fd, tmp_path = tempfile.mkstemp(
            dir=self._path.parent, suffix=".tmp"
        )
        try:
            with open(fd, "w") as f:
                fcntl.flock(f, fcntl.LOCK_EX)  # 排他锁（写）
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self._path)  # 原子替换
        except:
            os.unlink(tmp_path)
            raise

    def update(self, updater: Callable[[dict], dict]) -> dict:
        """读-改-写 原子操作"""
        with open(self._lock_path, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self.read()
            data = updater(data)
            self.write(data)
            return data
```

### 2. 备份策略
- 每次写入前保留一个 `.bak` 文件
- 读取失败时尝试从 `.bak` 恢复

### 3. 迁移各 store
- 各 store 的 `_load()` / `_save()` 方法替换为 `SafeJsonStore` 调用
- 保持现有 API 不变

## 验收标准
- [ ] `SafeJsonStore` 有完整单元测试（并发读写、损坏恢复）
- [ ] 所有 `*_store.py` 使用安全读写
- [ ] 原子写入保证写失败不损坏原文件
- [ ] 并发测试（10 个协程同时写入）无数据丢失
- [ ] 现有测试通过
