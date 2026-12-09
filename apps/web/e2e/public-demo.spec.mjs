import { expect, test } from "@playwright/test";

test("public visitors have isolated runs, a quota, and a labeled replay", async ({
  browser,
}) => {
  test.skip(
    process.env.SUPPORTOPS_PUBLIC_DEMO_TEST !== "1",
    "needs public demo mode",
  );
  const baseURL = process.env.SUPPORTOPS_E2E_URL || "http://127.0.0.1:5173";
  const first = await browser.newContext({ baseURL });
  const second = await browser.newContext({ baseURL });
  try {
    const alice = await first.newPage();
    const bob = await second.newPage();
    for (const page of [alice, bob]) {
      await page.goto("/");
      await expect(
        page.getByRole("heading", { name: "SupportOps Agent 访客演示" }),
      ).toBeVisible();
      await expect(page.getByLabel("口令")).toHaveCount(0);
      await page.getByRole("button", { name: "开始访客会话" }).click();
      await expect(
        page.getByText("实跑 · Mock 模型", { exact: true }),
      ).toBeVisible();
    }
    const one = await (await first.request.get("/api/session")).json();
    const two = await (await second.request.get("/api/session")).json();
    expect(one.tenant_id).not.toBe(two.tenant_id);
    await expect(alice.getByText(/生成待审核工单草稿/)).toHaveCount(0);
    const seedLogin = await first.request.post("/api/session", {
      data: { username: "support-alpha", password: "local-alpha-support" },
    });
    expect(seedLogin.status()).toBe(404);
    await alice.getByRole("button", { name: "开始排查" }).click();
    await expect(
      alice.getByRole("heading", { name: "运行：完成" }),
    ).toBeVisible();
    const id = new URL(alice.url()).hash.split("/")[1];
    const run = await (await first.request.get(`/api/runs/${id}`)).json();
    const citation = run.citations[0].chunk_id;
    for (const tail of ["", "/events", `/citations/${citation}`]) {
      expect(
        (await second.request.get(`/api/runs/${id}${tail}`)).status(),
      ).toBe(404);
    }
    expect((await (await second.request.get("/api/runs")).json()).runs).toEqual(
      [],
    );
    const newRun = {
      question: "starter配额是多少？",
      product_version: "2.0",
      knowledge: true,
    };
    expect(
      (
        await first.request.post("/api/runs", {
          data: { ...newRun, ticket_draft: true },
        })
      ).status(),
    ).toBe(403);
    for (let i = 0; i < 2; i++) {
      expect(
        (await first.request.post("/api/runs", { data: newRun })).status(),
      ).toBe(202);
    }
    const joined = await (await first.request.post("/api/demo/session")).json();
    expect(joined.tenant_id).toBe(one.tenant_id);
    const blocked = await first.request.post("/api/runs", { data: newRun });
    expect(blocked.status()).toBe(429);
    expect((await blocked.json()).detail).toContain("额度");
    expect(
      (await second.request.post("/api/runs", { data: newRun })).status(),
    ).toBe(202);
    await alice.getByRole("button", { name: "查看回放" }).click();
    await expect(
      alice.getByRole("heading", { name: "回放 · 固定样例" }),
    ).toBeVisible();
  } finally {
    await Promise.all([first.close(), second.close()]);
  }
});
