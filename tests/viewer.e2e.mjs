// The viewer in a real browser (Playwright, Chromium): every lens, desktop and 390 px wide, light and
// dark, GM and players; focus, edge toggles, the checks, the players' guarantee, a stable layout,
// and gm-central's positions. Then the editor (?edit): a short mystery built from a blank page,
// on a phone too, and through a host page that fakes gm-central (refusal, suggestion, undo).
//   ONLY=editor runs only the editor's part, ONLY=rulesets only the rulesets' part, ONLY=sheets the sheets', ONLY=advfixes the Dec 2026 editor fixes'.
//   python3 -m http.server 8843 --bind 127.0.0.1 -d web &
//   docker run --rm --network host -v "$PWD":/app -v <node_modules>:/app/node_modules -w /app \
//     -e SHOTS=/app/shots mcr.microsoft.com/playwright:v1.49.1-noble node tests/viewer.e2e.mjs
import { chromium } from "playwright";
import { mkdirSync, readFileSync } from "node:fs";

const BASE = process.env.BASE || "http://127.0.0.1:8843/";
const SHOTS = process.env.SHOTS || "shots";
mkdirSync(SHOTS, { recursive: true });
const doc = JSON.parse(readFileSync(new URL("../web/data/crooked-milestone.json", import.meta.url)));
const ids = (kind) => doc.nodes.filter((n) => n.kind === kind).map((n) => n.id);
// every GM-only string of 20+ characters: none may be anywhere in the players' page, text or markup
const gmStrings = new Set();
const add = (v) => { if (typeof v === "string" && v.length >= 20) gmStrings.add(v); else if (v && typeof v === "object") Object.values(v).forEach(add); };
for (const n of doc.nodes) {
  if (n.visibility === "gm") { add(n.name); add(n.text); add(n.data); }
  add(n.gm); add(n.play);
}
for (const e of doc.edges) add(e.gm);
const escHtml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
const BLOCKED = /ad-|-ad|ads|banner|sponsor/i;   // the user's ad blocker hides these class and id names

let failed = 0;
const expect = (label, cond) => { console.log(`${cond ? "ok  " : "FAIL"} ${label}`); if (!cond) failed++; };
const browser = await chromium.launch();
const LENSES = ["story", "mystery", "cast", "places"];

async function open(viewport, mobile, theme, query = "") {
  const page = await browser.newPage({ viewport, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: mobile ? 2 : 1, colorScheme: theme });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + query, { waitUntil: "load" });
  await page.waitForSelector("body[data-ready]", { timeout: 60000 });
  return { page, errors };
}
const lens = async (page, l) => { await page.click(`.lenses [data-lens="${l}"]`); await page.waitForTimeout(120); };
const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const leaks = async (page) => {
  const html = await page.evaluate(() => document.documentElement.outerHTML + "\n" + document.body.innerText);
  return [...gmStrings].filter((s) => html.includes(s) || html.includes(escHtml(s)));
};
const storyPositions = (page) => page.evaluate(() => [...document.querySelectorAll("svg.story .node[data-id]")].map((g) => `${g.dataset.id}@${g.getAttribute("transform")}`).join("|"));
const shownIds = (page) => page.evaluate(() => [...document.querySelectorAll("#view [data-id]")].map((e) => e.dataset.id));

