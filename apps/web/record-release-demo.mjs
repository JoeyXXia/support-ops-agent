import { createRequire } from "node:module";
import { mkdir, mkdtemp, readFile, rename, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { setTimeout } from "node:timers/promises";

const repo = resolve(process.argv[2] || "../..");
const output = resolve(process.argv[3] || "../../output/day52-demo");
const base = new URL(process.env.SUPPORTOPS_E2E_URL || "http://127.0.0.1:5173");
if (base.protocol !== "http:" || base.hostname !== "127.0.0.1") {
  throw new Error("Recording requires a local synthetic Compose instance.");
}
const require = createRequire(resolve(repo, "apps/web/package.json"));
const { chromium, expect } = require("@playwright/test");
await mkdir(output, { recursive: true });
const dir = await mkdtemp(resolve(output, "capture-"));
const report = JSON.parse(
  await readFile(resolve(repo, "reports/day-50-frozen-baseline.json"), "utf8"),
);

const browser = await chromium.launch();
const size = { width: 1280, height: 800 };
const context = await browser.newContext({
  viewport: size,
  recordVideo: { dir, size },
});
const page = await context.newPage();
page.setDefaultTimeout(10000);
const video = page.video();
const start = performance.now();
const chapters = {};
let submissions = 0;
page.on("request", (request) => {
  if (
    request.method() === "POST" &&
    new URL(request.url()).pathname === "/api/runs"
  )
    submissions++;
});

async function caption(title) {
  await page.evaluate((heading) => {
    document.getElementById("recording-caption")?.remove();
    const node = document.createElement("div");
    node.id = "recording-caption";
    node.textContent = heading;
    node.style.cssText =
      "position:fixed;top:12px;right:16px;z-index:99999;padding:10px 16px;color:white;background:#12364a;border-radius:6px;font:600 17px system-ui;pointer-events:none";
    document.body.append(node);
  }, title);
}

async function show(key, title, target, seconds, screenshot = false) {
  await expect(target).toBeVisible();
  await target.scrollIntoViewIfNeeded();
  await caption(title);
  chapters[key] = Math.round((performance.now() - start) / 100) / 10;
  if (screenshot)
    await page.screenshot({
      path: resolve(dir, key + ".png"),
      animations: "disabled",
    });
  await setTimeout(seconds * 1000);
}

async function login(user, password) {
  await page
    .getByRole("combobox", { name: "账号", exact: true })
    .selectOption(user);
  await page.getByLabel("口令").fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByText("本地 mock", { exact: true })).toBeVisible();
}

function heading(name) {
  return page.getByRole("heading", { name, exact: true });
}

