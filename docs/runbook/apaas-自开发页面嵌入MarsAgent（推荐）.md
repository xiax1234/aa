# 用 aPaaS「自开发页面」嵌入 MarsAgent（推荐）

> 依据《aPaaS平台前端自开发指南》：**自开发页面**是平台提供的正式扩展方式，比在**虚拟字段**里加载脚本更稳妥。虚拟字段主要做列表单元格展示，在里边动态插入 script 依赖渲染时机与生命周期，容易有兼容或重复加载问题；自开发页面是独立路由、独立页面，内嵌 iframe 或引入 embed.js 都更可控。

---

## 一、和虚拟字段方案对比

| 方式 | 说明 | 稳定性 |
|------|------|--------|
| **自开发页面** | 在 aPaaS 里新建一个「自开发页面」菜单，页面内容就是一个 iframe 或全屏聊天气泡 | ✅ 平台推荐，独立路由，不依赖列表/表单生命周期 |
| 虚拟字段 | 在列表虚拟字段的「自定义显示模版」里用 Vue mounted 注入 embed.js | ⚠️ 依赖列表渲染、多行可能重复执行，不如自开发页面稳 |
| 控制台粘贴 | 在浏览器 Console 里执行一段脚本加载气泡 | 仅临时测试用，刷新即失效 |

**结论**：要做成正式能力、长期挂在 aPaaS 里，优先用**自开发页面**。

---

## 二、自开发页面接入步骤（概要）

依据《aPaaS平台前端自开发指南》第 1 章「Web端自开发页面文档」：

1. **安装脚手架**  
   `npm install -g @x-apaas/x-apaas-cli`  
   并切换得帆私有源：  
   `npm config set registry https://registry.dfy.definesys.cn/repository/apaas-npm-group/`

2. **初始化自开发模块**  
   ```bash
   x-apaas-cli init apaas-custom-marsagent
   cd apaas-custom-marsagent
   x-apaas-cli install
   ```

3. **写一个只含 iframe 的页面**  
   在自开发工程里，把默认的 page.vue 改成：一个全屏的 iframe，`src` 指向 MarsAgent 对话页，例如：  
   `http://localhost:3000/chat?instance_id=4b1c652d5199`  
   （生产环境换成你们 MarsAgent 的前端地址和实例 ID。）

4. **配置路由**  
   在 `apaas.json` 的 `router` 里配置路由，例如 `apaas-custom-marsagent`，`meta.title` 可设为「项目管理智能体」。

5. **打包**  
   `x-apaas-cli build apaas-custom-marsagent`  
   得到 zip。

6. **上传到平台**  
   在 aPaaS **租户管理 → 自开发包** 中上传该 zip（类型选「Web 端自开发页面」）。

7. **应用内使用**  
   在需要使用的**应用**下：**高级设置** 里**开启自开发配置**；在**菜单**中**新增「自开发页面」**，并填写自开发包中配置的**路由**（如 `apaas-custom-marsagent`）。

完成后，该应用左侧菜单会出现「项目管理智能体」（或你设的 title），点击即打开整页 MarsAgent 对话，无需依赖虚拟字段或控制台。

---

## 三、page.vue 示例（仅 iframe）

在自开发工程的 `page.vue`（或你配置的入口组件）中，可写成：

```vue
<template>
  <div class="marsagent-page">
    <iframe
      :src="chatUrl"
      frameborder="0"
      style="width:100%;height:100vh;display:block;"
    />
  </div>
</template>

<script>
export default {
  name: 'ApaasCustomMarsagent',
  data() {
    return {
      chatUrl: 'http://localhost:3000/chat?instance_id=4b1c652d5199'
    }
  }
}
</script>

<style scoped>
.marsagent-page { width: 100%; height: 100vh; }
</style>
```

生产环境把 `chatUrl` 改成你们 MarsAgent 的前端地址和实例 ID 即可。

若希望在这一页里用**气泡**形态（右下角按钮 + 浮层），可以在该 page.vue 的 `mounted` 里动态插入我们提供的 `embed.js`（与虚拟字段里类似的逻辑），但页面本身是独立路由，只挂一次，不会出现多行重复注入的问题。

---

## 四、参考文档

- 你本地：《aPaaS平台前端自开发指南》— 第 1 章 Web端自开发页面、第 1.6 节 运行&打包、1.6.3 上传、1.6.4 应用内使用。
- 《列表页面、新增页面、详情页支持其他系统 iframe 嵌入…》：如需在列表/详情/新增页里嵌 iframe（含 OAuth/state 单点），再按该文档的 callback 与 state 设计做；仅「单独开一个 MarsAgent 页」时，上面自开发页面即可。

---

*文档创建于 2026-02-22，对应方案 B 的推荐实现方式。*
