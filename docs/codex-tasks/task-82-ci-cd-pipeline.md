# Task 82: 工程 — CI/CD 流水线搭建

## 方向
工程基础设施

## 优先级
P1

## 预估
1d

## 目标
建立自动化 CI/CD 流水线，在每次 push / PR 时自动执行 lint、test、build，防止低质量代码合入。

## 背景
当前项目无 GitHub Actions / GitLab CI 配置，所有质量检查依赖手动执行 `run_tests.sh`。缺少自动化门禁导致：
- 代码风格不一致
- 测试通过率无法持续保障
- Docker 镜像构建问题发现滞后

## 改动范围
- `.github/workflows/ci.yml`（新建）
- `.github/workflows/docker-build.yml`（新建）
- `.pre-commit-config.yaml`（新建）
- `pyproject.toml`（补充 pre-commit 配置）

## 实现要点

### 1. CI 流水线 `.github/workflows/ci.yml`
```yaml
name: CI
on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --frozen
      - run: uv run ruff check marsagent/ tests/
      - run: uv run ruff format --check marsagent/ tests/

  test:
    runs-on: ubuntu-latest
    needs: lint
    services:
      mysql:
        image: mysql:8.0
        env:
          MYSQL_ROOT_PASSWORD: test
          MYSQL_DATABASE: marsagent_test
        ports: ["3306:3306"]
        options: --health-cmd="mysqladmin ping" --health-interval=10s
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --frozen
      - run: uv run pytest tests/ -x -q --tb=short --cov=marsagent --cov-report=xml
      - uses: codecov/codecov-action@v4
        with:
          file: coverage.xml

  import-check:
    runs-on: ubuntu-latest
    needs: lint
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - run: uv sync --frozen
      - run: uv run python -c "import marsagent.main"
```

### 2. Docker 构建检查
```yaml
name: Docker Build
on:
  push:
    paths: ['docker/**', 'requirements.txt', 'pyproject.toml']

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: docker build -f docker/Dockerfile.backend -t marsagent:ci .
```

### 3. Pre-commit Hooks
```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.9.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
```

## 验收标准
- [ ] push 到 main/develop 自动触发 CI
- [ ] PR 必须通过 lint + test 才能合并
- [ ] Docker 构建在 docker/ 变更时自动检查
- [ ] pre-commit 本地可用（`pre-commit install`）
- [ ] CI 耗时 < 5 分钟
