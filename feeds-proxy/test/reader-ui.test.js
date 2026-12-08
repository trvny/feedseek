import test from "node:test";
import assert from "node:assert/strict";
import { setImmediate } from "node:timers/promises";
import { JSDOM, VirtualConsole } from "jsdom";
import { READER_HTML } from "../src/reader.js";

async function until(predicate) {
  for (let i = 0; i < 50; i++) {
    if (predicate()) return;
    await setImmediate();
  }
  assert.ok(predicate(), "Expected UI state was not reached");
}

test("Reader SDK UI preserves host RPCs, selection and mobile preview", async (t) => {
  const dom = new JSDOM(READER_HTML, {
    url: "https://widget.invalid/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
    virtualConsole: new VirtualConsole(),
  });
  const w = dom.window;
  t.after(() => w.close());
  const d = w.document;
  const byId = id => d.getElementById(id);
  const entry = {
    id: "openai:abc", title: "Test article", source: "OpenAI",
    source_key: "openai", url: "https://example.com/article", summary: "Summary",
  };
  const requests = [];
  let pendingUse;
  const reply = (m, result) => w.queueMicrotask(() => w.dispatchEvent(new w.MessageEvent("message", {
    source: w, data: { jsonrpc: "2.0", id: m.id, result },
  })));
  w.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} });
  w.openai = { setWidgetState(state) { w.openai.widgetState = state; } };
  w.postMessage = m => {
    requests.push(m);
    if (m.method === "ui/initialize") {
      reply(m, { hostContext: { theme: "dark", displayMode: "fullscreen", safeAreaInsets: { top: 56 } }, hostCapabilities: { message: { text: true } } });
    } else if (m.method === "tools/call" && m.params.name === "feedseek_reader_open") {
      reply(m, { structuredContent: { count: 1, entries: [entry], truncated: true } });
    } else if (m.method === "tools/call" && m.params.name === "fetch") {
      reply(m, { structuredContent: { title: entry.title, text: "Full text", url: entry.url } });
    } else if (m.method === "ui/update-model-context") {
      pendingUse = m;
    } else if (m.method === "ui/message") {
      reply(m, {});
    }
  };
  assert.equal(d.querySelectorAll("script[src], link[href]").length, 0);
  assert.equal(d.scripts.length, 2);
  for (const script of d.scripts) w.eval(script.textContent);
  await until(() => d.querySelector(".pick input"));
  assert.equal(d.documentElement.dataset.theme, "dark");
  assert.equal(d.documentElement.style.getPropertyValue("--host-top"), "56px");
  assert.match(byId("coverage").textContent, /1 story/);
  assert.ok(byId("coverage").querySelector('[data-color="warning"]'));
  assert.equal(byId("selection-bar").hidden, true);

  d.querySelector(".story").click();
  await until(() => byId("article-text").textContent === "Full text");
  assert.equal(byId("reader-scroll").hasAttribute("data-preview-open"), true);
  byId("back").click();
  assert.equal(byId("reader-scroll").hasAttribute("data-preview-open"), false);

  d.querySelector(".pick input").click();
  assert.equal(byId("selection-bar").hidden, false);
  assert.match(byId("use").textContent, /1\/20/);
  assert.equal(byId("use").dataset.variant, "solid");
  assert.equal(w.openai.widgetState.selected[0].id, entry.id);

  byId("use").click();
  assert.ok(pendingUse);
  assert.equal(byId("use").disabled, true);
  byId("use").click();
  assert.equal(requests.filter(m => m.method === "ui/update-model-context").length, 1);
  assert.equal(pendingUse.params.structuredContent.entries[0].id, entry.id);
  reply(pendingUse, {});
  await until(() => !byId("use").disabled);
  assert.match(byId("action-status").textContent, /shared/);
  byId("send").click();
  await until(() => byId("action-status").textContent.includes("sent to chat"));
  assert.equal(requests.filter(m => m.method === "ui/message").length, 1);

  byId("clear").click();
  assert.equal(byId("selection-bar").hidden, true);
  assert.equal(d.querySelector(".pick input").checked, false);
});
