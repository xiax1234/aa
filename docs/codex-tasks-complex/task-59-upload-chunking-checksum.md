# Task-59: 上传分片与校验和

## 目标

在弱网/大文件场景提升上传稳定性，避免重复上传与静默损坏。

## 改动点

1. 客户端按固定大小切分分片，计算每片校验和与整体校验和。
2. 服务端校验分片并支持乱序重组，检测缺片/损坏并返回可重试策略。
3. 上传记录写入可观测性指标（分片失败率、重传次数、平均耗时）。

## 涉及文件

- `marsagent/routers/upload.py`
- `marsagent/services/upload_service.py`
- `marsagent/utils/checksum.py`
- `marsagent/utils/telemetry.py`
- `frontend/src/lib/upload.ts`
- `frontend/src/app/knowledge/upload/page.tsx`

## 验收标准

- 20MB 以上文件在 3 次网络中断后可续传完成。
- 服务端检测到分片校验失败时返回可重试提示。
- 监控面板能看到分片失败率与重传次数。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_upload.py
npm run test --prefix frontend
```
