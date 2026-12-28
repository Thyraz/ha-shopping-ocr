import assert from "node:assert/strict";
import test from "node:test";
import { chromium, firefox } from "playwright";
import { line, render } from "./fixture.mjs";

const themes = {
  light: { surface: "rgb(255, 255, 255)", accent: "rgb(3, 108, 115)" },
  dark: { surface: "rgb(34, 34, 34)", accent: "rgb(124, 237, 194)" },
  custom: { surface: "rgb(251, 248, 255)", accent: "rgb(97, 53, 141)" },
};

async function checkLayout(t, browser, phone, language, theme) {
  const { page, $, select, calls } = await render(t, browser, {
    phone,
    lines: [
      line("ExtraLongUnbrokenProductLabel".repeat(4), { specification: "500 ml", uncertain: true }),
      line("Tea", { crossed_out: true }),
    ],
  });
  const expected = themes[theme];
  await page.emulateMedia({ colorScheme: theme === "dark" ? "dark" : "light" });
  if (phone) await page.setViewportSize({ width: 320, height: 640 });
  await page.evaluate(
    ({ language, theme, expected }) => {
      card.hass = { ...hass, language };
      if (theme === "custom") {
        const style = document.body.style;
        style.setProperty("--ha-card-background", expected.surface);
        style.setProperty("--ha-color-fill-primary-loud-resting", expected.accent);
        style.fontSize = "22px";
        style.fontFamily = "monospace";
        style.maxWidth = "252px";
      }
    },
    { language, theme, expected },
  );
  const photo = $(".capture .primary");
  assert.equal((await photo.textContent()).trim(), language === "de" ? "Foto aufnehmen" : "Take photo");
  assert.equal(await photo.evaluate((b) => getComputedStyle(b).backgroundColor), expected.accent);
  if (theme === "custom") {
    assert.deepEqual(
      await photo.evaluate((b) => [getComputedStyle(b).fontSize, getComputedStyle(b).fontFamily]),
      ["22px", "monospace"],
    );
  }
  await $(".picker select").focus();
  await page.keyboard.press("Tab");
  assert.equal(
    await photo.evaluate((b) => b.matches(":focus-visible") && getComputedStyle(b).outlineStyle === "solid"),
    true,
  );
  await select();
  await $("dialog[open]").waitFor();
  assert.equal(await $("dialog").evaluate((d) => getComputedStyle(d).backgroundColor), expected.surface);
  assert.equal(await $("dialog h2").textContent(), language === "de" ? "Artikel prüfen" : "Review items");
  assert.equal(
    (await $(".resolve .notice").textContent()).trim(),
    language === "de" ? "Richtig erkannt?" : "Is this right?",
  );

  if (phone) {
    await $(".photo-toggle").tap();
    await $(".original img").waitFor();
    await $(".photo-toggle").tap();
    await $(".row").last().locator("label.check").tap();
    assert.equal(await $(".row").last().locator("input").isChecked(), true);
  }
  const last = $(".product").last();
  await last.focus();
  await page.keyboard.press("Enter");
  await $(".fields").waitFor();
  assert.equal(
    await $(".fields input")
      .first()
      .evaluate((i) => i.matches(":focus")),
    true,
  );
  for (const selector of [
    "ha-card",
    ".capture",
    "dialog",
    "header",
    ".heading span",
    ".rows",
    ".resolve",
    ".fields",
    "footer",
  ]) {
    assert.ok(await $(selector).evaluate((n) => n.scrollWidth <= n.clientWidth + 1), selector + " overflows");
  }
  for (const selector of [
    ".capture button",
    ".picker select",
    ".round",
    ".check",
    ".bar button",
    ...(phone ? [".photo-toggle"] : []),
  ]) {
    assert.ok(
      await $(selector).evaluateAll(
        (controls) =>
          controls.length > 0 &&
          controls.every((control) => {
            const rect = control.getBoundingClientRect();
            return rect.width >= 44 && rect.height >= 44;
          }),
      ),
      selector + " touch target",
    );
  }
  assert.ok(await $(".bar .primary").evaluate((b) => b.getBoundingClientRect().bottom <= window.innerHeight));
  await page.keyboard.press("Escape");
  await $("dialog").waitFor({ state: "detached" });
  assert.equal(await photo.evaluate((b) => b.matches(":focus")), true);
  assert.deepEqual(
    (await calls()).map((c) => c.action),
    ["scans", "discard"],
  );
}

for (const engine of [chromium, firefox]) {
  test(engine.name() + " layout and input", async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());
    for (const phone of [false, true]) {
      for (const language of ["en", "de"]) {
        for (const theme of Object.keys(themes)) {
          await t.test([phone ? "phone" : "desktop", language, theme].join(" "), async (t) =>
            checkLayout(t, browser, phone, language, theme),
          );
        }
      }
    }
  });
}
