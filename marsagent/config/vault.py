"""凭证管理：AES-256 加密存储和安全注入系统凭证。

支持：
- Fernet (AES-128-CBC) 对称加密
- 文件持久化（加密后的凭证写入磁盘）
- 密钥通过环境变量 MARS_VAULT_KEY 注入
- 自动迁移明文密码到加密存储

路径约定（不依赖进程 cwd）：
- 默认：项目根目录下的 config_data（由 marsagent 包根推导）
- MARS_CONFIG_DATA_DIR：覆盖配置数据根目录
- MARS_VAULT_FILE：覆盖凭证文件绝对路径（否则为 config_data/vault.enc）
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from marsagent.utils.exceptions import CredentialError
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


def get_config_data_dir() -> Path:
    """返回配置数据根目录（绝对路径，不依赖进程 cwd）。

    优先使用环境变量 MARS_CONFIG_DATA_DIR；否则为项目根下的 config_data
    （由 marsagent/config/vault.py 所在包根推导：config -> marsagent -> 项目根）。
    与 datasource_config 等模块共用同一基准，确保重启后从任意工作目录启动都能读到同一配置。
    """
    if os.environ.get("MARS_CONFIG_DATA_DIR"):
        return Path(os.environ["MARS_CONFIG_DATA_DIR"]).resolve()
    # 项目根：marsagent/config/vault.py -> parent=config, parent.parent=marsagent, parent.parent.parent=项目根
    return Path(__file__).resolve().parent.parent.parent / "config_data"


def _resolve_vault_paths() -> tuple[Path, Path]:
    """解析 Vault 目录与文件路径（绝对路径）。"""
    if os.environ.get("MARS_VAULT_FILE"):
        vault_file = Path(os.environ["MARS_VAULT_FILE"]).resolve()
        return vault_file.parent, vault_file
    config_data = get_config_data_dir()
    return config_data, config_data / "vault.enc"


VAULT_DIR, VAULT_FILE = _resolve_vault_paths()


def _derive_fernet_key(secret: str) -> bytes:
    """从任意长度的密钥派生出 Fernet 兼容的 32 字节 base64 key。

    使用 SHA-256 哈希确保密钥长度和随机性。
    """
    digest = hashlib.sha256(secret.encode()).digest()
    return base64.urlsafe_b64encode(digest)


class VaultManager:
    """凭证保险库管理器。

    使用 Fernet 对称加密（基于 AES-128-CBC + HMAC）存储凭证。
    凭证持久化到 VAULT_FILE（默认与 config_data 同基准，不依赖进程 cwd）。
    密钥优先从环境变量 MARS_VAULT_KEY 读取，否则使用 MARS_SECURITY__SECRET_KEY；
    MARS_VAULT_KEY 需在重启间保持稳定，否则已存 aPaaS 等密码无法解密。
    生产环境建议替换为 HashiCorp Vault / AWS Secrets Manager。
    """

    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}  # name -> encrypted_value
        self._fernet: Fernet | None = None
        self._initialized = False

    def _ensure_init(self) -> None:
        """延迟初始化，避免模块导入时的循环依赖。"""
        if self._initialized:
            return
        self._initialized = True
        self._init_encryption()
        self._load_from_file()

    def _init_encryption(self) -> None:
        """初始化加密引擎。优先使用 MARS_VAULT_KEY 环境变量。"""
        key = os.environ.get("MARS_VAULT_KEY", "")
        if not key:
            # 回退到 settings 中的 secret_key
            try:
                from marsagent.config.settings import settings
                key = settings.security.secret_key
            except Exception:
                key = "dev-secret-key-change-in-production"

        if not key:
            key = "dev-secret-key-change-in-production"
        if key == "dev-secret-key-change-in-production":
            logger.warning("vault_using_default_key", tip="请在生产环境设置 MARS_VAULT_KEY")

        fernet_key = _derive_fernet_key(key)
        self._fernet = Fernet(fernet_key)
        logger.info("vault_encryption_initialized")

    def _load_from_file(self) -> None:
        """从磁盘加载加密凭证。"""
        if not VAULT_FILE.exists():
            return
        try:
            data = json.loads(VAULT_FILE.read_text(encoding="utf-8"))
            self._credentials = data.get("credentials", {})
            logger.info("vault_loaded", count=len(self._credentials))
        except Exception as e:
            logger.warning("vault_load_failed", error=str(e))

    def _save_to_file(self) -> None:
        """持久化加密凭证到磁盘。"""
        VAULT_DIR.mkdir(exist_ok=True)
        data = {"credentials": self._credentials}
        VAULT_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.debug("vault_saved", count=len(self._credentials))

    def store_credential(self, name: str, value: str) -> None:
        """安全存储凭证（加密后持久化）。"""
        self._ensure_init()
        encrypted = self._fernet.encrypt(value.encode()).decode()
        self._credentials[name] = encrypted
        self._save_to_file()
        logger.info("credential_stored", name=name)

    def get_credential(self, name: str) -> str:
        """获取解密后的凭证。"""
        self._ensure_init()
        encrypted = self._credentials.get(name)
        if not encrypted:
            raise CredentialError(f"凭证 '{name}' 不存在")
        try:
            return self._fernet.decrypt(encrypted.encode()).decode()
        except InvalidToken as e:
            raise CredentialError(
                f"凭证 '{name}' 解密失败，可能密钥已变更"
            ) from e
        except Exception as e:
            raise CredentialError(f"凭证解密失败: {e}") from e

    def get_credential_or_default(self, name: str, default: str = "") -> str:
        """获取凭证，不存在时返回默认值。"""
        try:
            return self.get_credential(name)
        except CredentialError:
            return default

    def delete_credential(self, name: str) -> None:
        """删除凭证。"""
        self._ensure_init()
        if self._credentials.pop(name, None) is not None:
            self._save_to_file()
            logger.info("credential_deleted", name=name)

    def list_credentials(self) -> list[str]:
        """列出所有凭证名称（不暴露值）。"""
        self._ensure_init()
        return list(self._credentials.keys())

    def has_credential(self, name: str) -> bool:
        """检查凭证是否存在。"""
        self._ensure_init()
        return name in self._credentials

    def encrypt_value(self, value: str) -> str:
        """加密任意字符串值（用于外部调用）。"""
        self._ensure_init()
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt_value(self, encrypted: str) -> str:
        """解密任意字符串值。"""
        self._ensure_init()
        try:
            return self._fernet.decrypt(encrypted.encode()).decode()
        except Exception as e:
            raise CredentialError(f"解密失败: {e}") from e

    def migrate_plaintext_passwords(self, datasource_config_data: dict) -> dict:
        """迁移 datasources.json 中的明文密码到加密存储。

        处理 browser_systems 中的 password 字段：
        - 将明文密码存入 vault
        - 在配置中替换为 vault 引用 (password_ref)
        - 清除明文 password 字段

        Returns:
            修改后的配置字典（已清除明文密码）
        """
        self._ensure_init()
        modified = False

        # 迁移 browser_systems 的密码
        for sys_id, sys_data in datasource_config_data.get("browser_systems", {}).items():
            password = sys_data.get("password", "")
            if password and not sys_data.get("password_ref"):
                cred_name = f"browser_system:{sys_id}"
                self.store_credential(cred_name, password)
                sys_data["password_ref"] = cred_name
                sys_data["password"] = ""
                modified = True
                logger.info("password_migrated_to_vault", system_id=sys_id)

        # 迁移 apaas_systems 的密码
        for sys_id, sys_data in datasource_config_data.get("apaas_systems", {}).items():
            password = sys_data.get("password", "")
            if password and not sys_data.get("password_ref"):
                cred_name = f"apaas_system:{sys_id}"
                self.store_credential(cred_name, password)
                sys_data["password_ref"] = cred_name
                sys_data["password"] = ""
                modified = True
                logger.info("apaas_password_migrated_to_vault", system_id=sys_id)

        # 迁移 datasource connection_url 中的密码（如果包含明文密码）
        for ds_id, ds_data in datasource_config_data.get("datasources", {}).items():
            url = ds_data.get("connection_url", "")
            if "://" in url and "@" in url:
                # URL 格式: dialect://user:password@host/db
                # 将整个 connection_url 加密存储
                cred_name = f"datasource_url:{ds_id}"
                if not self.has_credential(cred_name):
                    self.store_credential(cred_name, url)
                    modified = True
                    logger.info("datasource_url_encrypted", ds_id=ds_id)

        if modified:
            self._save_to_file()

        return datasource_config_data

    def get_datasource_url(self, ds_id: str, fallback_url: str = "") -> str:
        """获取数据源的连接 URL（优先从 vault 解密）。"""
        cred_name = f"datasource_url:{ds_id}"
        if self.has_credential(cred_name):
            return self.get_credential(cred_name)
        return fallback_url

    def get_browser_password(self, system_id: str, fallback: str = "") -> str:
        """获取浏览器系统的密码（优先从 vault 解密）。"""
        cred_name = f"browser_system:{system_id}"
        if self.has_credential(cred_name):
            return self.get_credential(cred_name)
        return fallback

    def get_apaas_password(self, system_id: str, fallback: str = "") -> str:
        """获取 aPaaS 系统的密码（优先从 vault 解密）。"""
        cred_name = f"apaas_system:{system_id}"
        if self.has_credential(cred_name):
            return self.get_credential(cred_name)
        return fallback

    def get_apaas_client_secret(self, system_id: str, fallback: str = "") -> str:
        """获取 aPaaS 系统 client_secret（优先从 vault 解密）。"""
        cred_name = f"apaas_system_client_secret:{system_id}"
        if self.has_credential(cred_name):
            return self.get_credential(cred_name)
        return fallback


# 全局单例
vault = VaultManager()
