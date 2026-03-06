# Task 87: 工程 — OpenAPI 类型同步与前端 SDK 生成

## 方向
前后端集成 / 开发效率

## 优先级
P2

## 预估
1d

## 目标
基于 FastAPI 自动生成的 OpenAPI spec，生成前端 TypeScript SDK 和类型定义，确保前后端接口类型一致。

## 背景
- 后端 FastAPI 自带 OpenAPI 文档（`/docs`），但前端手写 API 调用，类型不同步
- 接口变更时前端容易遗漏更新
- 前端 `frontend/` 使用 Next.js 15 + TypeScript，适合自动生成类型

## 改动范围
- `scripts/generate-api-client.sh`（新建）
- `frontend/src/api/`（自动生成目录）
- `frontend/package.json`（添加 codegen 脚本）
- `.github/workflows/ci.yml`（可选：CI 中校验同步）

## 实现要点

### 1. OpenAPI spec 导出
```bash
# scripts/generate-api-client.sh
#!/bin/bash
# 1. 启动后端并导出 OpenAPI spec
uv run python -c "
from marsagent.main import app
import json
spec = app.openapi()
with open('openapi.json', 'w') as f:
    json.dump(spec, f, indent=2)
"

# 2. 使用 openapi-typescript 生成类型
cd frontend
npx openapi-typescript ../openapi.json -o src/api/schema.d.ts

# 3. 使用 openapi-fetch 生成 client
npx openapi-typescript-codegen --input ../openapi.json --output src/api/generated --client fetch
```

### 2. 前端使用方式
```typescript
import { ChatApi, DatasourceApi } from '@/api/generated';

const chatApi = new ChatApi();
const response = await chatApi.postApiV1Chat({ body: { message: "查询销售数据" } });
// response 自动有类型推导
```

### 3. CI 同步校验（可选）
在 CI 中对比生成的类型文件与仓库中的，不一致则报错提醒更新。

## 验收标准
- [ ] 一键生成前端 TypeScript 类型和 API client
- [ ] 生成的类型与后端 Pydantic model 一致
- [ ] 前端至少 1 个 API 调用改用生成的 client
- [ ] 文档说明如何在接口变更后重新生成
