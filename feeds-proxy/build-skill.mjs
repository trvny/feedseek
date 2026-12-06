import { createHash, randomUUID } from "node:crypto";
import { mkdirSync, openSync, fstatSync, readSync, closeSync, constants, writeFileSync, renameSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { load, JSON_SCHEMA } from "js-yaml";

// Explicit public source. No directory discovery or arbitrary path input.
const path = fileURLToPath(new URL("../plugins/feedseek/skills/feedseek-discovery/SKILL.md", import.meta.url));
/** Bounded read of the explicit public skill; reject size changes. */
function readSkill() {
  const fd = openSync(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
  try {
    const info = fstatSync(fd);
    if (!info.isFile() || info.size > 4096) throw new Error("Invalid or oversized public skill");
    const buffer = Buffer.alloc(info.size + 1);
    let offset = 0;
    while (offset < buffer.length) {
      const count = readSync(fd, buffer, offset, buffer.length - offset, null);
      if (!count) break;
      offset += count;
    }
    if (offset !== info.size) throw new Error("Skill changed during read");
    return buffer.subarray(0, offset);
  } finally { closeSync(fd); }
}
const bytes = readSkill();
const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
const yaml = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(text)?.[1];
if (!yaml) throw new Error("Missing skill frontmatter");
const frontmatter = load(yaml, { schema: JSON_SCHEMA });
if (frontmatter?.name !== "feedseek-discovery" || typeof frontmatter.description !== "string" || !frontmatter.description.trim() || frontmatter.description.length > 1024) throw new Error("Invalid skill identity");
const uri = "skill://feedseek-discovery/SKILL.md";
const entry = { uri, frontmatter, resources: [{ uri, digest: `sha256:${createHash("sha256").update(bytes).digest("hex")}`, size: bytes.length }] };
const file = { uri, mimeType: "text/markdown", text };
const dir = new URL("./.cache/", import.meta.url);
mkdirSync(dir, { recursive: true });
const temp = new URL(`skill-${randomUUID()}.tmp`, dir);
try {
  writeFileSync(temp, `export const SKILL_ENTRY = ${JSON.stringify(entry)};\nexport const SKILL_FILE = ${JSON.stringify(file)};\n`, { flag: "wx" });
  if (!readSkill().equals(bytes)) throw new Error("Skill changed during build");
  renameSync(temp, new URL("skill.js", dir));
} finally { rmSync(temp, { force: true }); }
