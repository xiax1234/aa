# Vault 凭证持久化 Runbook

## 目的

aPaaS 等系统密码经 Vault 加密后写入 `vault.enc`。重启后端后仍能使用已存凭证，无需重新输入密码。需保证：**凭证文件路径不依赖进程 cwd**，且 **加密密钥在重启间保持稳定**。

## 路径（不依赖 cwd）

- **默认**：项目根目录下的 `config_data`（由 `marsagent` 包位置推导），与数据源配置等共用。
- **MARS_CONFIG_DATA_DIR**：覆盖配置数据根目录（绝对路径），所有 `config_data` 下的文件（含 `datasources.json`、`vault.enc`）均基于此目录。
- **MARS_VAULT_FILE**：覆盖凭证文件绝对路径；未设置时为 `MARS_CONFIG_DATA_DIR/vault.enc`（或默认 config_data 下的 `vault.enc`）。

无论从何工作目录启动后端，只要上述环境变量一致，都会读写同一 `vault.enc`。

## 加密密钥（必须稳定）

- **MARS_VAULT_KEY**：用于本地 `vault.enc` 的 Fernet 加解密。
- **要求**：在重启间必须保持**不变**。若密钥变更，已存的 aPaaS 等密码将无法解密，表现为「未配置密码」或测试连接失败。
- 未设置时回退到 `MARS_SECURITY__SECRET_KEY`；生产环境建议显式设置 `MARS_VAULT_KEY` 并妥善保管，且不要随部署随机轮换（除非已清空或迁移凭证）。

## 验收要点

1. 配置 aPaaS 并保存密码后，重启后端，对该系统执行「测试连接」仍成功。
2. 从不同 cwd 启动（如 `python -m marsagent.main` 与 `cd /tmp && python /path/to/marsagent/main.py`）时，若未设置 `MARS_CONFIG_DATA_DIR`/`MARS_VAULT_FILE`，应使用同一项目根下的 `config_data/vault.enc`。
