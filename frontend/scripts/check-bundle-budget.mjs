import { gzipSync } from "node:zlib";
import { readdir, readFile } from "node:fs/promises";

const assets = await readdir(new URL("../dist/assets/", import.meta.url));
const budgets = [
  { pattern: /^index-.*\.js$/, label: "initial application", maxGzipKb: 110 },
  { pattern: /^TrafficMap-.*\.js$/, label: "lazy map", maxGzipKb: 325 },
  {
    pattern: /^maplibre-gl-worker-.*\.js$/,
    label: "map worker",
    maxGzipKb: 175,
  },
];

for (const budget of budgets) {
  const file = assets.find((name) => budget.pattern.test(name));
  if (!file) throw new Error(`Missing ${budget.label} bundle.`);
  const bytes = await readFile(
    new URL(`../dist/assets/${file}`, import.meta.url),
  );
  const gzipKb = gzipSync(bytes).byteLength / 1024;
  console.log(`${budget.label}: ${gzipKb.toFixed(2)} KB gzip (${file})`);
  if (gzipKb > budget.maxGzipKb) {
    throw new Error(
      `${budget.label} exceeds ${budget.maxGzipKb} KB gzip budget (${gzipKb.toFixed(2)} KB).`,
    );
  }
}
