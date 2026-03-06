"""SandboxAgent 执行环境安全与资源限制测试（task-013）。"""

import os

import pytest

from marsagent.agents.sandbox_agent import (
    SANDBOX_ALLOWED_DIR_PREFIX,
    SANDBOX_DENIED_ATTRIBUTES,
    SANDBOX_TIMEOUT_SECONDS,
    SandboxAgent,
    _check_code_safety,
    _safe_open,
)


class TestSandboxConstants:
    """沙箱资源与访问白名单常量。"""

    def test_timeout_defined(self):
        assert SANDBOX_TIMEOUT_SECONDS == 60

    def test_allowed_dir_prefix(self):
        assert SANDBOX_ALLOWED_DIR_PREFIX == "/tmp"

    def test_denied_attributes_include_dangerous(self):
        assert "eval" in SANDBOX_DENIED_ATTRIBUTES
        assert "exec" in SANDBOX_DENIED_ATTRIBUTES
        assert "system" in SANDBOX_DENIED_ATTRIBUTES
        assert "popen" in SANDBOX_DENIED_ATTRIBUTES


class TestCheckCodeSafety:
    """AST 安全检查：禁止危险导入与调用。"""

    def test_safe_code_allowed(self):
        assert _check_code_safety("import pandas as pd; df = pd.DataFrame(); result = {'summary': 'ok'}") is None
        assert _check_code_safety("import numpy; x = numpy.array([1,2,3])") is None

    def test_forbidden_import_blocked(self):
        assert "禁止导入" in (_check_code_safety("import os") or "")
        assert "禁止导入" in (_check_code_safety("import subprocess") or "")
        assert "禁止导入" in (_check_code_safety("from pathlib import Path") or "")

    def test_dangerous_builtins_blocked(self):
        assert "禁止" in (_check_code_safety("eval('1+1')") or "")
        assert "禁止" in (_check_code_safety("exec('print(1)')") or "")
        assert "禁止" in (_check_code_safety("compile('1+1', '<s>', 'eval')") or "")

    def test_dangerous_attribute_blocked(self):
        assert "禁止" in (_check_code_safety("import os; os.system('ls')") or "")
        # 实际执行前 AST 会先拦 import os
        assert _check_code_safety("__import__('os')") is not None or "__import__" in str(
            _check_code_safety("x = __import__('os')") or ""
        )


class TestSafeOpen:
    """文件访问仅允许白名单目录。"""

    def test_tmp_allowed(self):
        if os.name == "nt" or not os.path.isdir("/tmp"):
            pytest.skip("requires /tmp directory (Unix)")
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", dir="/tmp", suffix=".txt", delete=False) as f:
            f.write("ok")
            path = f.name
        try:
            r = _safe_open(path)
            assert r.read() == "ok"
            r.close()
        finally:
            os.unlink(path)

    def test_etc_rejected(self):
        with pytest.raises(PermissionError):
            _safe_open("/etc/passwd")
        with pytest.raises(PermissionError):
            _safe_open("/etc/hosts")


@pytest.mark.asyncio
class TestSandboxAgentExecute:
    """沙箱执行：安全代码可运行，危险代码被拒。"""

    async def test_safe_code_runs(self):
        agent = SandboxAgent()
        result = await agent._execute_code(
            "result = {'summary': 'ok', 'data': [1,2,3]}\nchart_path = None",
            context={},
        )
        assert result["success"] is True
        assert result.get("result", {}).get("summary") == "ok"

    async def test_dangerous_import_blocks_execution(self):
        agent = SandboxAgent()
        result = await agent._execute_code("import os\nresult = {'summary': 'x'}", context={})
        assert result["success"] is False
        assert "禁止" in result.get("error", "")
        assert "os" in result.get("error", "")
