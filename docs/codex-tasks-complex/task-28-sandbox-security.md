# Task 28: sandbox_agent 执行环境收紧

> 优先级: P2 | 类型: 安全加固 | 预计改动: 1 个文件

## 目标

sandbox_agent 的 `_execute_code` 收紧 `__builtins__` 为白名单，AST 检查 import 语句只允许安全模块，防止任意代码执行。

## 问题现状

当前 `exec(code, {"__builtins__": __builtins__}, local_vars)` 传入了完整的 `__builtins__`，用户可以：
- `import os; os.system("rm -rf /")`
- `import subprocess; subprocess.run(...)`
- `open("/etc/passwd").read()`
- `__import__("importlib").import_module("shutil").rmtree("/")`

## 改动清单

### 修改 `marsagent/agents/sandbox_agent.py`

**1) 新增白名单常量**（在文件顶部）：

```python
import ast

# 允许 import 的模块白名单
_ALLOWED_MODULES = frozenset({
    "pandas", "pd",
    "numpy", "np",
    "matplotlib", "matplotlib.pyplot", "plt",
    "json", "datetime", "math", "statistics",
    "collections", "re", "itertools", "functools",
    "decimal", "fractions", "operator",
    "typing", "dataclasses",
})

# 受限的 __builtins__ 白名单
_SAFE_BUILTINS = {
    "print": print, "len": len, "range": range, "enumerate": enumerate,
    "zip": zip, "map": map, "filter": filter, "sorted": sorted,
    "reversed": reversed, "min": min, "max": max, "sum": sum,
    "abs": abs, "round": round, "pow": pow, "divmod": divmod,
    "int": int, "float": float, "str": str, "bool": bool,
    "list": list, "dict": dict, "set": set, "tuple": tuple,
    "frozenset": frozenset, "bytes": bytes, "bytearray": bytearray,
    "type": type, "isinstance": isinstance, "issubclass": issubclass,
    "hasattr": hasattr, "getattr": getattr, "setattr": setattr,
    "callable": callable, "repr": repr, "format": format,
    "id": id, "hash": hash, "iter": iter, "next": next,
    "slice": slice, "property": property, "staticmethod": staticmethod,
    "classmethod": classmethod, "super": super,
    "True": True, "False": False, "None": None,
    "Exception": Exception, "ValueError": ValueError,
    "TypeError": TypeError, "KeyError": KeyError,
    "IndexError": IndexError, "AttributeError": AttributeError,
    "StopIteration": StopIteration, "RuntimeError": RuntimeError,
    "ZeroDivisionError": ZeroDivisionError,
    "__import__": None,  # 显式禁止
}
```

**2) 新增 AST 安全检查函数**：

```python
def _check_code_safety(code: str) -> str | None:
    """AST 检查代码安全性。返回 None 表示安全，否则返回错误描述。"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None  # 语法错误让 exec 自己报

    for node in ast.walk(tree):
        # 检查 import 语句
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name.split(".")[0]
                if mod not in _ALLOWED_MODULES:
                    return f"禁止导入模块: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod = node.module.split(".")[0]
                if mod not in _ALLOWED_MODULES:
                    return f"禁止导入模块: {node.module}"
        # 检查 __import__ 调用
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "__import__":
                return "禁止使用 __import__()"
            if isinstance(func, ast.Attribute) and func.attr in ("system", "popen", "exec", "eval"):
                return f"禁止调用危险函数: {func.attr}"
        # 检查 open() 调用的路径参数
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            # 允许 open，但在运行时限制路径（见下方 _safe_open）
            pass

    return None
```

**3) 新增受限的 open 函数**：

```python
def _safe_open(path, mode="r", *args, **kwargs):
    """只允许 /tmp 下的文件操作。"""
    import os
    abs_path = os.path.abspath(str(path))
    if not abs_path.startswith("/tmp"):
        raise PermissionError(f"只允许访问 /tmp 目录，拒绝: {path}")
    if any(m in str(mode) for m in ("w", "a", "x")) and not abs_path.startswith("/tmp"):
        raise PermissionError(f"只允许写入 /tmp 目录，拒绝: {path}")
    return open(path, mode, *args, **kwargs)
```

**4) 修改 `_execute_code` 方法**：

在 exec 之前增加安全检查，替换 builtins：

```python
async def _execute_code(self, code: str, context: dict | None = None) -> dict[str, Any]:
    # 安全检查
    safety_error = _check_code_safety(code)
    if safety_error:
        return {"success": False, "error": f"代码安全检查未通过: {safety_error}"}

    stdout_capture = io.StringIO()
    local_vars: dict[str, Any] = {}

    if context:
        local_vars["context_data"] = context
        local_vars["previous_query_rows"] = context.get("previous_query_rows", [])
        local_vars["previous_query_data"] = context.get("previous_query_data", {})

    # 构建受限的全局命名空间
    safe_builtins = dict(_SAFE_BUILTINS)
    safe_builtins["open"] = _safe_open
    safe_globals = {"__builtins__": safe_builtins}

    try:
        loop = asyncio.get_event_loop()

        def _run():
            old_stdout = sys.stdout
            sys.stdout = stdout_capture
            try:
                # 预导入白名单模块到 local_vars
                import pandas as pd
                import numpy as np
                local_vars["pd"] = pd
                local_vars["pandas"] = pd
                local_vars["np"] = np
                local_vars["numpy"] = np
                try:
                    import matplotlib
                    matplotlib.use("Agg")
                    import matplotlib.pyplot as plt
                    local_vars["plt"] = plt
                    local_vars["matplotlib"] = matplotlib
                except ImportError:
                    pass
                import json as _json, datetime as _dt, math as _math
                import statistics as _stats, collections as _collections, re as _re
                local_vars["json"] = _json
                local_vars["datetime"] = _dt
                local_vars["math"] = _math
                local_vars["statistics"] = _stats
                local_vars["collections"] = _collections
                local_vars["re"] = _re

                exec(code, safe_globals, local_vars)
            finally:
                sys.stdout = old_stdout

        await asyncio.wait_for(
            loop.run_in_executor(None, _run),
            timeout=60,
        )
        # ... 后续结果处理不变 ...
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：
```python
# 应该被拦截
code1 = "import os; os.system('ls')"
# 应该被拦截
code2 = "__import__('subprocess').run(['ls'])"
# 应该正常执行
code3 = "import pandas as pd; df = pd.DataFrame({'a': [1,2,3]}); result = {'summary': str(len(df))}"
```

## 注意事项

- 白名单模块预导入到 local_vars，代码中 `import pandas` 仍然能用（AST 检查通过后 exec 时从 local_vars 取）
- `__import__` 在 safe_builtins 中设为 None，彻底禁止动态导入
- `open` 替换为 `_safe_open`，只允许 `/tmp` 路径
- 不影响 `_generate_code` 和 `_fix_code`（它们调用 LLM，不执行用户代码）
