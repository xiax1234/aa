# MarsAgent - 企业级多智能体数据分析平台

> 通过自然语言驱动多个 AI 智能体协同工作，实现多源数据接入、智能分析、可视化输出和自动化报告。

---

## 核心能力

| 智能体 | 能力 | 数据源 |
|--------|------|--------|
| **DB Agent** | 自然语言查询数据库，生成 SQL 并可视化 | MySQL / PostgreSQL / Oracle / SQL Server |
| **Browser Agent** | 操作浏览器登录老系统，自动抓取数据 | 任意 Web 系统 |
| **MCP Agent** | 调用多个 MCP 服务获取和分析数据 | MCP Server |
| **RAG Agent** | 知识库检索，文档问答 | PDF / Word / Markdown |
| **File Agent** | 解析 Excel / CSV / PDF 文件并分析 | 本地文件 |
| **API Agent** | 调用 REST / GraphQL 接口获取数据 | HTTP API |
| **Sandbox Agent** | 安全沙箱中执行 Python 数据分析代码 | 代码执行 |
| **Report Agent** | 自动生成带图表的分析报告 | PDF / HTML |
| **Data Clean Agent** | 多源数据清洗、对齐、标准化 | 内部数据 |
| **Notification Agent** | 定时任务、告警推送 | 邮件 / 企微 / 钉钉 |
| **aPaaS Agent** | 低代码平台单据查询与 CRUD | 得帆云等 aPaaS 系统 |
| **Lowcode / Image / Video / OpenClaw / Composite** | 低代码搭建、文生图/视频、老系统对接、多能力综合调度 | 知识库 / aPaaS / OpenClaw 等 |

**Agent-Main** 作为编排主控，智能拆解用户任务，自动选择和调度子智能体，组合多源结果并输出。

---

## 技术栈

- **编排**: LangGraph (状态图引擎)
- **后端**: Python 3.11+ / FastAPI
- **前端**: Next.js 15 / React / TypeScript / Tailwind CSS
- **LLM**: OpenAI GPT / Claude / DeepSeek / Qwen (可切换)
- **协议**: MCP (工具调用) + A2A (智能体通信)
- **浏览器**: Playwright
- **存储**: Redis + ChromaDB + 多关系型数据库
- **部署**: Docker Compose / Kubernetes

---

## 快速开始

### 环境要求

- Python >= 3.11
- Node.js >= 20
- Docker & Docker Compose
- Redis

### 安装

```bash
# 克隆项目
git clone <repo-url> && cd MarsAgent

# 后端依赖
pip install -r requirements.txt

# 前端依赖
cd frontend && npm install && cd ..

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入你的 LLM API Key 和数据源配置
```

### 启动

```bash
# Docker Compose 一键启动
docker compose up -d

# 或分别启动
# 后端
uvicorn marsagent.main:app --reload --port 8000

# 前端
cd frontend && npm run dev
```

### 访问

- Web UI: http://localhost:3000
- API 文档: http://localhost:8000/docs
- 健康检查: http://localhost:8000/api/v1/system/health

---

## 项目结构

```
MarsAgent/
├── marsagent/          # Python 后端（core 编排 / agents 智能体 / routers API / config 存储 / models / tools / services / utils）
├── frontend/           # Next.js 前端（src/app 页面 / components / lib）
├── tests/              # 测试
├── docs/               # 项目文档（含 codex-tasks、design、runbook、skills）
├── scripts/            # 脚本与运维（回归、质量、E2E、迁移等）
├── docker/             # Docker 与部署
├── solution/           # 产品/方案文档
├── reports/            # 测试与质量报告
└── 其他                # config_data、uploads、apaas-data-query、mcp_servers、website 等
```

完整目录说明与各子目录职责见 **[项目结构](docs/项目结构.md)**。

---

## 文档

- [系统功能说明](docs/系统功能说明.md) - 系统能做什么、有哪些入口、关键用户路径
- [当前问题清单](docs/当前问题清单.md) - 已知问题与差距汇总（按类别与优先级）
- [项目结构](docs/项目结构.md) - 工程目录结构说明与规整
- [待办任务](docs/tasks/README.md) / [已完成任务](docs/tasks-done/README.md) - 任务与问题闭环
- [架构设计](docs/architecture.md) - 系统架构、编排流程、智能体通信机制
- [开发规范](docs/development-guide.md) - 编码标准、命名规范、安全要求
- [开发任务](docs/task-plan.md) - 完整的开发任务分解和里程碑计划

---

## License

MIT
