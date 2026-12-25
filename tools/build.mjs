// Bundle local code only. QuickJS provides crypto; the renderer supplies site settings.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { build } from "esbuild";
const output = "nginx/generated/gateway.min.js";
const result = await build({
  entryPoints: ["nginx/gateway.js"],
  outfile: output,
  bundle: true,
  minify: true,
  format: "esm",
  platform: "neutral",
  target: "es2020",
  external: ["crypto", "./settings.js"],
  legalComments: "none",
  charset: "utf8",
  metafile: true,
  write: false,
});
// NGINX calls the methods on the default export by name. Never mangle properties.
const entry = result.metafile.outputs[output];
assert.deepEqual(entry.exports, ["default"]);
assert(
  entry.imports.every((dep) => dep.external && dep.kind === "import-statement"),
);
assert.deepEqual([...new Set(entry.imports.map((dep) => dep.path))].sort(), [
  "./settings.js",
  "crypto",
]);
await mkdir("nginx/generated", { recursive: true });
await writeFile(output, result.outputFiles[0].contents);
console.log(`${output}: ${entry.bytes} bytes`);
