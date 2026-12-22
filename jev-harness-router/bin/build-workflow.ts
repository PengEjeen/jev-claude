// Bundles src/workflow-core.ts into workflows/jev-fanout.js (the Workflow sandbox has no imports).
// usage: tsx bin/build-workflow.ts [--check] [--out <path>] [--catalog <claudeConfigDir>]
// --check exits 1 when the file (default: the committed one, or --out) is not what a fresh build would produce.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSync } from "esbuild";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const target = join(root, "workflows", "jev-fanout.js");
const CORE = ["// <jev-core:begin>", "// <jev-core:end>"] as const;
const CATALOG = ["// <jev-catalog:begin>", "// <jev-catalog:end>"] as const;
const FORBIDDEN = ["node:", "require(", "process.", "import ", "Date.now"];
const DESCRIPTION_CHARS = 160;
const CATALOG_CHARS = 6000;

const between = (text: string, [begin, end]: readonly [string, string], body: string) => {
  const i = text.indexOf(begin), j = text.indexOf(end);
  if (i < 0 || j < i) throw new Error(`markers ${begin} / ${end} missing in the workflow`);
  return `${text.slice(0, i + begin.length)}\n${body}\n${text.slice(j)}`;
};

function bundleCore(): string {
  const { outputFiles } = buildSync({
    entryPoints: [join(root, "src", "workflow-core.ts")], bundle: true, write: false, format: "iife",
    globalName: "JEV", platform: "neutral", target: "es2022", minify: false, legalComments: "none", logLevel: "silent",
  });
  const code = outputFiles[0]!.text.trimEnd();
  const hit = FORBIDDEN.find(token => code.includes(token));
  if (hit) throw new Error(`bundled core contains "${hit}", which the Workflow sandbox does not allow`);
  return code;
}

/** Skill and MCP descriptions of one config dir; any failure gives an empty catalog. shortcut: sorted by name, the tail is cut at the size cap. */
async function snapshot(configDir: string): Promise<string> {
  const out: { skills: Record<string, string>; servers: Record<string, string> } = { skills: {}, servers: {} };
  try {
    const { cachedCapabilities } = await import("../src/claude-plugins.ts");
    const found = cachedCapabilities(configDir, configDir);
    let size = 0;
    for (const [kind, map] of [["skills", found.skills], ["servers", found.servers]] as const) {
      for (const [name, card] of [...map].sort(([x], [y]) => x.localeCompare(y))) {
        const description = String(card.description ?? "").replace(/\s+/g, " ").trim().slice(0, DESCRIPTION_CHARS);
        size += name.length + description.length + 8;
        if (size > CATALOG_CHARS) break;
        out[kind][name] = description;
      }
    }
  } catch { return "{}"; }
  return Object.keys(out.skills).length || Object.keys(out.servers).length ? JSON.stringify(out) : "{}";
}

export async function build(source: string, catalogDir?: string): Promise<string> {
  const catalog = catalogDir ? await snapshot(catalogDir) : "{}";
  return between(between(source, CORE, bundleCore()), CATALOG, `const JEV_CATALOG = ${catalog}`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const argv = process.argv.slice(2);
  const value = (flag: string) => { const i = argv.indexOf(flag); return i >= 0 ? argv[i + 1] : undefined; };
  try {
    const out = value("--out") ?? target;
    if (argv.includes("--check")) { // checks --out when given, else the committed file
      const current = readFileSync(out, "utf8");
      if (await build(current) !== current) { console.error(`stale: ${out} (run npm run build:workflow)`); process.exit(1); }
    } else writeFileSync(out, await build(readFileSync(target, "utf8"), value("--catalog")));
  } catch (error) {
    console.error(`build-workflow: ${error instanceof Error ? error.message : error}`);
    process.exit(1);
  }
}
