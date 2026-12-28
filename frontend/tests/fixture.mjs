import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const bundle = fileURLToPath(
  new URL("../../custom_components/shopping_ocr/www/shopping-ocr-card.js", import.meta.url),
);
const file = fileURLToPath(new URL("../../tests/fixtures/german-note.jpg", import.meta.url));

export function line(name, overrides = {}) {
  return {
    name,
    raw: name,
    specification: "",
    match: "new",
    ref: "NONE",
    uncertain: false,
    crossed_out: false,
    ...overrides,
  };
}

export async function render(
  t,
  browser,
  { phone = false, matching = true, lines = [line("Coffee")], candidates, replies = [] } = {},
) {
  const page = await browser.newPage({
    viewport: phone ? { width: 360, height: 720 } : { width: 1280, height: 840 },
    hasTouch: phone,
    colorScheme: phone ? "dark" : "light",
  });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push("Browser console error");
  });
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  page.setDefaultTimeout(4000);
  await page.setContent(`<!doctype html>
    <style>
      body {font: ${phone ? 18 : 16}px Georgia,serif; max-width:440px;
        --primary-color:#036c73; --text-primary-color:white; --primary-text-color:#111;
        --card-background-color:white; --secondary-text-color:#454545;
        --divider-color:#888; --warning-color:orange; --success-color:green;
        --secondary-background-color:#eee; }
      @media(prefers-color-scheme: dark) {
        body {--primary-color:#7cedc2;--text-primary-color:#121212;
          --primary-text-color:#fff; --card-background-color:#222;
          --secondary-text-color:#eee; --secondary-background-color:#111;}
      }
      ha-card{background:var(--card-background-color)}
    </style>`);
  await page.addScriptTag({ path: bundle, type: "module" });
  await page.evaluate(
    async ({ phone, matching, lines, candidates, replies }) => {
      await customElements.whenDefined("shopping-ocr-card");
      // Reserve the space an HA icon occupies inside each shadow root.
      customElements.define(
        "ha-icon",
        class extends HTMLElement {
          connectedCallback() {
            this.style.width = this.style.height = "var(--mdc-icon-size)";
          }
        },
      );
      window.liveUrls = new Set();
      const { createObjectURL, revokeObjectURL } = URL;
      URL.createObjectURL = (blob) => {
        const url = createObjectURL(blob);
        liveUrls.add(url);
        return url;
      };
      URL.revokeObjectURL = (url) => {
        liveUrls.delete(url);
        revokeObjectURL(url);
      };
      const entity = (name) => ({ state: "unknown", attributes: { friendly_name: name } });
      const config = {
        lists: ["todo.practice", "todo.weekend"],
        task_id: "ai_task.practice_vision",
        send_items: matching,
      };
      window.calls = [];
      let draft;
      window.hass = {
        language: phone ? "de" : "en",
        user: { id: "a" },
        connected: true,
        entities: { "todo.practice": { platform: "bring" }, "todo.other": { platform: "other" } },
        states: {
          "todo.practice": entity("Practice"),
          "todo.weekend": entity("Weekend"),
          "ai_task.practice_vision": entity("Practice Vision"),
        },
        async fetchWithAuth(path, { method = "GET", body, signal }) {
          const { pathname, searchParams } = new URL(path, "http://localhost");
          const action = pathname.split("/").at(-1);
          if (action === "config") return Response.json(config);
          if (method === "DELETE") {
            calls.push({ action: "discard" });
            return new Response(null, { status: 204 });
          }
          if (action === "scans") {
            const image = await createImageBitmap(body);
            const data = new TextDecoder().decode(await body.arrayBuffer());
            calls.push({
              action,
              params: Object.fromEntries(searchParams),
              type: body.type,
              width: image.width,
              height: image.height,
              exif: data.includes("Exif\0\0"),
            });
            image.close();
            draft = {
              scan_id: "draft",
              entity_id: searchParams.get("entity_id"),
              revision: 0,
              lines,
              candidates: matching ? (candidates ?? { open_items: [], recent_items: [] }) : null,
            };
          } else calls.push({ action, body: body && JSON.parse(body) });
          const reply = replies.shift();
          if (reply === "hold")
            return new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
          if (reply === "offline") throw new TypeError("Connection lost");
          if (typeof reply === "number") return Response.json({}, { status: reply });
          return Response.json({ ...draft, ...reply });
        },
      };
      window.card = document.createElement("shopping-ocr-card");
      card.setConfig({
        type: "custom:shopping-ocr-card",
        entity: "todo.practice",
        additional_lists: ["todo.weekend"],
      });
      card.hass = hass;
      document.body.append(card);
    },
    { phone, matching, lines, candidates, replies },
  );
  const $ = (s) => page.locator(s);
  await $(".capture").waitFor();
  const select = async (source = "gallery", photo = file) => {
    const chooser = page.waitForEvent("filechooser");
    await $(".capture " + (source === "camera" ? ".primary" : ".secondary")).click();
    const picker = await chooser;
    assert.equal(await picker.element().getAttribute("id"), source);
    assert.equal(await picker.element().getAttribute("capture"), source === "camera" ? "environment" : null);
    await picker.setFiles(photo);
  };
  return {
    page,
    $,
    select,
    calls: () => page.evaluate(() => calls),
    urls: () => page.evaluate(() => liveUrls.size),
  };
}

// A landscape JPEG with EXIF orientation 6 should upload as a portrait.
export async function rotated(page) {
  const jpeg = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 3000;
    canvas.height = 1500;
    return canvas.toDataURL("image/jpeg").split(",")[1];
  });
  const pixels = Buffer.from(jpeg, "base64");
  const orientation = Buffer.from(
    "ffe100224578696600004d4d002a00000008000101120003000000010006000000000000",
    "hex",
  );
  return {
    name: "synthetic.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.concat([pixels.subarray(0, 2), orientation, pixels.subarray(2)]),
  };
}
