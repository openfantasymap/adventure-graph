// The viewer in a real browser (Playwright, Chromium), desktop and 390 px wide.
//   python3 -m http.server 8843 --bind 127.0.0.1 -d web &
//   docker run --rm --network host -v "$PWD":/app -v <node_modules>:/app/node_modules -w /app \
//     -e SHOTS=/app/shots mcr.microsoft.com/playwright:v1.49.1-noble node tests/viewer.e2e.mjs
import { chromium } from "playwright";
import { mkdirSync, readFileSync } from "node:fs";

const BASE = process.env.BASE || "http://127.0.0.1:8843/";
const SHOTS = process.env.SHOTS || "shots";
mkdirSync(SHOTS, { recursive: true });
const doc = JSON.parse(readFileSync(new URL("../web/data/crooked-milestone.json", import.meta.url)));
// every GM-only string of 20+ characters: none may be on the page in the players' view
const gmStrings = new Set();
for (const n of doc.nodes) {
  const add = (v) => { if (typeof v === "string" && v.length >= 20) gmStrings.add(v); else if (v && typeof v === "object") Object.values(v).forEach(add); };
  if (n.visibility === "gm") { add(n.name); add(n.text); add(n.data); }
  add(n.gm); add(n.play);
}
let failed = 0;
const expect = (label, cond) => { console.log(`${cond ? "ok  " : "FAIL"} ${label}`); if (!cond) failed++; };
const browser = await chromium.launch();
for (const [name, viewport, mobile] of [["desktop", { width: 1366, height: 860 }, false], ["phone", { width: 390, height: 844 }, true]]) {
  const page = await browser.newPage({ viewport, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: mobile ? 2 : 1 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE, { waitUntil: "load" });
  await page.waitForSelector('body[data-ready="1"]', { timeout: 60000 });
  expect(`${name}: loads with no page error`, errors.length === 0);
  const nodes = await page.locator("svg .node").count();
  expect(`${name}: GM view draws every node (${nodes})`, nodes === doc.nodes.length);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  expect(`${name}: no horizontal scroll`, !overflow);
  await page.screenshot({ path: `${SHOTS}/${name}-1-gm.png` });
  await page.evaluate(() => window.__advgraph.select("secret-teodor"));
  await page.waitForTimeout(200);
  expect(`${name}: a GM-only field shows in the GM view`, (await page.locator(".gmbox, .tag.gm").count()) > 0);
  await page.screenshot({ path: `${SHOTS}/${name}-2-gm-node.png`, fullPage: mobile });
  await page.click("#as-players");
  await page.waitForTimeout(300);
  const pnodes = await page.locator("svg .node").count();
  expect(`${name}: players' view draws fewer nodes (${pnodes})`, pnodes > 0 && pnodes < nodes);
  expect(`${name}: players' view has no GM-only node`, (await page.locator("svg .node.gm").count()) === 0);
  await page.evaluate(() => window.__advgraph.select("k_lease"));
  await page.waitForTimeout(200);
  const text = await page.evaluate(() => document.body.innerText);
  const leaks = [...gmStrings].filter((s) => text.includes(s));
  expect(`${name}: players' page holds none of ${gmStrings.size} GM-only strings`, leaks.length === 0);
  if (leaks.length) console.log("  leaked:", leaks.slice(0, 3));
  await page.screenshot({ path: `${SHOTS}/${name}-3-players.png`, fullPage: mobile });
  await page.click("#as-gm");
  await page.click('[data-tab="checks"]');
  await page.click("#runall");
  await page.waitForTimeout(200);
  expect(`${name}: the browser checks run`, (await page.locator("#live .issue").count()) > 0);
  await page.screenshot({ path: `${SHOTS}/${name}-4-checks.png`, fullPage: mobile });
  await page.close();
}
await browser.close();
process.exit(failed ? 1 : 0);
