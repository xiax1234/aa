# Task 78: 安全 — Docker Compose 密码外置与 Secrets 管理

## 方向
安全加固

## 优先级
P0

## 预估
0.5d

## 目标
消除 `docker-compose.yml` 中明文密码，改用环境变量或 Docker Secrets 注入。

## 背景
当前 `docker/docker-compose.yml` 中 MySQL root 密码 `root`、用户密码 `marsagent2026` 直接硬编码在 YAML 中。代码提交到仓库后密码暴露。

## 改动范围
- `docker/docker-compose.yml`
- `docker/.env.docker`（新建，docker compose 专用环境变量文件）
- `.gitignore`（排除 `docker/.env.docker`）
- `docker/.env.docker.example`（新建，示例文件）

## 实现要点

### 1. 环境变量替换硬编码
```yaml
services:
  mysql:
    environment:
      MYSQL_ROOT_PASSWORD: ${MYSQL_ROOT_PASSWORD}
      MYSQL_DATABASE: ${MYSQL_DATABASE:-marsagent}
      MYSQL_USER: ${MYSQL_USER:-marsagent}
      MYSQL_PASSWORD: ${MYSQL_PASSWORD}
```

### 2. 创建 docker/.env.docker.example
```env
MYSQL_ROOT_PASSWORD=change-me-root
MYSQL_USER=marsagent
MYSQL_PASSWORD=change-me-password
MYSQL_DATABASE=marsagent
```

### 3. 移除过时的 Compose version 字段
- 删除 `version: "3.9"` — 新版 Docker Compose 已不需要

### 4. 补充 backend 健康检查
```yaml
backend:
  healthcheck:
    test: ["CMD", "curl", "-f", "http://localhost:8000/api/v1/system/health"]
    interval: 30s
    timeout: 10s
    retries: 3
    start_period: 30s
```

### 5. 添加资源限制
```yaml
backend:
  deploy:
    resources:
      limits:
        cpus: '2.0'
        memory: 4G
```

## 验收标准
- [ ] `docker-compose.yml` 中无任何明文密码
- [ ] `docker/.env.docker.example` 存在且有说明
- [ ] `docker/.env.docker` 在 `.gitignore` 中
- [ ] backend 有 healthcheck 配置
- [ ] `docker compose config` 命令能正确解析
