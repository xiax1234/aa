/**
 * 引用逻辑自测：contentWithCitationLinks、extractCitationsFromAgentResults、空 href 降级。
 * 运行：node scripts/test-citations.mjs（在 frontend 目录下）
 */

function contentWithCitationLinks(raw) {
  return raw.replace(/\[文档(\d+)\]/g, (_, n) => `[文档${n}](citation:${n})`);
}

function extractCitationsFromAgentResults(agentResults) {
  if (!agentResults || typeof agentResults !== "object") return [];
  for (const value of Object.values(agentResults)) {
    if (!value || typeof value !== "object") continue;
    const item = value;
    const data = item.data && typeof item.data === "object" ? item.data : null;
    if (!data || !Array.isArray(data.references)) continue;
    const refs = data.references;
    return refs.map((ref, i) => ({
      index: i + 1,
      label: `文档${i + 1}`,
      source: typeof ref.source === "string" ? ref.source : `文档${i + 1}`,
      content: typeof ref.content === "string" ? ref.content : undefined,
    }));
  }
  return [];
}

// 模拟 a 标签渲染逻辑（有 citation 用 button，无 citation 且 url 空用 span，否则用 a）
function renderLink(href, hasCitations, citations) {
  const citationMatch = typeof href === "string" && href.startsWith("citation:");
  const num = citationMatch ? parseInt(href.replace("citation:", ""), 10) : NaN;
  const citation = !isNaN(num) && citations ? citations.find((c) => c.index === num) : null;
  if (citation) return { type: "button", index: num };
  const url = (href || "").trim();
  if (!url) return { type: "span" };
  return { type: "a", href: url };
}

let passed = 0;
let failed = 0;

function ok(cond, msg) {
  if (cond) {
    passed++;
    console.log("  ✓", msg);
  } else {
    failed++;
    console.log("  ✗", msg);
  }
}

console.log("1. contentWithCitationLinks");
const raw = "参考 [文档1] 和 [文档5] 完成。";
const withLinks = contentWithCitationLinks(raw);
ok(
  withLinks.includes("](citation:1)") && withLinks.includes("](citation:5)"),
  "将 [文档N] 转为 citation:N 链接"
);

console.log("2. extractCitationsFromAgentResults");
const agentResults = {
  rag_agent: {
    data: {
      references: [
        { source: "十步法.md", score: 0.9, content: "第一步：创建应用..." },
        { source: "规范.md", score: 0.8, content: "命名规范..." },
      ],
    },
  },
};
const citations = extractCitationsFromAgentResults(agentResults);
ok(citations.length === 2 && citations[0].index === 1 && citations[1].label === "文档2", "从 agent_results 解析出 2 条引用");

console.log("3. 有 citations 时 [文档5] 渲染为 button（可打开新窗口）");
const href5 = "citation:5";
const out5 = renderLink(href5, true, [
  ...citations,
  { index: 5, label: "文档5", source: "doc5.md", content: "..." },
]);
ok(out5.type === "button" && out5.index === 5, "citation:5 且存在 citations[5] → button");

console.log("4. 无 citations 或 href 为空时不再输出 href=\"\" 的 <a>");
const outEmpty = renderLink("", false, []);
ok(outEmpty.type === "span", "href 为空 → span，不输出空链接");

const outEmptyWithCitations = renderLink("", true, citations);
ok(outEmptyWithCitations.type === "span", "href 为空即使有 citations 也 → span");

console.log("5. 普通 http 链接仍为 <a>");
const outHttp = renderLink("https://example.com", false, []);
ok(outHttp.type === "a" && outHttp.href === "https://example.com", "普通 URL → <a href=...>");

console.log("\n结果:", passed, "通过", failed, "失败");
process.exit(failed > 0 ? 1 : 0);