const ONLY = process.env.ONLY || "";
for (const [dev, viewport, mobile] of ONLY === "editor" || ONLY === "rulesets" || ONLY === "sheets" || ONLY === "advfixes" ? [] : [["desktop", { width: 1366, height: 860 }, false], ["phone", { width: 390, height: 844 }, true]]) {
  for (const theme of ["light", "dark"]) {
    const { page, errors } = await open(viewport, mobile, theme);
    const tag = `${dev} ${theme}`;
    expect(`${tag}: loads with no page error`, (await page.evaluate(() => document.body.dataset.ready)) === "1" && errors.length === 0);
    if (theme === "light") {
      const bad = await page.evaluate((re) => [...document.querySelectorAll("*")].flatMap((el) => [el.id, ...(el.getAttribute("class") || "").split(/\s+/)]).filter((n) => n && new RegExp(re, "i").test(n)), BLOCKED.source);
      expect(`${tag}: no class or id name an ad blocker hides ${bad.slice(0, 3).join(", ")}`, bad.length === 0);
    }
    // ---- GM, every lens
    for (const l of LENSES) {
      await lens(page, l);
      expect(`${tag}: GM ${l}: no horizontal page scroll`, await noHScroll(page));
      expect(`${tag}: GM ${l}: explains itself in a line`, (await page.textContent("#lens-about")).length > 20);
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-gm-${l}.png` });
    }
    if (theme === "light") {
      await lens(page, "story");
      const scenes = ids("scene"), acts = ids("act");
      const shown = await shownIds(page);
      expect(`${tag}: Story shows every act and scene (${scenes.length + acts.length})`, [...scenes, ...acts].every((id) => shown.includes(id)));
      if (!mobile) {
        expect(`${tag}: Story is a diagram on a desktop`, (await page.locator("svg.story").count()) === 1);
        const before = await storyPositions(page);
        await page.reload({ waitUntil: "load" });
        await page.waitForSelector('body[data-ready="1"]');
        expect(`${tag}: the Story layout is the same after a reload`, before === (await storyPositions(page)) && before.length > 0);
        expect(`${tag}: no edge is drawn as a curve or a diagonal`, await page.evaluate(() => [...document.querySelectorAll("svg.story path.edge")].every((p) => !/C/.test(p.getAttribute("d")))));
      } else {
        expect(`${tag}: Story is a list on a phone`, (await page.locator(".outline .o-scene").count()) === scenes.length);
      }
      // focus and context
      await page.evaluate(() => window.__advgraph.select("ama-3"));
      await page.waitForTimeout(150);
      if (!mobile) {
        expect(`${tag}: focus marks the scene`, (await page.locator('svg.story .node.sel[data-id="ama-3"]').count()) === 1);
        const near = await page.locator("svg.story .node.near").count(), dim = await page.locator("svg.story .node.dim").count();
        expect(`${tag}: focus lights its neighbours (${near}) and fades the rest (${dim})`, near >= 3 && dim > 10);
        expect(`${tag}: focus lights the edges between them`, (await page.locator("svg.story .edge.hot").count()) >= 3);
        expect(`${tag}: edge labels show on focus`, (await page.locator("svg.story .edge-label").count()) > 0);
        expect(`${tag}: focus draws where its clues are found, even with those lines hidden`, (await page.locator("svg.story .edge.e-opens.hot").count()) >= 2);
      } else {
        expect(`${tag}: focus marks the scene in the list`, (await page.locator('.o-scene.sel[data-id="ama-3"]').count()) === 1);
        expect(`${tag}: the details open as a sheet`, await page.evaluate(() => document.getElementById("panel").classList.contains("open")));
      }
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-gm-story-focus.png` });
      if (mobile) { await page.click("#sheet-close"); await page.waitForTimeout(250); }
      await page.evaluate(() => window.__advgraph.clearFocus());
      if (!mobile) {
        expect(`${tag}: no edge label without focus`, (await page.locator("svg.story .edge-label").count()) === 0);
        const before = await page.locator("svg.story .edge.e-opens").count();
        await page.click('[data-edge="opens"]');
        const after = await page.locator("svg.story .edge.e-opens").count();
        await page.click('[data-edge="opens"]');
        expect(`${tag}: an edge type can be shown and hidden (${before} → ${after})`, before === 0 && after > 0 && (await page.locator("svg.story .edge.e-opens").count()) === 0);
        await page.click('[data-edge="next"]');
        expect(`${tag}: the next-scene lines can be hidden`, (await page.locator("svg.story .edge.e-next").count()) === 0);
        await page.click('[data-edge="next"]');
      }
      // mystery: every secret and clue, the three clue count
      await lens(page, "mystery");
      const m = await shownIds(page);
      expect(`${tag}: Mystery shows every secret and clue`, [...ids("secret"), ...ids("clue")].every((id) => m.includes(id)));
      const pell = page.locator('.s-card[data-id="secret-pell"] .three').first();
      expect(`${tag}: a secret with one clue says 1/3 in the warning colour`, (await pell.textContent()).includes("1/3") && (await pell.getAttribute("class")).includes("three-short"));
      await page.evaluate(() => window.__advgraph.select("o_lastcaravan"));
      await page.waitForTimeout(150);
      expect(`${tag}: focus in Mystery fades the cards without the clue`, (await page.locator("#view [data-card].faded").count()) > 5 && (await page.locator("#view .clue-row.sel").count()) >= 2);
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-gm-mystery-focus.png` });
      if (mobile) await page.click("#sheet-close");
      await page.evaluate(() => window.__advgraph.clearFocus());
      await lens(page, "cast");
      const c = await shownIds(page);
      expect(`${tag}: Cast shows every NPC and faction`, [...ids("npc"), ...ids("faction")].every((id) => c.includes(id)));
      await lens(page, "places");
      const p = await shownIds(page);
      expect(`${tag}: Places shows every location`, ids("location").every((id) => p.includes(id)));
      // checks: shown on the node, and the Checks tab jumps to it
      await lens(page, "mystery");
      const marked = await page.locator('#view [data-id="secret-pell"] .issue-mark').count();
      await lens(page, "cast");
      expect(`${tag}: issues are marked on the nodes they concern`, marked > 0 && (await page.locator('#view [data-id="drover"] .issue-mark').count()) > 0);
      await page.click('[data-tab="checks"]');
      await page.waitForTimeout(150);
      const issue = doc.issues.find((i) => i.kind === "three_clue_rule" && i.nodes[0] === "secret-pell");
      await page.click(`[data-issue="${issue.id}"]`);
      await page.waitForTimeout(200);
      expect(`${tag}: a check jumps to its node in its lens`, (await page.evaluate(() => document.body.dataset.lens)) === "mystery" &&
        (await page.locator('.s-card.sel[data-id="secret-pell"]').count()) === 1);
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-gm-check-jump.png` });
      await page.click('[data-tab="checks"]');
      await page.click("#runall");
      await page.waitForTimeout(200);
      expect(`${tag}: the browser checks run`, (await page.locator("#live .issue").count()) > 0);
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-gm-checks.png` });
      if (mobile) await page.click("#sheet-close");
      await page.evaluate(() => window.__advgraph.clearFocus());
    }
    // ---- players
    await page.click("#as-players");
    await page.waitForTimeout(250);
    expect(`${tag}: players' view says whose view it is`, (await page.textContent("#who")).includes("Players"));
    for (const l of LENSES) {
      await lens(page, l);
      expect(`${tag}: players ${l}: nothing GM-only drawn`, (await page.locator("#view .gm, #view .gm-mark, #view .gm-pill").count()) === 0);
      expect(`${tag}: players ${l}: no horizontal page scroll`, await noHScroll(page));
      const leaked = await leaks(page);
      expect(`${tag}: players ${l}: none of ${gmStrings.size} GM-only strings in the page`, leaked.length === 0);
      if (leaked.length) console.log("  leaked:", leaked.slice(0, 3));
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-players-${l}.png` });
    }
    if (theme === "light") {
      await lens(page, "story");
      const n = (await shownIds(page)).length;
      expect(`${tag}: players' Story shows only what the seat knows (${n})`, n > 0 && n < 10);
      await page.evaluate(() => window.__advgraph.select("k_lease"));
      await page.waitForTimeout(150);
      expect(`${tag}: players' details hold no GM-only string`, (await leaks(page)).length === 0 && (await page.locator(".gmbox").count()) === 0);
      await page.screenshot({ path: `${SHOTS}/${dev}-${theme}-players-node.png` });
      expect(`${tag}: a GM-only node cannot be picked in the players' view`, !(await page.evaluate(() => window.__advgraph.select("undercurrent"))));
      expect(`${tag}: players' view has no Issues or Query tab`, await page.evaluate(() => document.querySelector('[data-tab="checks"]').hidden && document.querySelector('[data-tab="cypher"]').hidden));
    }
    await page.close();
  }
}

