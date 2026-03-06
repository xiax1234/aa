# MarsAgent 自主迭代计划（2026-02-13）

## 1. 当前主要欠缺（按优先级）

1. 对话链路稳定性仍有断点风险  
   - WebSocket 在长任务阶段缺少明确活跃信号，前端容易误判断链。  
   - HTTP 回退若网络波动，可能长时间等待或失败体验不清晰。  

2. 图片/附件可访问性不一致  
   - 回复里包含 `localhost` 链接时，跨环境访问会打不开。  
   - 相对路径与绝对路径混用，前端无法统一预览。  

3. 接入层安全治理不完整  
   - 账号密码模式可用，但生产建议切换到 Token/OAuth + 最小权限账号。  
   - 凭据轮转、审计、失效处理缺少标准流程。  

4. 质量门禁不统一  
   - 前端全量 lint 存在大量历史告警/错误，影响“改完即验收”。  
   - 关键链路 E2E 自动化覆盖还不够系统化。  

## 2. 本轮已落地（已执行）

1. 后端 WebSocket 增强  
   - 文件：`/Users/mars/Vibe Coding/Cursor/MarsAgent/marsagent/main.py`  
   - 新增流式心跳机制（`heartbeat` 消息），降低前端误判“连接中断”。  
   - WebSocket 路径补齐 `attachments`、`agent_instance_id` 透传能力。  

2. 前端回退链路增强  
   - 文件：`/Users/mars/Vibe Coding/Cursor/MarsAgent/frontend/src/lib/api.ts`  
   - 增加统一请求超时、可重试策略（含网络异常和可重试 HTTP 状态码）。  
   - `sendMessage` 增加长任务超时与一次自动重试。  

3. 前端聊天体验增强  
   - 文件：`/Users/mars/Vibe Coding/Cursor/MarsAgent/frontend/src/app/chat/page.tsx`  
   - WebSocket 支持实例对话参数透传。  
   - 新增 `heartbeat` 消息处理，减少“空白等待”感知。  
   - 错误文案新增超时/网络异常可行动提示。  

4. 图片链接兼容增强  
   - 文件：`/Users/mars/Vibe Coding/Cursor/MarsAgent/frontend/src/components/MessageContent.tsx`  
   - 统一 URL 归一化：`localhost/127.0.0.1` 自动改写到当前 API 基址。  
   - `/uploads/*` 相对路径统一转可访问绝对地址。  

5. 回归测试补齐（关键链路）  
   - 文件：`/Users/mars/Vibe Coding/Cursor/MarsAgent/tests/test_api.py`  
   - 新增 WS 用例：校验实例参数/附件透传。  
   - 新增 WS 用例：校验慢任务期间确实发送 `heartbeat`。  

## 3. 下一阶段自主执行队列

### P0（本周）

1. 端到端恢复机制  
   - 前端增加“继续等待/立即重试”双按钮策略（WS->HTTP 回退后可控）。  
   - 后端增加会话级请求追踪 ID，前后端统一可观测。  

2. 安全基线升级  
   - aPaaS 接入改造为 Token 优先，账号密码为兼容模式。  
   - 增加凭据健康检查与过期告警字段。  

3. 前端质量门禁拆分  
   - 建立 `lint:changed`（仅检查改动文件）+ `lint:baseline`（历史债清理）。  

### P1（下周）

1. RAG 知识库体验  
   - 文档引用增加“可点击来源卡片 + 原文定位”。  
   - 图文答案模板标准化（步骤图、检查表、风险项）。  

2. 智能体配置体验  
   - 智能体创建页支持“一键套用场景模板”（低代码顾问、运维顾问、集成顾问）。  
   - 增加配置自检：缺知识库/缺 aPaaS 绑定时发布前拦截。  

### P2（两周内）

1. 评测闭环  
   - 建立低代码问答标准集，自动打分（准确性、引用率、可执行性）。  
   - 增加 UI 回归自动化（登录、创建智能体、对话、引用预览、异常恢复）。  

2. 运维面板  
   - 增加连接质量仪表（WS 成功率、回退率、平均响应时延）。  
   - 增加知识库索引健康度（chunk 数、失败率、最近更新时间）。  

## 4. 执行原则

1. 每次迭代必须“可验证”（至少 1 个自动化测试或脚本）。  
2. 每次迭代必须“可回退”（配置开关或兼容逻辑）。  
3. 每次迭代优先解决真实用户路径中的阻塞点。  
