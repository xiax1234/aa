# 在 aPaaS 业务线系统中嵌入「项目管理智能体」（方案 B）

本文说明如何在得帆 aPaaS 业务线系统页面中挂载 MarsAgent 的「项目管理智能体」。

---

## 推荐：用「自开发页面」接入（更稳妥）

依据《aPaaS平台前端自开发指南》，**自开发页面**是平台提供的正式扩展方式：独立路由、独立页面，内嵌 iframe 或引入聊天气泡脚本都更稳定。**虚拟字段**里加载脚本依赖列表渲染与生命周期，不如自开发页面稳妥。

**具体步骤与 page.vue 示例**见：[apaas-自开发页面嵌入MarsAgent（推荐）.md](apaas-自开发页面嵌入MarsAgent（推荐）.md)  
简要流程：`x-apaas-cli init` → 写一个仅含 iframe 的 page.vue（或在该页内引 embed.js）→ 打包 → 租户管理上传自开发包 → 应用高级设置开启自开发 → 菜单新增「自开发页面」并填路由。

下面为**不采用自开发页面时**的替代方式（聊天气泡脚本、虚拟字段、控制台临时测试）。

---

## 一、前置条件

1. **MarsAgent 已部署**，且前端可被 aPaaS 所在网络访问（同域或允许跨域嵌入，见下文）。
2. **aPaaS 业务线系统**地址（示例）：  
   `http://apaas-prod.definesys.cn:30679/app/account/login`  
   （账号由管理员分配，此处不记录密码。）
3. 已在 MarsAgent「我的智能体」中创建并发布**项目管理智能体**实例，并拿到其 **实例 ID**。

---

## 二、获取「项目管理智能体」实例 ID

1. 登录 MarsAgent 前端。
2. 进入 **我的智能体**，找到名称为「项目管理智能体」的实例（或你实际使用的名称）。
3. 打开该实例详情或「单实例对话」入口，浏览器地址栏中会带有 `instance_id=xxx`，其中的 `xxx` 即为 **实例 ID**。  
   或通过开放接口：`GET /api/v1/agent-instances?scope=my`（需登录），在返回列表中查找对应实例的 `id` 字段。

记下该 **实例 ID**，下面嵌入脚本会用到。

---

## 三、在 aPaaS 页面中接入聊天气泡

在需要展示「项目管理智能体」的 aPaaS 页面中（例如工作台、某个应用布局页），加入一行脚本引用即可。将下面代码中的两处占位符替换为实际值：

- **`<MarsAgent 前端地址>`**：你的 MarsAgent 前端访问地址，例如 `https://marsagent.your-company.com` 或 `http://192.168.1.100:3000`。
- **`<实例 ID>`**：上一步获取的项目管理智能体实例 ID。

```html
<script
  src="<MarsAgent 前端地址>/embed.js"
  data-instance-id="<实例 ID>"
></script>
```

**你当前可直接复制（本地 MarsAgent + 实例 4b1c652d5199）**：

```html
<script src="http://localhost:3000/embed.js" data-instance-id="4b1c652d5199"></script>
```

**示例**（MarsAgent 前端为 `https://marsagent.example.com`，实例 ID 为 `inst-pm-001`）：

```html
<script
  src="https://marsagent.example.com/embed.js"
  data-instance-id="inst-pm-001"
></script>
```

保存后发布/刷新 aPaaS 页面，右下角会出现聊天气泡按钮；点击即可在浮层中打开 MarsAgent 对话页，并自动使用「项目管理智能体」。

---

## 三之一、aPaaS 里怎么加这段脚本（得帆常见做法）

得帆 aPaaS 不同版本/租户入口可能不一样，下面几种里有一种通常能用。

### 方式 1：自定义页面 / 低代码页里加「HTML」或「富文本」组件

- 在 aPaaS 里新建或打开一个**自定义页面**（或低代码搭建页）。
- 拖入「**HTML**」「**富文本**」或「**嵌入/iframe**」类组件（名称可能叫「自定义 HTML」「脚本」「网页」等）。
- 在组件内容里**只放这一行**（不要外面再包一层 `<html>`）：
  ```html
  <script src="http://localhost:3000/embed.js" data-instance-id="4b1c652d5199"></script>
  ```