// ---- gm-central: acts and scenes drawn at their own x/y
const gc = JSON.parse(readFileSync(new URL("./fixtures/gm-central-graph.json", import.meta.url)));
if (ONLY !== "editor" && ONLY !== "rulesets" && ONLY !== "sheets" && ONLY !== "advfixes") {
const gcDoc = {
  format: "ofm-adventure/1", revision: "1.0",
  adventure: { id: "bridge", title: { en: "The bridge" }, version: "1", languages: ["en"], tier: "private", owner: "u-gm" },
  nodes: gc.nodes.map((n) => ({ id: n.id, kind: n.type, name: { en: n.label }, visibility: "gm", layout: { x: n.x, y: n.y }, data: { subtitle: n.subtitle } })),
  edges: [
    ...gc.nodes.filter((n) => n.parentActId).map((n) => ({ from: n.id, type: "part_of", to: n.parentActId, visibility: "gm" })),
    ...gc.edges.map((e) => ({ id: e.id, from: e.from, type: "leads_to", to: e.to, visibility: "gm", data: { flow: e.type, label: e.label }, gm: { precondition: e.precondition } })),
  ],
};
{
  const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
  await page.route("**/data/gm-central-example.json", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify(gcDoc) }));
  await page.goto(BASE + "?data=data/gm-central-example.json", { waitUntil: "load" });
  await page.waitForSelector("body[data-ready]");
  const xy = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll("svg.story .node[data-id]")].map((g) => [g.dataset.id, g.getAttribute("transform").match(/[-\d.]+/g).map(Number)])));
  const byX = [...gc.nodes].sort((a, b) => a.x - b.x).map((n) => n.id);
  const byY = [...gc.nodes].sort((a, b) => a.y - b.y).map((n) => n.id);
  expect("gm-central: every act and scene is drawn", gc.nodes.every((n) => xy[n.id]));
  expect("gm-central: in its own x order", byX.every((id, i) => i === 0 || xy[id][0] > xy[byX[i - 1]][0]));
  expect("gm-central: and its own y order", byY.every((id, i) => i === 0 || xy[id][1] >= xy[byY[i - 1]][1]));
  await page.evaluate(() => window.__advgraph.select("6f1c0b52-0b7e-4a39-9a51-1f9a7c3e0a03"));
  await page.screenshot({ path: `${SHOTS}/desktop-light-gm-central.png` });
  await page.close();
}
// ---- embedded in another page (gm-central, AOTM): postMessage in and out
{
  const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
  await page.route("**/embed-host.html", (r) => r.fulfill({ contentType: "text/html", body:
    `<!doctype html><title>host</title><iframe id="f" src="./?embed&lock&players" style="width:1100px;height:700px"></iframe>
     <script>window.got = []; addEventListener("message", (e) => { if (e.origin === location.origin) window.got.push(e.data); });</script>` }));
  await page.goto(BASE + "embed-host.html", { waitUntil: "load" });
  await page.waitForFunction(() => window.got.some((m) => m.advgraph === "ready"), null, { timeout: 60000 });
  const frame = page.frames().find((f) => f !== page.mainFrame());
  expect("embedded: the title and the GM / players switch are hidden", await frame.evaluate(() =>
    getComputedStyle(document.querySelector(".brand")).display === "none" && getComputedStyle(document.querySelector(".controls .seg")).display === "none"));
  await page.evaluate(() => document.getElementById("f").contentWindow.postMessage({ advgraph: "lens", lens: "places" }, location.origin));
  await page.evaluate(() => document.getElementById("f").contentWindow.postMessage({ advgraph: "select", id: "venue" }, location.origin));
  await page.waitForTimeout(300);
  expect("embedded: the host can switch the lens and pick a node", await frame.evaluate(() => document.body.dataset.lens === "places" && !!document.querySelector('.place.sel[data-id="venue"]')));
  await frame.click('.place[data-id="area-snug"] > h4 .name-btn');
  await page.waitForTimeout(200);
  expect("embedded: the host hears what was picked", await page.evaluate(() => window.got.some((m) => m.advgraph === "selected" && m.id === "area-snug")));
  await page.evaluate(() => document.getElementById("f").contentWindow.postMessage({ advgraph: "select", id: "undercurrent" }, location.origin));
  await page.waitForTimeout(200);
  expect("embedded in the players' view: a GM-only node cannot be picked by message", await frame.evaluate(() => !document.querySelector('[data-id="undercurrent"]')));
  await page.close();
}
{
  const { page } = await open({ width: 1366, height: 860 }, false, "light", "?data=data/none.json");
  expect("a missing file says so instead of a blank page", (await page.evaluate(() => document.body.dataset.ready)) === "failed" && (await page.textContent("#view")).includes("could not be loaded"));
  await page.close();
}
}
if (ONLY !== "rulesets" && ONLY !== "sheets" && ONLY !== "advfixes") await import("./editor.e2e.part.mjs").then((m) => m.run({ browser, open, expect, lens, noHScroll, leaks, gmStrings, BASE, SHOTS, BLOCKED, doc }));
if (!ONLY || ONLY === "honours") await import("./honours.e2e.part.mjs").then((m) => m.run({ browser, open, expect, lens, noHScroll, SHOTS }));
if (!ONLY || ONLY === "rulesets") await import("./rulesets.e2e.part.mjs").then((m) => m.run({ browser, expect, noHScroll, BASE, SHOTS }));
if (!ONLY || ONLY === "sheets") await import("./sheets.e2e.part.mjs").then((m) => m.run({ browser, expect, noHScroll, BASE, SHOTS }));
if (!ONLY || ONLY === "advfixes") await import("./advfixes.e2e.part.mjs").then((m) => m.run({ browser, expect, BASE, SHOTS }));
await browser.close();
process.exit(failed ? 1 : 0);
