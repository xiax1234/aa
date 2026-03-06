# Task 37: 前端 Markdown 渲染增强 — 支持代码块、加粗、列表

## 背景

当前 `MessageContent.tsx` 只处理了表格、图片和链接的渲染，不支持：
- 代码块（\`\`\`python ... \`\`\`）
- 行内代码（\`code\`）
- 加粗（**text**）
- 斜体（*text*）
- 有序/无序列表
- 标题（### 等）

后端返回的分析摘要和代码建议经常包含这些格式，目前全部以纯文本展示。

## 需要做的

### 方案：引入轻量 Markdown 渲染库

推荐使用 `react-markdown` + `remark-gfm`（支持 GFM 表格、删除线等），替换当前手写的解析逻辑。

### 具体步骤

1. 安装依赖：
```bash
cd frontend && npm install react-markdown remark-gfm
```

2. 重写 `MessageContent.tsx`：
   - 用 `<ReactMarkdown>` 替换手写的 `parseContentBlocks`
   - 自定义 `components` 渲染器：
     - `table/thead/tbody/tr/th/td` — 保持现有表格样式
     - `code` — 区分行内代码和代码块，代码块加语法高亮背景
     - `a` — 保持现有链接样式（蓝色、新窗口打开）
     - `img` — 保持现有图片样式（可点击放大）
   - 保留 `normalizeUrl()` 逻辑用于图片和链接 URL 处理

3. 保持向后兼容：
   - 现有表格渲染样式不变
   - 现有链接行为不变（新窗口打开）

## 文件

- `frontend/src/components/MessageContent.tsx` — 主要重写
- `frontend/package.json` — 新增依赖

## 样式要求

- 代码块：深色背景 + 圆角 + 左侧语言标签 + 复制按钮
- 行内代码：灰色背景 + 小圆角
- 列表：正常缩进，有序列表用数字
- 标题：适当字号，不要太大（消息气泡内）
- 加粗/斜体：正常渲染

## 验证

- 后端返回含代码块的消息能正确渲染
- 表格渲染样式与当前一致
- 链接仍然新窗口打开
- 图片仍然可点击放大
