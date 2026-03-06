# Task 39: 消息气泡复制按钮 + 代码块复制

## 背景

用户经常需要复制 AI 回复的内容（尤其是代码片段、SQL、表格数据），目前只能手动选中文本复制。

## 需要做的

### 1. 消息级复制按钮

每条 assistant 消息气泡右上角添加一个复制图标按钮（hover 时显示）：
- 点击后复制整条消息的纯文本内容到剪贴板
- 复制成功后图标短暂变为 ✓，1.5 秒后恢复

### 2. 实现位置

`frontend/src/app/chat/page.tsx` 中 assistant 消息渲染区域，在消息气泡的 `div` 上添加 `group` class，复制按钮用 `opacity-0 group-hover:opacity-100` 控制显隐。

### 3. 复制逻辑

```typescript
const copyToClipboard = async (text: string, msgId: string) => {
  await navigator.clipboard.writeText(text);
  setCopiedMsgId(msgId);
  setTimeout(() => setCopiedMsgId(""), 1500);
};
```

## 文件

- `frontend/src/app/chat/page.tsx`
- `frontend/src/components/icons.tsx` — 如需添加复制图标

## 验证

- hover 消息气泡时右上角出现复制按钮
- 点击后内容复制到剪贴板
- 复制成功有视觉反馈（✓ 图标）
