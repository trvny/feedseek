import { Script } from "node:vm";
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
  const hostWindow = dom.window;
  t.after(() => hostWindow.close());
  const document = hostWindow.document;
  const byId = id => document.getElementById(id);
  const entry = {
    id: "openai:abc", title: "Test article", source: "OpenAI",
    source_key: "openai", url: "https://example.com/article", summary: "Summary",
  };
  const requests = [];
  let pendingUse = null;
  const reply = (message, result) => hostWindow.queueMicrotask(() => hostWindow.dispatchEvent(new hostWindow.MessageEvent("message", {
    source: hostWindow, data: { jsonrpc: "2.0", id: message.id, result },
  })));
  hostWindow.matchMedia = () => ({ matches: true, addEventListener() { /* fixed viewport */ }, removeEventListener() { /* fixed viewport */ } });
  hostWindow.openai = { setWidgetState(state) { hostWindow.openai.widgetState = state; } };
  hostWindow.postMessage = message => {
    requests.push(message);
    if (message.method === "ui/initialize") {
      reply(message, { hostContext: { theme: "dark", displayMode: "fullscreen", safeAreaInsets: { top: 56 } }, hostCapabilities: { message: { text: true } } });
    } else if (message.method === "tools/call" && message.params.name === "feedseek_reader_open") {
      reply(message, { structuredContent: { count: 1, entries: [entry], truncated: true } });
    } else if (message.method === "tools/call" && message.params.name === "fetch") {
      reply(message, { structuredContent: { title: entry.title, text: "Full text", url: entry.url } });
    } else if (message.method === "ui/update-model-context") {
      pendingUse = message;
    } else if (message.method === "ui/message") {
      reply(message, {});
    }
  };
  assert.equal(document.querySelectorAll("script[src], link[href]").length, 0);
  assert.equal(document.scripts.length, 2);
  for (const script of document.scripts) new Script(script.textContent).runInContext(dom.getInternalVMContext());
  await until(() => document.querySelector(".pick input"));
  assert.equal(document.documentElement.dataset.theme, "dark");
  assert.equal(document.documentElement.style.getPropertyValue("--host-top"), "56px");
  assert.match(byId("coverage").textContent, /1 story/);
  assert.ok(byId("coverage").querySelector('[data-color="warning"]'));
  assert.equal(byId("selection-bar").hidden, true);

  document.querySelector(".story").click();
  await until(() => byId("article-text").textContent === "Full text");
  assert.equal(byId("reader-scroll").hasAttribute("data-preview-open"), true);
  byId("back").click();
  assert.equal(byId("reader-scroll").hasAttribute("data-preview-open"), false);

  document.querySelector(".pick input").click();
  assert.equal(byId("selection-bar").hidden, false);
  assert.match(byId("use").textContent, /1\/20/);
  assert.equal(byId("use").dataset.variant, "solid");
  assert.equal(hostWindow.openai.widgetState.selected[0].id, entry.id);

  byId("use").click();
  assert.ok(pendingUse);
  assert.equal(byId("use").disabled, true);
  byId("use").click();
  assert.equal(requests.filter(message => message.method === "ui/update-model-context").length, 1);
  assert.equal(pendingUse.params.structuredContent.entries[0].id, entry.id);
  reply(pendingUse, {});
  await until(() => !byId("use").disabled);
  assert.match(byId("action-status").textContent, /shared/);
  byId("send").click();
  await until(() => byId("action-status").textContent.includes("sent to chat"));
  assert.equal(requests.filter(message => message.method === "ui/message").length, 1);

  byId("clear").click();
  assert.equal(byId("selection-bar").hidden, true);
  assert.equal(document.querySelector(".pick input").checked, false);
});
