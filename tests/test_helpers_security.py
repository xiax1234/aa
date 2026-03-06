"""Security helpers tests: is_dangerous_sql and related (task-013)."""

import pytest

from marsagent.utils.helpers import is_dangerous_sql


class TestIsDangerousSql:
    """SQL 注入与危险语句检测。"""

    def test_safe_select_allowed(self):
        assert is_dangerous_sql("SELECT * FROM users WHERE id = 1") is False
        assert is_dangerous_sql("SELECT COUNT(*) FROM orders GROUP BY status") is False
        assert is_dangerous_sql("SELECT created_at FROM logs LIMIT 10") is False
        assert is_dangerous_sql("select * from t") is False

    def test_ddl_dcl_blocked(self):
        assert is_dangerous_sql("DROP TABLE users") is True
        assert is_dangerous_sql("DELETE FROM orders") is True
        assert is_dangerous_sql("INSERT INTO t VALUES (1)") is True
        assert is_dangerous_sql("UPDATE users SET x=1") is True
        assert is_dangerous_sql("TRUNCATE TABLE sales") is True
        assert is_dangerous_sql("ALTER TABLE t ADD c INT") is True
        assert is_dangerous_sql("CREATE TABLE t (id INT)") is True
        assert is_dangerous_sql("GRANT ALL ON *.* TO u") is True
        assert is_dangerous_sql("REVOKE SELECT ON db.* FROM u") is True
        assert is_dangerous_sql("REPLACE INTO t VALUES (1)") is True

    def test_load_and_outfile_blocked(self):
        assert is_dangerous_sql('LOAD DATA INFILE "/tmp/a" INTO TABLE t') is True
        assert is_dangerous_sql('SELECT * INTO OUTFILE "/tmp/b" FROM t') is True
        assert is_dangerous_sql("SELECT LOAD_FILE('/etc/passwd')") is True

    def test_call_exec_blocked(self):
        assert is_dangerous_sql("CALL sp_name()") is True
        assert is_dangerous_sql("EXEC sp_name") is True

    def test_benchmark_sleep_global_blocked(self):
        assert is_dangerous_sql("SELECT BENCHMARK(1000000, SHA1('x'))") is True
        assert is_dangerous_sql("SELECT SLEEP(10)") is True
        assert "SLEEP(" in "SELECT SLEEP(10)"
        assert is_dangerous_sql("SELECT @@GLOBAL.var") is True

    def test_multi_statement_blocked(self):
        assert is_dangerous_sql("SELECT 1; DROP TABLE users") is True
        assert is_dangerous_sql("SELECT a; SELECT b") is True

    def test_empty_or_whitespace(self):
        assert is_dangerous_sql("") is False
        assert is_dangerous_sql("   ") is False

    def test_comment_stripped_before_check(self):
        # 注释后首词为 SELECT 应视为安全
        assert is_dangerous_sql("-- foo\nSELECT * FROM t") is False
        # 注释后多语句仍应拦截
        assert is_dangerous_sql("SELECT 1; -- x\nDROP TABLE t") is True
