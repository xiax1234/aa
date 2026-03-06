"""Vault credential encryption tests."""

import os
import json
import pytest
from pathlib import Path

from marsagent.config.vault import VaultManager, _derive_fernet_key


class TestDeriveKey:
    def test_deterministic(self):
        k1 = _derive_fernet_key("my-secret")
        k2 = _derive_fernet_key("my-secret")
        assert k1 == k2

    def test_different_secrets_give_different_keys(self):
        k1 = _derive_fernet_key("secret-a")
        k2 = _derive_fernet_key("secret-b")
        assert k1 != k2

    def test_key_is_url_safe_base64(self):
        key = _derive_fernet_key("test")
        assert isinstance(key, bytes)
        assert len(key) == 44  # 32 bytes base64-encoded


class TestVaultManager:
    def setup_method(self):
        os.environ["MARS_VAULT_KEY"] = "unit-test-key"
        self.vault = VaultManager()
        # Force init without file loading
        self.vault._initialized = True
        self.vault._init_encryption()
        self.vault._credentials = {}

    def test_store_and_retrieve(self):
        self.vault.store_credential("test-cred", "my-secret-value")
        result = self.vault.get_credential("test-cred")
        assert result == "my-secret-value"

    def test_encrypted_is_different_from_plaintext(self):
        self.vault.store_credential("cred1", "plaintext")
        encrypted = self.vault._credentials["cred1"]
        assert encrypted != "plaintext"
        assert len(encrypted) > len("plaintext")

    def test_get_nonexistent_raises(self):
        from marsagent.utils.exceptions import CredentialError
        with pytest.raises(CredentialError):
            self.vault.get_credential("nonexistent")

    def test_get_credential_or_default(self):
        result = self.vault.get_credential_or_default("missing", "default-val")
        assert result == "default-val"

    def test_delete_credential(self):
        self.vault.store_credential("to-delete", "value")
        self.vault.delete_credential("to-delete")
        assert not self.vault.has_credential("to-delete")

    def test_list_credentials(self):
        self.vault.store_credential("cred-a", "val-a")
        self.vault.store_credential("cred-b", "val-b")
        names = self.vault.list_credentials()
        assert "cred-a" in names
        assert "cred-b" in names

    def test_encrypt_decrypt_value(self):
        encrypted = self.vault.encrypt_value("hello")
        decrypted = self.vault.decrypt_value(encrypted)
        assert decrypted == "hello"

    def test_has_credential(self):
        assert self.vault.has_credential("x") is False
        self.vault.store_credential("x", "v")
        assert self.vault.has_credential("x") is True

    def test_file_persistence(self, tmp_dir):
        import marsagent.config.vault as vault_mod
        orig_file = vault_mod.VAULT_FILE
        orig_dir = vault_mod.VAULT_DIR
        try:
            vault_mod.VAULT_DIR = tmp_dir
            vault_mod.VAULT_FILE = tmp_dir / "vault.enc"

            v = VaultManager()
            v._initialized = True
            v._init_encryption()
            v._credentials = {}
            v.store_credential("persist-test", "secret")

            assert vault_mod.VAULT_FILE.exists()

            # New vault instance should load from file
            v2 = VaultManager()
            v2._initialized = True
            v2._init_encryption()
            v2._credentials = {}
            v2._load_from_file()
            assert v2.get_credential("persist-test") == "secret"
        finally:
            vault_mod.VAULT_FILE = orig_file
            vault_mod.VAULT_DIR = orig_dir

    def test_migrate_plaintext_passwords(self):
        config = {
            "browser_systems": {
                "erp": {
                    "id": "erp",
                    "name": "ERP",
                    "login_url": "https://erp.test.com",
                    "username": "admin",
                    "password": "erp-secret-123",
                }
            },
            "datasources": {
                "prod_db": {
                    "id": "prod_db",
                    "connection_url": "mysql+pymysql://root:password123@localhost/prod",
                }
            },
        }

        result = self.vault.migrate_plaintext_passwords(config)

        # Browser password should be cleared and ref added
        assert result["browser_systems"]["erp"]["password"] == ""
        assert result["browser_systems"]["erp"]["password_ref"] == "browser_system:erp"

        # Should be retrievable
        assert self.vault.get_browser_password("erp") == "erp-secret-123"
        assert self.vault.get_datasource_url("prod_db") == "mysql+pymysql://root:password123@localhost/prod"