- 若组件只允许写「HTML  body 内容」、不允许写 `<script>`，可试下面这种（用 iframe 先测通再找能插 script 的入口）：
  ```html
  <iframe src="http://localhost:3000/chat?instance_id=4b1c652d5199" width="100%" height="600" style="border:none;"></iframe>
  ```
  这样是整块区域对话，不是右下角气泡，但能先确认 aPaaS 里能打开 MarsAgent。

### 方式 2：门户 / 工作台「脚本配置」或「页脚/头部脚本」

- 若你们 aPaaS 有**门户配置**、**工作台配置**、**站点设置**等，找「**自定义脚本**」「**页脚代码**」「**全局脚本**」之类。
- 把上面那一行 `<script src="..." data-instance-id="..."></script>` 粘贴进去保存，发布后全站或该门户下所有页面右下角都会出现气泡。

### 方式 3：先用本地 HTML 文件测气泡（不依赖 aPaaS）

在你自己电脑上建一个 `marsagent-embed-test.html`，内容如下，**双击用浏览器打开**（保证此时 MarsAgent 前端是 `http://localhost:3000` 且已启动）：

```html
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>MarsAgent 气泡测试</title>
</head>
<body>
  <p>页面任意内容，右下角应有聊天气泡。</p>
  <script src="http://localhost:3000/embed.js" data-instance-id="4b1c652d5199"></script>
</body>
</html>
```

能正常出现气泡并打开对话后，说明脚本没问题，再在 aPaaS 里找「能插入同样这行 script 的地方」即可。

### 方式 4：浏览器控制台临时测试（仅当前页、刷新就没了）

1. 打开 aPaaS 业务线系统页面（如工作台）。
2. 按 F12 打开开发者工具，切到 **Console（控制台）**。
3. 粘贴下面整段回车执行一次：

```javascript
(function(){
  var s = document.createElement('script');
  s.src = 'http://localhost:3000/embed.js';
  s.setAttribute('data-instance-id', '4b1c652d5199');
  document.body.appendChild(s);
})();
```

若右下角出现气泡，说明 aPaaS 页面环境允许加载该脚本；接下来只要在 aPaaS 里找到「能持久放这段 script 的配置」即可（对应上面方式 1 或 2）。

---

## 四、嵌入后行为说明

- **聊天气泡**：页面右下角固定显示一个圆形按钮，点击后展开/收起对话浮层。
- **浮层内容**：内嵌 MarsAgent 的 `/chat?instance_id=<实例 ID>` 页面；首次使用需在该浮层内**登录 MarsAgent**（与在 MarsAgent 本站登录一致）。
- **多轮对话**：登录后即可在浮层内正常与「项目管理智能体」多轮对话。

若希望 aPaaS 与 MarsAgent 免登（单点登录），需另行实现方案 A（API Key）或 SSO/embed token，参见 [marsagent-挂载到其他系统](../design/marsagent-挂载到其他系统.md)。

---

## 五、MarsAgent 前端允许被 aPaaS 嵌入

MarsAgent 前端已通过 **Content-Security-Policy: frame-ancestors** 允许被以下来源以 iframe/浮层方式嵌入：

- `http://apaas-prod.definesys.cn:30679`
- `https://apaas-prod.definesys.cn:30679`
- `http://apaas-prod.definesys.cn` / `https://apaas-prod.definesys.cn`
- 以及本地开发用的 `localhost` / `127.0.0.1`

若 aPaaS 部署在其他域名或端口，需在 MarsAgent 前端的 `frontend/next.config.mjs` 的 `headers` 中为该来源补充 `frame-ancestors` 配置后重新构建部署。

---

## 六、不指定实例（多智能体对话）

若省略 `data-instance-id`，嵌入的将是 MarsAgent 的**多智能体对话**页（由 Agent-Main 自动选智能体），而不是固定「项目管理智能体」：

```html
<script src="<MarsAgent 前端地址>/embed.js"></script>
```

---

*文档创建于 2026-02-22。*
