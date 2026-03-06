"""并发安全 JSON 文件存储。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any, Callable

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class SafeJsonStore:
    """文件锁 + 原子写 + 备份恢复。"""

    def __init__(self, file_path: Path):
        self._path = Path(file_path)
        self._lock_path = self._path.with_suffix(f"{self._path.suffix}.lock")
        self._bak_path = self._path.with_suffix(f"{self._path.suffix}.bak")
        self._mutex = RLock()

    def _ensure_parent(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def _acquire_file_lock(self, fp) -> None:
        try:
            import fcntl

            fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
        except Exception:
            # Windows/受限环境降级为进程内锁
            pass

    def _release_file_lock(self, fp) -> None:
        try:
            import fcntl

            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass

    def read(self, default: Any = None) -> Any:
        with self._mutex:
            self._ensure_parent()
            if not self._path.exists():
                return default
            try:
                return json.loads(self._path.read_text(encoding="utf-8"))
            except Exception as e:
                logger.warning("safe_json_store_read_failed_try_bak", path=str(self._path), error=str(e))
                if self._bak_path.exists():
                    try:
                        data = json.loads(self._bak_path.read_text(encoding="utf-8"))
                        # 尝试恢复主文件
                        self.write(data, keep_backup=False)
                        return data
                    except Exception as bak_err:
                        logger.warning("safe_json_store_read_bak_failed", path=str(self._bak_path), error=str(bak_err))
                return default

    def write(self, data: Any, *, keep_backup: bool = True) -> None:
        with self._mutex:
            self._ensure_parent()

            with self._lock_path.open("a+", encoding="utf-8") as lock_fp:
                self._acquire_file_lock(lock_fp)
                try:
                    if keep_backup and self._path.exists():
                        try:
                            self._bak_path.write_text(self._path.read_text(encoding="utf-8"), encoding="utf-8")
                        except Exception as e:
                            logger.warning("safe_json_store_backup_failed", path=str(self._bak_path), error=str(e))

                    fd, tmp_name = tempfile.mkstemp(
                        dir=str(self._path.parent),
                        prefix=f"{self._path.stem}.",
                        suffix=".tmp",
                    )
                    tmp_path = Path(tmp_name)
                    try:
                        with os.fdopen(fd, "w", encoding="utf-8") as fp:
                            json.dump(data, fp, ensure_ascii=False, indent=2, default=str)
                            fp.flush()
                            os.fsync(fp.fileno())
                        os.replace(tmp_path, self._path)
                    finally:
                        if tmp_path.exists():
                            try:
                                tmp_path.unlink()
                            except Exception:
                                pass
                finally:
                    self._release_file_lock(lock_fp)

    def update(self, updater: Callable[[Any], Any], default: Any = None) -> Any:
        with self._mutex:
            current = self.read(default=default)
            updated = updater(current)
            self.write(updated)
            return updated
