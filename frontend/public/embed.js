/**
 * MarsAgent 嵌入脚本（方案 B 聊天气泡）
 * 在第三方页面引入后，右下角显示聊天气泡，点击打开浮层对话。
 * 若未传 data-instance-id，会请求服务端「默认打开」配置；若有配置则打开该实例，否则为多智能体对话。
 */
(function () {
  "use strict";

  var script = document.currentScript;
  if (!script) return;

  var base = (script.src || "").replace(/\/embed\.js(\?.*)?$/, "") || window.location.origin;
  var instanceId = (script.getAttribute("data-instance-id") || "").trim();

  /** 请求默认实例时用后端 API 地址：开发态前端 3000、后端 8000，同源时用 base。支持 data-api-base 覆盖。 */
  function getApiBase() {
    var attr = (script.getAttribute("data-api-base") || "").trim();
    if (attr) return attr.replace(/\/+$/, "");
    try {
      var u = new URL(base);
      if (u.port === "3000") return u.protocol + "//" + u.hostname + ":8000";
    } catch (e) {}
    return base;
  }

  function run(instanceId) {
  var chatPath = instanceId ? "/chat?instance_id=" + encodeURIComponent(instanceId) : "/chat";
  var iframeSrc = base + chatPath;

  var buttonLabel = instanceId ? "智能体对话" : "MarsAgent";

  var style = document.createElement("style");
  style.textContent =
    "#marsagent-embed-btn{" +
    "position:fixed;bottom:24px;right:24px;z-index:999998;" +
    "width:56px;height:56px;border-radius:50%;border:none;cursor:pointer;box-shadow:0 4px 12px rgba(0,0,0,.15);" +
    "background:linear-gradient(135deg,#2563eb,#1d4ed8);color:#fff;font-size:24px;line-height:1;display:flex;align-items:center;justify-content:center;" +
    "}#marsagent-embed-btn:hover{opacity:.9;transform:scale(1.05);}" +
    "#marsagent-embed-panel{display:none;position:fixed;bottom:90px;right:24px;width:480px;height:640px;max-width:calc(100vw - 48px);max-height:calc(100vh - 120px);" +
    "z-index:999997;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,.2);overflow:hidden;background:#fff;transition:width .2s,height .2s,right .2s,bottom .2s;" +
    "}#marsagent-embed-panel.marsagent-large{width:90vw;height:85vh;max-width:90vw;max-height:85vh;right:50%;bottom:50%;transform:translate(50%,50%);}" +
    "#marsagent-embed-panel iframe{width:100%;height:100%;border:none;}" +
    "#marsagent-embed-panel.marsagent-open{display:block;}" +
    "#marsagent-embed-resize,#marsagent-embed-close{position:absolute;top:8px;z-index:2;width:36px;height:36px;padding:0;margin:0;border:1px solid #e5e7eb;border-radius:8px;cursor:pointer;display:flex;align-items:center;justify-content:center;background:#fff;color:#6b7280;transition:background .2s,color .2s,border-color .2s;box-sizing:border-box;font:inherit;box-shadow:0 1px 2px rgba(0,0,0,.05);}" +
    "#marsagent-embed-resize{right:44px;}#marsagent-embed-close{right:8px;}" +
    "#marsagent-embed-resize:hover,#marsagent-embed-close:hover{background:#f9fafb;color:#374151;border-color:#d1d5db;}" +
    "#marsagent-embed-resize:hover{background:#eff6ff;color:#2563eb;border-color:#bfdbfe;}" +
    "#marsagent-embed-close:hover{background:#fef2f2;color:#dc2626;border-color:#fecaca;}" +
    "#marsagent-embed-resize svg,#marsagent-embed-close svg{width:18px;height:18px;flex-shrink:0;pointer-events:none;}";
  document.head.appendChild(style);

  var btn = document.createElement("button");
  btn.id = "marsagent-embed-btn";
  btn.type = "button";
  btn.title = "打开 " + buttonLabel;
  btn.setAttribute("aria-label", "打开 " + buttonLabel);
  btn.innerHTML = "&#128172;";

  var panel = document.createElement("div");
  panel.id = "marsagent-embed-panel";

  var iframe = document.createElement("iframe");
  iframe.src = iframeSrc;
  panel.appendChild(iframe);

  var resizeBtn = document.createElement("button");
  resizeBtn.id = "marsagent-embed-resize";
  resizeBtn.type = "button";
  resizeBtn.title = "放大";
  resizeBtn.setAttribute("aria-label", "放大");
  resizeBtn.innerHTML = "<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3\"/></svg>";
  panel.appendChild(resizeBtn);

  var closeBtn = document.createElement("button");
  closeBtn.id = "marsagent-embed-close";
  closeBtn.type = "button";
  closeBtn.title = "关闭";
  closeBtn.setAttribute("aria-label", "关闭");
  closeBtn.innerHTML = "<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M18 6L6 18M6 6l12 12\"/></svg>";
  panel.appendChild(closeBtn);

  resizeBtn.addEventListener("click", function () {
    panel.classList.toggle("marsagent-large");
    resizeBtn.title = panel.classList.contains("marsagent-large") ? "还原" : "放大";
    resizeBtn.setAttribute("aria-label", resizeBtn.title);
    resizeBtn.innerHTML = panel.classList.contains("marsagent-large")
      ? "<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v3a2 2 0 0 1 2 2h3M3 16h3a2 2 0 0 1 2 2v3\"/></svg>"
      : "<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3\"/></svg>";
  });

  closeBtn.addEventListener("click", function () {
    panel.classList.remove("marsagent-open");
  });

  btn.addEventListener("click", function () {
    panel.classList.toggle("marsagent-open");
    if (panel.classList.contains("marsagent-open")) {
      iframe.src = iframeSrc;
    }
  });

  document.body.appendChild(panel);
  document.body.appendChild(btn);
  }

  if (instanceId) {
    run(instanceId);
    return;
  }
  fetch(getApiBase() + "/api/v1/embed-default-instance")
    .then(function (r) {
      if (!r.ok) return null;
      return r.json();
    })
    .then(function (j) {
      if (j && typeof j === "object" && j.instance_id) instanceId = j.instance_id;
      run(instanceId || "");
    })
    .catch(function () { run(""); });
})();
