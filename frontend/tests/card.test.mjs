import test from "node:test";
import assert from "node:assert/strict";
import { chromium, firefox } from "playwright";
import { line, render, rotated } from "./fixture.mjs";

const candidates = {
  open_items: [
    { name: "Milk", description: "2", ref: "O1" },
    { name: "Sugar", description: "", ref: "O2" },
  ],
  recent_items: [{ name: "Coffee", description: "1 kg", ref: "R1" }],
};
const lines = [
  line("Milk", { match: "quantity_change", specification: "3", ref: "O1" }),
  line("Sugar", { match: "existing", ref: "O2" }),
  line("Coffee", { match: "reactivate", ref: "R1" }),
  line("Tea", { crossed_out: true }),
  line("Carrots", { match: "ambiguous", uncertain: true }),
  line("Bread", { uncertain: true }),
  line("Bread", { uncertain: true }),
  line("Milk", { match: "different_variant", specification: "Lactose", ref: "O1" }),
];
const complete = {
  import: { state: "complete", counts: { added: 4, updated: 1, existing: 1 }, rows: [], retryable: [] },
};

for (const engine of [chromium, firefox]) {
  test(engine.name(), async (t) => {
    const browser = await engine.launch();
    t.after(() => browser.close());

    await t.test("card picker, editor and destination boundaries", async (t) => {
      const { page, $, select, calls, urls } = await render(t, browser);
      assert.equal(
        await page.evaluate(() => customCards.filter((c) => c.type === "shopping-ocr-card").length),
        1,
      );
      await page.evaluate(async () => {
        const editor = card.constructor.getConfigElement();
        editor.hass = hass;
        editor.setConfig({ type: "custom:shopping-ocr-card", ...card.constructor.getStubConfig(hass) });
        editor.addEventListener("config-changed", (e) => card.setConfig(e.detail.config));
        document.body.append(editor);
      });
      const form = $("ha-form");
      assert.deepEqual(await form.evaluate((f) => f.schema.map((s) => s.name)), [
        "title",
        "icon",
        "entity",
        "additional_lists",
      ]);
      assert.equal(await form.evaluate((f) => f.data.entity), "todo.practice");
      assert.equal(await $(".picker select").inputValue(), "todo.practice");
      assert.match(await $(".sharing").textContent(), /Practice Vision.*descriptions/);
      await $(".picker select").selectOption("todo.weekend");
      await select("camera", await rotated(page));
      await $("dialog[open]").waitFor();
      assert.equal(await $(".picker select").isDisabled(), true);
      assert.deepEqual(await calls(), [
        {
          action: "scans",
          type: "image/jpeg",
          width: 1280,
          height: 2560,
          exif: false,
          params: { entity_id: "todo.weekend", task_id: "ai_task.practice_vision", send_items: "true" },
        },
      ]);
      assert.equal(await urls(), 1);
      await form.evaluate((f) =>
        f.dispatchEvent(
          new CustomEvent("value-changed", {
            detail: {
              value: {
                title: "Weekend shop",
                entity: "todo.weekend",
                icon: "mdi:basket",
                additional_lists: ["todo.weekend"],
              },
            },
          }),
        ),
      );
      await $("dialog").waitFor({ state: "detached" });
      assert.equal(await urls(), 0);
      assert.equal(await $(".picker").count(), 0);
      assert.equal(await $("h2").textContent(), "Weekend shop");
      assert.equal(await $(".title ha-icon").evaluate((i) => i.icon), "mdi:basket");
      assert.deepEqual(
        (await calls()).map((c) => c.action),
        ["scans", "discard"],
      );
    });

    await t.test("a clear recent match only needs the final import", async (t) => {
      const { $, select, calls } = await render(t, browser, {
        candidates,
        lines: [line("Coffee", { match: "reactivate", ref: "R1" })],
        replies: [null, { import: { ...complete.import, counts: { added: 1, updated: 0, existing: 0 } } }],
      });
      await select();
      await $("dialog[open]").waitFor();
      assert.equal(await $(".row input").isChecked(), true);
      assert.equal(await $(".resolve").count(), 0);
      assert.match(await $(".action").textContent(), /Add again/);
      assert.equal(await $(".bar .primary").isEnabled(), true);
      assert.equal((await calls()).length, 1);
      await $(".bar .primary").click();
      await $(".success").waitFor();
      const requests = await calls();
      assert.deepEqual(requests[1].body.rows, [
        { selected: true, name: "Coffee", specification: "", confirmed: true, target_ref: "R1" },
      ]);
    });

    for (const phone of [false, true])
      await t.test(phone ? "mobile review" : "desktop review", async (t) => {
        const { page, $, select, calls, urls } = await render(t, browser, {
          phone,
          lines,
          candidates,
          replies: [null, complete],
        });
        await select();
        await $("dialog[open]").waitFor();
        const row = (i) => $(".row").nth(i);
        const submit = $(".bar .primary");
        assert.deepEqual(
          (await $(".name").allTextContents()).map((s) => s.trim()),
          lines.map((l) => l.name),
        );
        assert.equal(await submit.isDisabled(), true);
        assert.equal(await row(1).locator("input").isChecked(), false);
        assert.equal(await row(3).locator(".struck").count(), 1);
        assert.equal(await row(0).locator("s").textContent(), "2");
        assert.equal(await row(2).locator("s").textContent(), "1 kg");
        assert.equal(
          (await row(4).locator(".notice").textContent()).trim(),
          phone ? "Mehrere Zuordnungen möglich" : "Multiple matches possible",
        );
        assert.ok(
          await row(4)
            .locator(".notice")
            .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        );
        assert.equal(await $(".photo-toggle").isVisible(), phone);
        assert.equal(
          await submit.evaluate((b) => getComputedStyle(b).backgroundColor),
          phone ? "rgb(124, 237, 194)" : "rgb(3, 108, 115)",
        );
        assert.equal(
          await $(".capture .primary").evaluate((b) => getComputedStyle(b).fontFamily),
          "Georgia, serif",
        );
        await row(3).locator("input").check();
        await row(2).locator("input").uncheck();
        await row(4).locator(".resolve .secondary").click();
        await row(5).locator(".tools button").first().click();
        assert.equal(await row(6).locator("input").isChecked(), false);
        await row(7).locator(".product").click();
        const target = $(".fields select");
        assert.equal(await target.inputValue(), "NONE");
        await target.selectOption("O1");
        assert.equal(await submit.isDisabled(), true);
        await $(".fields input").first().fill("Oat milk");
        assert.equal(await target.inputValue(), "NONE");
        await $(".fields input").last().fill("500 ml");
        if (phone) await $(".photo-toggle").click();
        await $(".original button").click();
        assert.equal(await $(".original button").getAttribute("aria-pressed"), "true");
        if (phone) await $(".photo-toggle").click();
        assert.equal(await $(".fields input").last().inputValue(), "500 ml");
        await $(".fields .secondary").click();
        await row(4).locator("input").uncheck();
        await $(".add").click();
        assert.equal(
          await $(".fields input")
            .first()
            .evaluate((i) => i.matches(":focus")),
          true,
        );
        assert.equal(await submit.isDisabled(), true);
        await $(".fields input").first().fill("Oil");
        if (phone) {
          await $(".fields input").last().focus();
          await page.setViewportSize({ width: 360, height: 420 });
          await page.waitForFunction(() => {
            const root = card.shadowRoot.querySelector("shopping-ocr-review").shadowRoot;
            const field = root.activeElement.getBoundingClientRect();
            return (
              field.top >= root.querySelector("header").getBoundingClientRect().bottom &&
              field.bottom <= root.querySelector("footer").getBoundingClientRect().top
            );
          });
          await page.setViewportSize({ width: 360, height: 720 });
        }
        assert.equal(
          await $(".fields input")
            .first()
            .evaluate((i) => getComputedStyle(i).fontFamily),
          "Georgia, serif",
        );
        await $(".fields button.secondary").click();
        assert.match(
          (await submit.textContent()).trim(),
          phone ? /^5 Artikel importieren$/ : /^Import 5 items$/,
        );
        assert.equal(
          await $(".row")
            .last()
            .evaluate(
              (last) =>
                last.getBoundingClientRect().bottom <=
                last.getRootNode().querySelector("footer").getBoundingClientRect().top + 1,
            ),
          true,
        );
        for (const selector of ["ha-card", "dialog", "header", ".rows", "footer"]) {
          assert.ok(await $(selector).evaluate((n) => n.scrollWidth <= n.clientWidth + 1), selector);
        }
        assert.equal((await calls()).length, 1);
        await submit.evaluate((b) => {
          b.click();
          b.click();
        });
        await $(".success").waitFor();
        assert.match(
          await $(".success").textContent(),
          phone ? /4 hinzugefügt · 1 geändert · 1 schon vorhanden/ : /4 added · 1 updated · 1 already listed/,
        );
        const requests = await calls();
        assert.deepEqual(
          requests.map((c) => c.action),
          ["scans", "apply", "discard"],
        );
        const { rows, manual } = requests[1].body;
        assert.deepEqual(
          rows.map((r) => r.selected),
          [true, false, false, true, false, true, false, true],
        );
        assert.equal(rows[0].target_ref, "O1");
        assert.equal(rows[7].target_ref, "NONE");
        assert.deepEqual(manual, [{ name: "Oil", specification: "" }]);
        assert.equal(await urls(), 0);
      });

    await t.test("failed scan needs an explicit retry, add-only, abort and expiry", async (t) => {
      const { page, $, select, calls, urls } = await render(t, browser, {
        matching: false,
        replies: [504, null, 404, "hold"],
      });
      assert.match(await $(".sharing").textContent(), /without matching/);
      await select("gallery", { name: "bad.jpg", mimeType: "image/jpeg", buffer: Buffer.from("broken") });
      await $("[role=alert]").waitFor();
      assert.equal(await urls(), 0);
      assert.deepEqual(await calls(), []);
      await select();
      await page.getByText("Try again", { exact: true }).waitFor();
      assert.equal((await calls()).length, 1);
      await page.getByText("Try again", { exact: true }).click();
      await $(".product").click();
      assert.equal(await $(".fields select").count(), 0);
      await $(".bar .primary").click();
      await page.getByText(/review expired/).waitFor();
      assert.equal(await urls(), 0);
      await select();
      await page.waitForFunction(() => calls.length === 4);
      await $(".progress button").click();
      assert.equal(await urls(), 0);
      assert.deepEqual(
        (await calls()).map((c) => c.action),
        ["scans", "scans", "apply", "scans"],
      );
      assert.equal((await calls())[0].params.send_items, "false");
    });

    await t.test("stale disclosure and unavailable task prevent silent resubmission", async (t) => {
      const { page, $, select, calls, urls } = await render(t, browser, { replies: [409] });
      await select();
      await page.getByText(/Sharing settings changed/).waitFor();
      assert.equal(await urls(), 0);
      assert.equal(await $(".picker select").isEnabled(), true);
      await page.evaluate(() => {
        card.hass = {
          ...hass,
          states: { ...hass.states, "ai_task.practice_vision": { state: "unavailable", attributes: {} } },
        };
      });
      assert.equal(await $(".capture .primary").isDisabled(), true);
      assert.equal(await $(".capture .secondary").isDisabled(), true);
      assert.equal((await calls()).length, 1);
    });

    await t.test("dismissal and user changes clear the preview without writing", async (t) => {
      const { page, $, select, calls, urls } = await render(t, browser);
      await select();
      await $("dialog[open]").waitFor();
      await page.keyboard.press("Escape");
      await $("dialog").waitFor({ state: "detached" });
      assert.equal(await urls(), 0);
      await select();
      await $("dialog[open]").waitFor();
      await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pagehide")));
      await $("dialog").waitFor({ state: "detached" });
      assert.equal(await urls(), 0);
      await select();
      await $("dialog[open]").waitFor();
      await page.evaluate(() => {
        card.hass = { ...hass, user: { id: "b" } };
      });
      await $("dialog").waitFor({ state: "detached" });
      assert.equal(await urls(), 0);
      await select();
      await $("dialog[open]").waitFor();
      await page.evaluate(() => card.remove());
      assert.equal(await urls(), 0);
      assert.deepEqual(
        (await calls()).map((c) => c.action),
        ["scans", "discard", "scans", "discard", "scans", "discard", "scans", "discard"],
      );
    });

    await t.test("recover progress without replaying a lost response", async (t) => {
      const partial = {
        revision: 1,
        import: {
          state: "partial",
          retryable: [3, 4],
          counts: { added: 1, updated: 0, existing: 0 },
          rows: ["succeeded", "skipped", "uncertain", "failed", "pending"].map((status, i) => ({
            name: lines[i].name,
            specification: "",
            status,
          })),
        },
      };
      const { page, $, select, calls } = await render(t, browser, {
        lines: partial.import.rows.map((r) => line(r.name)),
        replies: [null, "offline", partial, complete],
      });
      await select();
      await $(".bar .primary").click();
      await page.getByText("Check progress", { exact: true }).click();
      await $(".report").waitFor();
      assert.deepEqual(
        (await $(".row .action").allTextContents()).map((s) => s.trim()),
        ["Imported", "Skipped", "Check Bring!", "Failed", "Not attempted"],
      );
      assert.equal(await $(".row input").count(), 2);
      await $(".row input").last().uncheck();
      await $(".bar .primary").click();
      await $(".success").waitFor();
      const requests = await calls();
      assert.deepEqual(
        requests.map((c) => c.action),
        ["scans", "apply", "draft", "retry", "discard"],
      );
      assert.deepEqual(requests[3].body, { revision: 1, entity_id: "todo.practice", indices: [3] });
    });
  });
}
