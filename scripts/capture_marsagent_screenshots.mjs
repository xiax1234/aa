import fs from "fs";
import path from "path";
import { chromium } from "playwright";

const BASE_URL = "http://127.0.0.1:3000";
const USERNAME = "admin";
const PASSWORD = "admin123";

const RESULT_JSON =
  "/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/automation-result.json";
const OUT_DIR =
  "/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/scene-assets";

function ensureDir(dir) {
  fs.mkdirSync(dir, { recursive: true });
}

async function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function shot(page, name, opts = {}) {
  const file = path.join(OUT_DIR, name);
  await page.screenshot({ path: file, fullPage: !!opts.fullPage });
  return file;
}

async function login(page) {
  await page.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
  await page.fill('input[placeholder="请输入用户名"]', USERNAME);
  await page.fill('input[placeholder="请输入密码"]', PASSWORD);
  await page.click('button:has-text("登录")');
  await page.waitForURL((url) => !url.toString().includes("/login"), {
    timeout: 15000,
  });
}

async function main() {
  ensureDir(OUT_DIR);
  const result = JSON.parse(fs.readFileSync(RESULT_JSON, "utf-8"));
  const agentId = result?.agent?.updated?.id || result?.agent?.created?.id;

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    locale: "zh-CN",
  });
  const page = await context.newPage();

  const shots = [];
  try {
    await page.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
    shots.push(await shot(page, "01-login-page.png"));

    await login(page);
    await page.waitForLoadState("networkidle");
    shots.push(await shot(page, "02-workbench.png"));

    await page.goto(`${BASE_URL}/knowledge`, { waitUntil: "networkidle" });
    await wait(1200);
    shots.push(await shot(page, "03-knowledge-page.png"));

    // 尝试展开 aPaaS 明细
    const apaasRow = page.locator("text=aPaaS").first();
    if (await apaasRow.count()) {
      await apaasRow.click({ timeout: 3000 }).catch(() => {});
      await wait(600);
      shots.push(await shot(page, "04-knowledge-apaas-expanded.png"));
    }

    await page.goto(`${BASE_URL}/my-agents`, { waitUntil: "networkidle" });
    await wait(1200);
    shots.push(await shot(page, "05-my-agents-page.png"));

    if (agentId) {
      await page.goto(`${BASE_URL}/my-agents/${agentId}`, {
        waitUntil: "networkidle",
      });
      await wait(1500);
      shots.push(await shot(page, "06-agent-config-top.png"));
      shots.push(await shot(page, "07-agent-config-full.png", { fullPage: true }));
    }
  } finally {
    await browser.close();
  }

  const out = {
    generated_at: new Date().toISOString(),
    base_url: BASE_URL,
    agent_id: agentId || "",
    screenshots: shots,
  };
  fs.writeFileSync(
    "/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/scene-screenshots.json",
    JSON.stringify(out, null, 2),
    "utf-8"
  );
  console.log(JSON.stringify(out, null, 2));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

