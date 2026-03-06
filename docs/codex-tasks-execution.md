# Codex Tasks 执行记录

## 2026-02-20

- Task-51 MCP 能力缓存 TTL 与刷新策略
  - 代码位置: /Users/mars/.codex/worktrees/1e03/MarsAgent
  - 变更摘要:
    - MCP 能力缓存增加 TTL/失效刷新与强制刷新退避
    - MCP 工具调用失败时触发刷新并重试
    - Telemetry 增加缓存命中/未命中/过期刷新/强制刷新统计
    - 新增 tests/test_mcp_client.py 覆盖 TTL 命中与刷新
  - 测试: 未运行（需按任务要求执行 pytest）

- Task-52 MCP 调用熔断与重试策略
  - 代码位置: /Users/mars/.codex/worktrees/4bc6/MarsAgent
  - 变更摘要:
    - MCP 调用加入熔断器（错误率/连续失败阈值）与半开恢复
    - 可重试错误启用指数退避+抖动重试，失败返回清晰错误码
    - Telemetry 增加熔断状态与重试指标统计
    - 新增 tests/test_mcp_client.py 覆盖重试与熔断场景
  - 测试: 未运行（需按任务要求执行 pytest）

- Task-53 MCP 健康度面板与趋势
  - 代码位置: /Users/mars/.codex/worktrees/4f9b/MarsAgent
  - 变更摘要:
    - Telemetry 新增 MCP 调用记录与健康度聚合（成功率、P95、最近成功时间）
    - MCP API 新增 /api/v1/mcp-services/health，返回健康度、失败列表、延迟趋势
    - MCP 客户端调用记录接入 telemetry
    - 新增 tests/test_api.py 覆盖健康度与过滤逻辑
  - 阻塞: 前端目录为空（/Users/mars/.codex/worktrees/4f9b/MarsAgent/frontend 无页面文件），无法完成 MCP 页面 UI 变更
  - 测试: 未运行（需按任务要求执行 pytest）

- Task-54 MCP 工具 Schema 校验与参数净化
  - 代码位置: /Users/mars/.codex/worktrees/e462/MarsAgent
  - 变更摘要:
    - MCP 客户端增加输入参数 schema 校验、类型转换、默认值补全
    - 校验失败不会发起远端调用，并记录 schema 校验失败 telemetry
    - MCP agent 规范化路由输出 arguments（JSON 字符串转 dict）
    - 新增 tests/test_mcp_tool_schema.py 覆盖校验阻断与默认值/类型转换
  - 测试: 未运行（需按任务要求执行 pytest）

- Task-55 aPaaS 路由置信度与多路由回退
  - 代码位置: /Users/mars/.codex/worktrees/2038/MarsAgent
  - 变更摘要:
    - Planner 新增 aPaaS 路由评分（关键词/历史命中/绑定）与诊断信息输出
    - aPaaS 低置信度时启用双通道（aPaaS 主路径 + DB 轻量预检补充）
    - Planning tracer 输出 route_diagnostics 供 UI 展示
    - 新增 tests/test_planner_routing.py 覆盖低置信度双通道与高置信度单路
  - 测试: 未运行（环境缺少 pytest）

- Task-56 aPaaS 菜单语义匹配与排名
  - 代码位置: /Users/mars/.codex/worktrees/118b/MarsAgent
  - 变更摘要:
    - 新增菜单语义匹配器，融合相似度、别名、最近使用与反馈权重
    - aPaaS 菜单解析输出 Top-K 候选、置信度与来源，并在澄清/说明场景展示
    - 增加菜单反馈权重持久化写回（reports/apaas_menu_feedback.json）
    - 新增 tests/test_apaas_menu_matcher.py 覆盖权重与反馈持久化
  - 阻塞: frontend 目录为空（/Users/mars/.codex/worktrees/118b/MarsAgent/frontend 无前端源码），无法完成 AgentConfigForm 相关 UI 变更
  - 测试: 未运行（python 不可用）

- Task-57 aPaaS Schema 缓存与差异检测
  - 代码位置: /Users/mars/.codex/worktrees/1c8e/MarsAgent
  - 变更摘要:
    - aPaaS schema 缓存按 system+form 维度缓存，支持 TTL 失效与变更检测（fingerprint/version/updated）
    - schema 失效/命中/刷新/变更写入 telemetry 指标
    - APaaSClient 新增 get_form_schema_components，避免重复请求
    - 新增 tests/test_apaas_schema_cache.py 覆盖缓存命中与变更刷新
  - 测试: 未运行（python 不可用）

- Task-58 aPaaS 操作预检与权限守卫
  - 代码位置: /Users/mars/.codex/worktrees/dc92/MarsAgent
  - 变更摘要:
    - APaaSClient 新增写操作预检（表单存在/权限/系统可用）与 5 分钟缓存
    - 写操作前预检失败直接阻断，并记录可读错误与日志
    - telemetry 新增 aPaaS 预检指标统计
    - 新增 tests/test_apaas_preflight.py 覆盖预检缓存、权限失败与写操作阻断
  - 测试: 未运行（未执行 pytest）

- Task-59 上传分片与校验和
  - 代码位置: /Users/mars/.codex/worktrees/9a76/MarsAgent
  - 变更摘要:
    - /api/v1/upload 支持分片上传/续传，返回进度与完成信息
    - 分片会话加入 SHA256 校验，最终合并时校验不一致直接报错
    - /api/v1/knowledge/upload 支持分片上传并在完成后解析入库
    - 新增 tests/test_upload.py 与 tests/test_knowledge.py 覆盖分片与校验
  - 测试: 未运行（未执行 pytest）

- Task-60 上传错误分类与用户提示
  - 代码位置: /Users/mars/.codex/worktrees/2029/MarsAgent
  - 变更摘要:
    - 新增上传错误分类工具与 telemetry 统计（category/code/samples）
    - /api/v1/upload 与 /api/v1/knowledge/upload 返回结构化错误码/分类/提示
    - 新增 tests/test_upload_errors.py 覆盖格式错误与空内容错误统计
  - 阻塞: frontend 目录为空（/Users/mars/.codex/worktrees/2029/MarsAgent/frontend 无前端源码），无法更新前端错误提示映射
  - 测试: 未运行（未执行 pytest）

- Task-61 知识库上传幂等与去重
  - 代码位置: /Users/mars/.codex/worktrees/d60c/MarsAgent
  - 变更摘要:
    - 知识库上传新增内容指纹（content_hash/doc_fingerprint）与去重逻辑，重复内容直接复用索引
    - 新增 KnowledgeUploadResponse/KnowledgeDedupEntry 数据模型，上传响应包含去重状态与引用 ID
    - rag_agent 上传路径统一走去重逻辑，并在 metadata 回传 reference_id/replaced
    - 新增 tests/test_knowledge.py 覆盖去重命中与按来源替换场景
  - 测试: 未运行（pytest 不可用）
