# Task 29: db_agent SQL 注入防护增强

> 优先级: P2 | 类型: 安全加固 | 预计改动: 1 个文件

## 目标

扩展 `is_dangerous_sql` 的黑名单，覆盖 `LOAD DATA`、`INTO OUTFILE`、`CALL`、`GRANT` 等遗漏的危险语句。

## 改动清单

### 修改 `marsagent/utils/helpers.py` — `is_dangerous_sql`

找到当前的黑名单关键词列表，扩展为：

```python
def is_dangerous_sql(sql: str) -> bool:
    """检查 SQL 是否包含危险操作。"""
    if not sql or not sql.strip():
        return False

    normalized = sql.upper().strip()
    # 去除注释
    normalized = re.sub(r"--.*$", "", normalized, flags=re.MULTILINE)
    normalized = re.sub(r"/\*.*?\*/", "", normalized, flags=re.DOTALL)
    normalized = normalized.strip()

    # 危险关键词（必须在语句开头或分号后出现）
    dangerous_prefixes = (
        "INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE",
        "ALTER", "CREATE", "RENAME",
        "GRANT", "REVOKE",
        "CALL", "EXEC", "EXECUTE",
        "SET",  # SET GLOBAL 等
        "LOAD",  # LOAD DATA INFILE
        "REPLACE",  # REPLACE INTO
    )

    # 检查每条语句（分号分隔）
    statements = [s.strip() for s in normalized.split(";") if s.strip()]
    for stmt in statements:
        first_word = stmt.split()[0] if stmt.split() else ""
        if first_word in dangerous_prefixes:
            return True

    # 危险子串（可能出现在 SELECT 中）
    dangerous_substrings = (
        "INTO OUTFILE",
        "INTO DUMPFILE",
        "LOAD DATA",
        "LOAD_FILE(",
        "BENCHMARK(",
        "SLEEP(",
        "@@GLOBAL",
        "INFORMATION_SCHEMA.USER_PRIVILEGES",
    )
    for sub in dangerous_substrings:
        if sub in normalized:
            return True

    # 多语句检测：如果有分号且分号后还有内容，拒绝
    # （防止 SELECT 1; DROP TABLE xxx）
    if ";" in normalized:
        parts = [p.strip() for p in normalized.split(";") if p.strip()]
        if len(parts) > 1:
            return True

    return False
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

额外验证：
```python
python3 -c "
from marsagent.utils.helpers import is_dangerous_sql
# 应该返回 True
assert is_dangerous_sql('LOAD DATA INFILE \"/tmp/a\" INTO TABLE t')
assert is_dangerous_sql('SELECT * INTO OUTFILE \"/tmp/b\" FROM t')
assert is_dangerous_sql('CALL sp_name()')
assert is_dangerous_sql('GRANT ALL ON *.* TO user')
assert is_dangerous_sql('SELECT 1; DROP TABLE users')
assert is_dangerous_sql('SELECT BENCHMARK(1000000, SHA1(\"test\"))')
assert is_dangerous_sql('SELECT SLEEP(10)')
# 应该返回 False
assert not is_dangerous_sql('SELECT * FROM users WHERE id = 1')
assert not is_dangerous_sql('SELECT COUNT(*) FROM orders GROUP BY status')
assert not is_dangerous_sql('SELECT created_at FROM logs LIMIT 10')
print('All checks passed')
"
```

## 注意事项

- `SET` 被加入黑名单，但 `SET` 在某些 ORM 生成的 SQL 中可能出现（如 `SET NAMES utf8`）。当前场景下 db_agent 只生成 SELECT，不需要 SET
- 多语句检测（分号后有内容）是最后一道防线
- `REPLACE INTO` 也是写操作，需要拦截
- 不改变函数签名，只扩展检测范围