async function submit(question) {
  await page.getByLabel("你的问题").fill(question);
  await page.getByRole("button", { name: "开始排查", exact: true }).click();
  await expect(page).toHaveURL(/#run\/[0-9a-f-]+$/);
  return new URL(page.url()).hash.split("/")[1];
}

async function runResponse(id) {
  return page.request.get(new URL("/api/runs/" + id, base).href);
}

async function savedRun(id) {
  const response = await runResponse(id);
  expect(response.status()).toBe(200);
  return response.json();
}

let evidence;
try {
  await page.goto(base.href);
  await login("user-alpha", "local-alpha-demo");
  await show(
    "opening",
    "合成数据 · 本地 Mock · 浏览器实录",
    page.getByText("本地 mock", { exact: true }),
    12,
  );
  await page.getByLabel("使用文档引用演示").check();
  await page.getByRole("combobox", { name: "产品版本" }).selectOption("2.0");
  const citationRun = await submit("starter配额是多少？");
  await expect(heading("运行：完成")).toBeVisible();
  const [citation] = (await savedRun(citationRun)).citations;
  expect(citation.product_version).toBe("2.0");
  await show(
    "trace",
    "01 正常排障 · 查看真实运行步骤",
    page.getByText(/^步骤 /).first(),
    16,
    true,
  );
  await page
    .getByRole("link", { name: /^查看引用：/ })
    .first()
    .click();
  const source = page.getByRole("region", { name: "引用原文" });
  await expect(source.locator(".citation-body")).toHaveText(citation.body);
  await show("citation", "01 正常排障 · 版本 2.0 与引用原文", source, 22, true);

  await page.goto(base.href);
  await page.getByLabel(/生成待审核工单草稿/).check();
  const ticketRun = await submit("ws-alpha 429，转人工排查");
  await expect(heading("运行：等待审批")).toBeVisible();
  expect((await savedRun(ticketRun)).ticket).toBeFalsy();
  const approve = page.getByRole("button", { name: "批准并创建工单" });
  await show("approval", "02 人工审批 · 批准前尚无工单", approve, 22, true);
  await approve.click();
  await expect(heading("运行：完成")).toBeVisible();
  const approved = await savedRun(ticketRun);
  expect(approved.reason).toBe("ticket_created");
  await page.getByRole("link", { name: "查看工单当前详情" }).click();
  await show(
    "ticket",
    "02 人工审批 · 批准后读取工单详情",
    heading("工单详情"),
    17,
  );

  await page.goto(base.href);
  await page.route(
    "**/api/runs/*/events",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  const submissionCount = submissions;
  const recoveryRun = await submit(
    "CloudDesk ws-alpha升级后一直返回429，帮我排查原因。",
  );
  const retry = page.getByRole("button", { name: "重新查询当前运行" });
  await expect(page.getByRole("alert")).toContainText("实时连接已中断");
  await show("disconnect", "03 故障注入 · 单次 SSE 请求返回 503", retry, 20);
  await retry.click();
  await expect(heading("运行：完成")).toBeVisible();
  await expect(page).toHaveURL(new RegExp("#run/" + recoveryRun + "$"));
  expect(submissions - submissionCount).toBe(1);
  expect((await savedRun(recoveryRun)).status).toBe("completed");
  await show(
    "recovered",
    "03 失败恢复 · 查询同一个运行，没有重新提交",
    heading("运行：完成"),
    23,
  );

  await page.getByRole("button", { name: "退出登录" }).click();
  await login("user-beta", "local-beta-demo");
  await page.goto(new URL("#run/" + citationRun, base).href);
  const denial = page.getByRole("alert");
  await expect(denial).toContainText("运行不存在或当前身份无权访问");
  expect((await runResponse(citationRun)).status()).toBe(404);
  await show("denied", "04 越权拒绝 · Beta 无法读取 Alpha 的运行", denial, 24);

  await page.goto("about:blank");
  await page.setContent(
    `<meta charset="utf-8"><main style="padding:55px;font:24px/1.8 system-ui;color:#12364a"><h1>Day 50 冻结评测</h1><p id="metric"></p><p>20 条原始问答，18 条通过共享边界夹具，22 条缺少对应验证路径。</p><p>原始问答通过 2 / 20。真实模型请求 0 次。</p><p>依据：reports/day-50-frozen-baseline.json</p></main>`,
  );
  expect(JSON.stringify(report)).toContain('"day29-v1"');
  await page.locator("#metric").evaluate((node) => {
    node.textContent = "混合验收通过 20 / 60 · 本机 mock 与已有测试证据";
  });
  await show(
    "evaluation",
    "05 评测报告 · 归档结果解读",
    heading("Day 50 冻结评测"),
    26,
  );
  evidence = {
    chapters,
    citationVersion: citation.product_version,
    ticketCreated: true,
    recoveryRunCount: 1,
    crossTenantStatus: 404,
    liveModelRequests: 0,
  };
} finally {
  await context.close();
  await browser.close();
}
await rename(await video.path(), resolve(dir, "day-52-demo.webm"));
await writeFile(
  resolve(dir, "capture.json"),
  JSON.stringify(evidence, null, 2) + "\n",
);
console.log(dir);
