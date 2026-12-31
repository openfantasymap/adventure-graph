// Two fixes found writing a real book's platform adventures (Dec 2026), run by tests/viewer.e2e.mjs
// (ONLY=advfixes). Details leads with a scene's "notes" and shows its other GM fields (a saved
// file sorts keys, so the first key alone was "momentum"); each one is edited on its own. A check
// of another rules system shows its own words and a Difficulty, not the SRD's skills and DCs, and
// editing it keeps the card's name. Everything is invented.
import { readFileSync } from "node:fs";

export async function run({ browser, expect, BASE, SHOTS }) {
  const fixture = readFileSync(new URL("./fixtures/advfixes-adventure.json", import.meta.url), "utf8");
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/advfixes-host.html", (r) => r.fulfill({ contentType: "text/html", body: `<!doctype html><title>host</title>
    <style>body{margin:0} iframe{width:1366px;height:900px;border:0}</style>
    <iframe id="f" src="./?edit&embed&lock&lens=story"></iframe>
    <script type="module">
      const f = document.getElementById("f");
      let doc = ${fixture};
      window.got = [];
      addEventListener("message", (e) => {
        if (e.origin !== location.origin || e.source !== f.contentWindow) return;
        const m = e.data; window.got.push(m);
        if (m.advgraph === "ready" && !window.loaded) { window.loaded = true; f.contentWindow.postMessage({ advgraph: "load", doc }, location.origin); }
        else if (m.advgraph === "edit") {
          Promise.all([import("./ops.js"), import("./checks.js")]).then(([O, C]) => { doc = O.applyOps(doc, m.ops).doc; window.doc = doc; doc.issues = C.evaluate(doc); f.contentWindow.postMessage({ advgraph: "applied", clientId: m.clientId, doc, issues: doc.issues }, location.origin); });
        }
      });
    </script>` }));
  await page.goto(BASE + "advfixes-host.html", { waitUntil: "load" });
  await page.waitForFunction(() => window.got && window.got.filter((m) => m.advgraph === "ready").length >= 2, null, { timeout: 60000 });
  const frame = page.frames().find((x) => x !== page.mainFrame());
  const edits = () => page.evaluate(() => window.got.filter((m) => m.advgraph === "edit").map((m) => m.ops));

  // a scene: notes first, then momentum and threat, each its own field
  await frame.evaluate(() => window.__advgraph.select("the-dock"));
  await frame.waitForSelector('#tab-node [data-field="gm"]', { timeout: 5000 });
  expect("advfixes: Details leads with the scene's notes", (await frame.inputValue('#tab-node [data-field="gm"]')).startsWith("The harbourmaster is late"));
  expect("advfixes: and shows its other GM fields", (await frame.inputValue('#tab-node [data-field="gm:momentum"]')).includes("hidden hatch") && (await frame.inputValue('#tab-node [data-field="gm:threat"]')).includes("crane"));
  await page.screenshot({ path: `${SHOTS}/advfixes-scene-gm-fields.png` });
  await frame.fill('#tab-node [data-field="gm:threat"]', "A crane swings loose over the gangway.");
  await frame.dispatchEvent('#tab-node [data-field="gm:threat"]', "change");
  await page.waitForFunction(() => window.got.some((m) => m.advgraph === "edit"), null, { timeout: 5000 });
  const [ops] = await edits();
  const set = ops?.[0]?.set?.gm || {};
  expect("advfixes: editing one GM field changes that field only, keeping its other language", Object.keys(set).join() === "threat" && set.threat?.en === "A crane swings loose over the gangway." && set.threat?.it === "Una gru si sgancia.");

  // another system's check: its words and Difficulty
  await frame.evaluate(() => window.__advgraph.select("check-dock"));
  await frame.waitForSelector('#tab-node [data-field="difficulty"]', { timeout: 5000 });
  expect("advfixes: a check of another system offers no SRD skills or DCs", !(await frame.$('#tab-node select[data-field="check"]')) && !(await frame.$('#tab-node [data-field="dc"]')));
  expect("advfixes: it shows its own check and Difficulty", (await frame.inputValue('#tab-node [data-field="check"]')) === "Daring + Conn" && (await frame.inputValue('#tab-node [data-field="difficulty"]')) === "2");
  await frame.fill('#tab-node [data-field="difficulty"]', "3");
  await frame.dispatchEvent('#tab-node [data-field="difficulty"]', "change");
  await page.waitForFunction(() => window.got.filter((m) => m.advgraph === "edit").length >= 2, null, { timeout: 5000 });
  const last = (await edits()).at(-1)?.[0]?.set || {};
  expect("advfixes: the Difficulty is saved and the card keeps its name", last.data?.difficulty === 3 && last.data?.check === "Daring + Conn" && !last.name);
  await page.screenshot({ path: `${SHOTS}/advfixes-check-other-system.png` });
  expect("advfixes: no page errors", !errors.length, errors.join(" | "));
  await page.close();
}
