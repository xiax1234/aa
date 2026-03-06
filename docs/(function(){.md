(function(){
  var s = document.createElement('script');
  s.src = 'http://localhost:3000/embed.js';
  s.setAttribute('data-instance-id', '4b1c652d5199');
  document.body.appendChild(s);
})();







 allow pasting



这样是「临时注入」，刷新页面后会消失，需要再在 Console 里执行一次。要长期在 aPaaS 里显示气泡，需要在得帆里找「门户配置 / 工作台配置 / 自定义脚本 / 页脚代码」之类能持久加脚本的地方；你这边当前是「我的待办」页，这类配置一般在系统设置、门户管理、应用/工作台设计等菜单里，不在待办页面本身。用 Console 先确认能出气泡，再让管理员或你们运维在配置里加同一段逻辑（或加我们之前给你的那一行 <script src="..." data-instance-id="..."></script>）即可长期生效。