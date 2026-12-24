// Run from repository root. Use a temporary server with its own database.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const python = process.env.PYTHON || "python";
async function main() {
  const child = spawn(
    python,
    [
      "-u",
      "-c",
      `from tempfile import TemporaryDirectory
from backend.app import create_app
from werkzeug.serving import make_server
import threading,sys
with TemporaryDirectory() as d:
    server=make_server('127.0.0.1',0,create_app(d+'/test.db'))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    print(server.server_port)
    sys.stdin.readline()
    server.shutdown()`,
    ],
    { stdio: ["pipe", "pipe", "inherit"] },
  );
  let browser;
  try {
    const port = Number(
      (await once(child.stdout, "data"))[0].toString().trim(),
    );
    browser = await chromium.launch(
      process.env.BROWSER_CHANNEL
        ? { channel: process.env.BROWSER_CHANNEL }
        : {},
    );
    const p = await browser.newPage();
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.setDefaultTimeout(6000);
    const click = (s) => p.locator(s).first().click();
    const role = async (name) => {
      if (await p.locator("aside").count()) await click("[data-action=logout]");
      await click("[data-demo=" + name + "]");
      await p.waitForSelector(".graph");
    };
    const seek = async () => {
      await click(".search");
      await p.fill("#q", "测试数据丢失");
      await click(".rowtitle");
    };
    await p.goto("http://127.0.0.1:" + port);
    assert.equal(await p.locator("[data-role]").count(), 2);
    assert.equal(await p.locator("[data-demo]").count(), 4);
    await click('[data-role="平台管理者"]');
    await p.fill("[name=login]", "yurong");
    await p.fill("[name=password]", "trace123");
    await click("#login button");
    await p.getByText("所选身份与账号不符，请切换登录身份").waitFor();
    assert.equal(await p.locator("aside").count(), 0);
    await role("jiangqichun");
    await p.waitForSelector(".memberGrid");
    assert.equal(
      await p
        .locator(
          "[data-page=stats], [data-page=events], [data-page=release], [data-action=import], [data-page=team]",
        )
        .count(),
      0,
    );
    assert.match(await p.innerText(".account"), /蒋奇纯/);
    await click("aside [data-page=ai]");
    await p.waitForSelector("#ask");
    if (await p.locator("#deep").count()) await p.uncheck("#deep");
    await p.fill("#ask textarea", "#82 是什么？");
    await p.press("#ask textarea", "Enter");
    await p.waitForSelector(".answer");
    assert.match(await p.innerText(".answer"), /没有找到/);
    assert.equal(await p.locator(".ref").count(), 0);
    await role("ligen");
    await click("[data-action=new]");
    await p.fill("#create input", "测试数据丢失 <svg onload=alert(1)>");
    await p.fill("#create textarea", "环境：Edge");
    await p.waitForSelector("#preview .P0");
    await click("#create .primary");
    await p.waitForSelector(".tasks");
    assert.equal(await p.locator("dialog h1 svg").count(), 0);
    assert.equal(await p.locator("#triage").count(), 0);
    await p.keyboard.press("Escape");
    await role("admin");
    const total = Number(await p.locator('[data-kind="缺陷"] b').textContent());
    await click('[data-kind="缺陷"]');
    await p.waitForSelector("#results");
    const [csv] = await Promise.all([
      p.waitForEvent("download"),
      click("[data-action=export]"),
    ]);
    const text = require("node:fs").readFileSync(await csv.path(), "utf8");
    assert.equal(text.split("\r\n").length, total + 1);
    await click("[data-action=import]");
    await p.fill("[name=repo]", "demo/sample");
    await p.setInputFiles("[name=file]", "docs/examples/github-issues.json");
    await click("#import button");
    await p.waitForSelector("#results");
    await p
      .getByText("新增 3 条，跳过 0 条重复记录", { exact: true })
      .waitFor();
    await click("[data-action=import]");
    await p.fill("[name=repo]", "demo/sample");
    await p.setInputFiles("[name=file]", "docs/examples/github-issues.json");
    await click("#import button");
    await p
      .getByText("新增 0 条，跳过 3 条重复记录", { exact: true })
      .waitFor();
    await seek();
    await p.selectOption("[name=owner]", "2");
    await click("#triage button");
    await p.waitForSelector(".modalbar .s1");
    await p.keyboard.press("Escape");
    await click("aside [data-page=team]");
    await p.waitForSelector(".loadcards");
    assert.equal(await p.locator(".loadcards button").count(), 3);
    await role("yurong");
    await seek();
    assert.equal(await p.locator("#triage").count(), 0);
    await click("[data-action=start]");
    await p.waitForSelector("#progress");
    await p.fill("#progress textarea", "修复并验证");
    for (let i = 0; i < 4; i++) {
      await p.locator(".tasks input").nth(i).check();
      await p.waitForSelector(".tasks input:not(:disabled)");
    }
    assert.equal(await p.inputValue("#progress textarea"), "修复并验证");
    await p.getByRole("button", { name: "提交验证", exact: true }).click();
    await p.waitForSelector(".modalbar .s3");
    await p.keyboard.press("Escape");
    await role("admin");
    await seek();
    await p.fill("#progress textarea", "回归通过");
    await p.getByRole("button", { name: "验证通过", exact: true }).click();
    await p.waitForSelector(".modalbar .s4");
    const [file] = await Promise.all([
      p.waitForEvent("download"),
      click("[data-action=packet]"),
    ]);
    assert.match(file.suggestedFilename(), /\.md$/);
    await p.keyboard.press("Escape");
    await click("[data-page=cases]");
    await p.waitForSelector("tr .s4");
    await click("[data-page=stats]");
    await p.waitForSelector(".review");
    await click("aside [data-page=ai]");
    await p.waitForSelector("#ask");
    if (await p.locator("#deep").count()) await p.uncheck("#deep");
    await p.fill("#ask textarea", "#82 为什么是这个优先级？");
    await p.press("#ask textarea", "Enter");
    await p.waitForSelector('.ref[data-id="82"]');
    assert.match(await p.innerText(".answer"), /数据丢失/);
    await click('.ref[data-id="82"]');
    await p.waitForSelector("dialog[open]");
    await p.keyboard.press("Escape");
    await click("aside [data-page=release]");
    await p.waitForSelector(".checkgrid");
    const [report] = await Promise.all([
      p.waitForEvent("download"),
      click("[data-action=weekly]"),
    ]);
    assert.match(
      require("node:fs").readFileSync(await report.path(), "utf8"),
      /发布检查/,
    );
    await click("aside [data-page=list]");
    await click("[data-action=board]");
    assert.equal(await p.locator(".lane").count(), 5);
    await p.fill("#q", "测试数据丢失");
    assert.equal(await p.locator(".lane button").count(), 1);
    await p.selectOption("#project", "2");
    await p.waitForSelector(".graph");
    await click("aside [data-page=ai]");
    await p.waitForSelector(".welcome");
    assert.equal(await p.locator(".turn").count(), 0);
    await p.setViewportSize({ width: 390, height: 844 });
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= 390));
    assert.deepEqual(errors, []);
    console.log("Browser workflow passed");
  } finally {
    child.stdin.end();
    await browser?.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
