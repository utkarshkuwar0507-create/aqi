import {copyFile, mkdir} from "node:fs/promises";
import {fileURLToPath} from "node:url";

const root = new URL("../", import.meta.url);
const dist = new URL("sites/airscope-aqi/dist/", root);
const files = {
  "web/index.html": "index.html",
  "web/styles.css": "static/styles.css",
  "web/observatory.css": "static/observatory.css",
  "web/dashboard.js": "static/dashboard.js",
  "web/india.js": "static/india.js",
  "web/world.js": "static/world.js",
  "web/india/catalog.json": "static/india/catalog.json",
  "web/india/map.json": "static/india/map.json",
  "web/india/world.json": "static/india/world.json",
  "docs/results/bengaluru-cams.csv": "study/bengaluru-cams.csv",
  "docs/results/bengaluru-run.json": "study/bengaluru-run.json",
  "docs/REPORT.md": "study/REPORT.md",
};

await Promise.all(["static/india/", "study/"].map(path => mkdir(new URL(path, dist), {recursive: true})));
await Promise.all(Object.entries(files).map(([source, target]) =>
  copyFile(new URL(source, root), new URL(target, dist))
));
console.log("Dashboard export: " + fileURLToPath(dist));
