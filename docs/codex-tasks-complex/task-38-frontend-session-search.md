# Task 38: 对话历史搜索与过滤

## 背景

当前左侧会话列表只能按时间排序浏览，没有搜索功能。用户积累大量对话后很难找到之前的对话。

## 需要做的

### 1. 会话列表搜索框

在左侧会话面板顶部（"新建对话"按钮下方）添加搜索输入框：
- 实时过滤：输入时按会话标题模糊匹配
- 清空按钮：输入框右侧 X 按钮
- 空状态：无匹配时显示"未找到相关对话"

### 2. 实现位置

`frontend/src/app/chat/page.tsx` 中会话面板部分（搜索 `sessions.map` 定位渲染区域）

### 3. 逻辑

```typescript
const [sessionFilter, setSessionFilter] = useState("");
const filteredSessions = sessionFilter.trim()
  ? sessions.filter(s => (s.title || "").toLowerCase().includes(sessionFilter.trim().toLowerCase()))
  : sessions;
```

然后把 `sessions.map(...)` 替换为 `filteredSessions.map(...)`。

## 文件

- `frontend/src/app/chat/page.tsx`

## 验证

- 输入关键词能实时过滤会话列表
- 清空搜索框恢复完整列表
- 无匹配时显示空状态提示
