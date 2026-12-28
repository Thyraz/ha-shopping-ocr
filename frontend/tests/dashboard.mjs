import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium, firefox } from "playwright";

// This script is launched by tests.e2e against its temporary, loopback-only Core.
const [stage, version] = process.argv.slice(2);
const password = readFileSync(0, "utf8").trim();
const base = "http://127.0.0.1:18123";
const upgrade = stage === "upgrade";
const browser = await (upgrade ? firefox : chromium).launch();

async function login(username) {
  const page = await browser.newPage({
    locale: upgrade ? "de-DE" : "en-US",
    viewport: upgrade ? { width: 390, height: 844 } : { width: 1280, height: 900 },
    hasTouch: upgrade,
    serviceWorkers: "block",
  });
  page.setDefaultTimeout(15000);
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    return url.origin === base ? route.continue() : route.abort();
  });
  await page.goto(base);
  await page.locator("input[name=username],input[type=text]").first().fill(username);
  const field = page.locator("input[type=password]").first();
  try {
    await field.fill(password);
    await field.press("Enter");
  } catch {
    throw new Error("Unable to sign in to the disposable test instance");
  }
  await page.waitForFunction(() => document.querySelector("home-assistant")?.hass?.user);
  assert.equal(
    await page.evaluate(() => document.querySelector("home-assistant").hass.user.is_admin),
    username === "localowner",
  );
  return page;
}

async function setup() {
  const page = await login("localowner");
  await page.evaluate(async () => {
    const hass = document.querySelector("home-assistant").hass;
    const url_path = "shopping-test";
    await hass.callWS({
      type: "lovelace/dashboards/create",
      title: "Shopping",
      url_path,
      icon: "mdi:cart-outline",
      show_in_sidebar: true,
      require_admin: false,
    });
    const card = {
      type: "custom:shopping-ocr-card",
      entity: "todo.practice",
      additional_lists: ["todo.weekend"],
    };
    await hass.callWS({
      type: "lovelace/config/save",
      url_path,
      config: {
        views: [{ title: "Shopping", type: "sections", sections: [{ type: "grid", cards: [card] }] }],
      },
    });
  });
  await page.context().close();
}

async function verifyModule(page) {
  const state = await page.evaluate(() => ({
    urls: performance
      .getEntriesByType("resource")
      .map((e) => e.name)
      .filter((url) => url.includes("/shopping_ocr/shopping-ocr-card.js")),
    defined: !!customElements.get("shopping-ocr-card"),
    registered: (window.customCards ?? []).filter((c) => c.type === "shopping-ocr-card").length,
    previous: !!window.previousShoppingBuild,
  }));
  const present = stage !== "removed";
  assert.deepEqual(state.urls, present ? [base + "/shopping_ocr/shopping-ocr-card.js?v=" + version] : []);
  assert.equal(state.defined, present);
  assert.equal(state.registered, present ? 1 : 0);
  assert.equal(state.previous, stage === "install");
}

async function exercise(page) {
  const card = page.locator("shopping-ocr-card");
  const review = card.locator("dialog[open]");
  const upload = () => card.locator("#gallery").setInputFiles("tests/fixtures/german-note.jpg");
  const errors = [];
  const posts = [];
  page.on("pageerror", (error) => errors.push(error.name));
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().includes("/api/shopping_ocr/scans"))
      posts.push(new URL(req.url()).pathname.split("/").at(-1));
  });
  await page.goto(base + "/shopping-test/0");
  await card.locator(".capture").waitFor();
  await verifyModule(page);
  assert.match(await card.locator(".sharing").textContent(), upgrade ? /ohne Abgleich/ : /open and recent/);
  const task = "ai_task.practice_vision";
  const lastRun = await card.evaluate((el, task) => el.hass.states[task].state, task);
  await upload();
  await page.waitForFunction(
    ({ task, lastRun }) => document.querySelector("home-assistant").hass.states[task].state !== lastRun,
    { task, lastRun },
  );
  assert.equal(await card.locator(".picker select").isDisabled(), true);
  await card.locator(".progress button").click();
  await card.locator(".capture").waitFor();

  await upload();
  await review.waitFor();
  await page.reload();
  await card.locator(".capture").waitFor();
  await verifyModule(page);
  assert.equal(await review.count(), 0);
  assert.deepEqual(posts, ["scans", "scans"]);

  await upload();
  await review.waitFor();
  assert.equal(await review.locator(".row").count(), 7);
  assert.equal(await review.locator(".row").first().locator("s").count(), upgrade ? 0 : 1);
  const ambiguous = review.locator(".row").nth(3);
  assert.equal(
    (await ambiguous.locator(".notice").textContent()).trim(),
    upgrade ? "Richtig erkannt?" : "Multiple matches possible",
  );
  assert.equal(
    (await ambiguous.locator(".resolve .secondary").textContent()).trim(),
    upgrade ? "Bestätigen" : "Add as new item",
  );
  assert.equal(await review.locator(".bar .primary").isDisabled(), true);
  await ambiguous.locator(".resolve .secondary").click();
  await review.locator(".problem .tools button").first().click();
  const submit = review.locator(".bar .primary");
  assert.match(await submit.textContent(), upgrade ? /5 Artikel importieren/ : /Import 5 items/);
  const discarded = page.waitForResponse(
    (r) => r.request().method() === "DELETE" && r.url().includes("/api/shopping_ocr/scans/"),
  );
  await submit.evaluate((button) => {
    button.click();
    button.click();
  });
  await card.locator(".success").waitFor();
  assert.equal((await discarded).status(), 204);
  assert.match(
    await card.locator(".success").textContent(),
    upgrade ? /5 hinzugefügt · 0 geändert/ : /4 added · 1 updated/,
  );
  assert.deepEqual(posts, ["scans", "scans", "scans", "apply"]);
  assert.deepEqual(errors, []);
}

try {
  if (stage === "install") await setup();
  const page = await login(upgrade ? "shopperb" : "shoppera");
  if (stage === "removed") await verifyModule(page);
  else await exercise(page);
  console.log("Dashboard check passed", stage);
} finally {
  await browser.close();
}
