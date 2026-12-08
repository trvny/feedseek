import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { build } from "vite";
import tailwindcss from "@tailwindcss/vite";

const root = fileURLToPath(new URL(".", import.meta.url));
const outDir = fileURLToPath(new URL("./.cache/reader-ui/", import.meta.url));
await build({
  root,
  configFile: false,
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  plugins: [tailwindcss()],
  build: {
    outDir,
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: {
      entry: fileURLToPath(new URL("./ui/main.jsx", import.meta.url)),
      name: "FeedseekUI",
      formats: ["iife"],
      fileName: () => "ui.js",
      cssFileName: "ui",
    },
  },
});
const [js, rawCss] = await Promise.all(["ui.js", "ui.css"].map(name => readFile(new URL("./.cache/reader-ui/" + name, import.meta.url), "utf8")));
// No math rendering in Reader. Omit SDK's unused remote KaTeX fonts.
const css = rawCss.replace(/@font-face\s*\{[^{}]*\}/g, rule => /font-family:KaTeX_/i.test(rule) ? "" : rule);
if (Array.from(css.matchAll(/url\(([^)]*)\)/gi)).some(([, url]) => !url.trim().replace(/^["']/, "").startsWith("data:"))) throw new Error("Reader UI contains non-inline CSS assets");
if (Buffer.byteLength(js) + Buffer.byteLength(css) > 500_000) throw new Error("Reader UI exceeds 500 KB budget");
await mkdir(new URL("./.cache/", import.meta.url), { recursive: true });
// Escape closing tags before embedding bundled source in an HTML resource.
const style = css.replace(/<\/style/gi, "<\\/style");
const script = js.replace(/<\/script/gi, "<\\/script");
await writeFile(new URL("./.cache/reader-ui.js", import.meta.url), "export const READER_UI_CSS = " + JSON.stringify(style) + ";\nexport const READER_UI_JS = " + JSON.stringify(script) + ";\n");
