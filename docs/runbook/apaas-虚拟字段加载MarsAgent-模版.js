/**
 * aPaaS 虚拟字段「自定义显示模版」— 加载 MarsAgent 聊天气泡
 *
 * 用法：在 aPaaS 添加虚拟字段 → 字段名称填 MarsAgent → 自定义显示模版里粘贴本段整段（从 var 到 return）
 * 按需改 baseUrl、instanceId。多行时脚本只会加载一次，右下角出现气泡；列表里每行有「打开对话」可点。
 *
 * 说明：虚拟字段内加载脚本依赖列表渲染与生命周期，不如「自开发页面」稳妥。推荐优先用自开发页面嵌入，
 * 见 docs/runbook/apaas-自开发页面嵌入MarsAgent（推荐）.md
 */
var componentOptions = {
  language: 'Vue',
  template: `
    <div class="marsagent-field" style="display:inline-flex;align-items:center;gap:6px;">
      <span style="color:#666;">MarsAgent</span>
      <button type="button" @click="openChat" style="padding:4px 10px;font-size:12px;border:1px solid #2563eb;color:#2563eb;background:#fff;border-radius:6px;cursor:pointer;">打开对话</button>
    </div>
  `,
  data() {
    return {
      instanceId: '4b1c652d5199',
      baseUrl: 'http://localhost:3000'
    };
  },
  created() {},
  mounted() {
    if (document.getElementById('marsagent-embed-btn')) return;
    var s = document.createElement('script');
    s.src = this.baseUrl + '/embed.js';
    s.setAttribute('data-instance-id', this.instanceId);
    document.body.appendChild(s);
  },
  methods: {
    openChat() {
      var btn = document.getElementById('marsagent-embed-btn');
      if (btn) btn.click();
    }
  }
};
return componentOptions;
