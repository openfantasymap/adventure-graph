// Sheets on NPC and pregen nodes (MODEL.md §2.4, EDITOR.md), run by tests/viewer.e2e.mjs
// (ONLY=sheets): a host page loads an adventure with sheets and sends the summaries (`sheets`).
// The Cast lens marks who has a sheet; Details shows the compact read-only summary, "Open the
// sheet" (posts `sheet-open`), "Who can see the sheet" (an ordinary edit) and, for an NPC with
// none, "Give them a sheet". The players' view shows nothing of a GM-only sheet: not its mark,
// not a string of it. At 390 px, light in English and dark in Italian. Everything is invented.
import { readFileSync } from "node:fs";

const GM_SHEET = ["second ledger", "Boarding cutlass", "ninth knot", "Knot-seller"];

export async function run({ browser, expect, noHScroll, BASE, SHOTS }) {
  const fixture = readFileSync(new URL("./fixtures/sheets-adventure.json", import.meta.url), "utf8");
  for (const [theme, lang] of [["light", "en"], ["dark", "it"]]) {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("dialog", (d) => d.accept());
    await page.route("**/sheets-host.html", (r) => r.fulfill({ contentType: "text/html", body: `<!doctype html><meta name="viewport" content="width=device-width"><title>host</title>
      <style>body{margin:0} iframe{width:390px;height:844px;border:0}</style>
      <iframe id="f" src="./?edit&embed&lock&lens=cast&theme=${theme}"></iframe>
      <script type="module">
        const f = document.getElementById("f");
        let doc = ${fixture};
        const hp = "${lang === "it" ? "Punti ferita" : "Hit points"}";
        const sheets = () => f.contentWindow.postMessage({ advgraph: "sheets", lang: "${lang}", template: { id: "dnd5e", title: "D&D 5e (2024)" }, summaries: {
          "captain-varn": { name: "Captain Ilse Varn", template: "D&D 5e (2024)", tracks: [{ label: hp, value: 27, max: 27 }], stats: [{ label: "AC", value: 15 }, { label: "WIS", value: 16 }] },
          "tide-witch": { name: "The Tide Witch", template: "Essential", tracks: [{ label: "Wounds", value: 0, max: 3 }], stats: [{ label: "Spirit", value: "d10" }] },
          "pregen-lamplighter": { name: "Oda", template: "D&D 5e (2024)", tracks: [{ label: hp, value: 9, max: 9 }], stats: [{ label: "AC", value: 13 }] } } }, location.origin);
        window.got = [];
        addEventListener("message", (e) => {
          if (e.origin !== location.origin || e.source !== f.contentWindow) return;
          const m = e.data; window.got.push(m);
          if (m.advgraph === "ready" && !window.loaded) { window.loaded = true; f.contentWindow.postMessage({ advgraph: "load", doc }, location.origin); sheets(); }
          else if (m.advgraph === "edit") {   // the host applies it and runs the checks, as gm-central does with the library
            Promise.all([import("./ops.js"), import("./checks.js")]).then(([O, C]) => { doc = O.applyOps(doc, m.ops).doc; doc.issues = C.evaluate(doc); f.contentWindow.postMessage({ advgraph: "applied", clientId: m.clientId, doc, issues: doc.issues }, location.origin); sheets(); });
          }
        });
        window.audience = (a) => f.contentWindow.postMessage({ advgraph: "audience", audience: a }, location.origin);
      </script>` }));
    await page.goto(BASE + "sheets-host.html", { waitUntil: "load" });
    await page.waitForFunction(() => window.got && window.got.filter((m) => m.advgraph === "ready").length >= 2, null, { timeout: 60000 });
    const frame = page.frames().find((x) => x !== page.mainFrame());
    const tag = `sheets ${theme} ${lang}`;
    const sent = (kind) => page.evaluate((k) => window.got.filter((m) => m.advgraph === k), kind);

    // the Cast lens: who has a sheet
    await frame.waitForSelector('.cast [data-id="captain-varn"] [data-sheet-mark]', { timeout: 10000 });
    const marked = await frame.evaluate(() => [...document.querySelectorAll(".cast .c-row[data-id]")].filter((r) => r.querySelector("[data-sheet-mark]")).map((r) => r.dataset.id).sort());
    expect(`${tag}: the cast marks who has a sheet (not the goblin)`, marked.join() === "captain-varn,tide-witch");
    const markTitle = await frame.getAttribute('.cast [data-id="captain-varn"] [data-sheet-mark]', "title");
    expect(`${tag}: the mark says what it is`, markTitle === (lang === "it" ? "Ha una scheda del personaggio" : "Has a character sheet"));
    expect(`${tag}: the cast does not scroll sideways`, await noHScroll(frame));
    await page.screenshot({ path: `${SHOTS}/sheets-cast-${theme}-${lang}.png` });

    // Details: the summary the host supplied, read-only
    await frame.evaluate(() => window.__advgraph.select("captain-varn"));
    await frame.waitForSelector('#tab-node [data-sheet-box="has"] [data-sheet-summary]', { timeout: 5000 });
    const box = await frame.textContent('#tab-node [data-sheet-box="has"]');
    expect(`${tag}: Details shows the name, a track and a few stats`, box.includes("Captain Ilse Varn") && box.includes(lang === "it" ? "Punti ferita" : "Hit points") && box.includes("27 / 27") && box.includes("AC") && box.includes("15"));
    expect(`${tag}: and which sheet it is`, box.includes("D&D 5e (2024)") && box.includes(lang === "it" ? "Scheda del personaggio" : "Character sheet"));
    expect(`${tag}: nothing of the raw sheet is in the page`, !(await frame.content()).includes("second ledger") && !(await frame.content()).includes("Boarding cutlass"));
    expect(`${tag}: the summary has no input (read-only)`, (await frame.locator("#tab-node [data-sheet-summary] input, #tab-node [data-sheet-summary] textarea").count()) === 0);
    await frame.locator("#tab-node [data-sheet-box]").scrollIntoViewIfNeeded();
    expect(`${tag}: Details does not scroll sideways`, await noHScroll(frame));
    await page.screenshot({ path: `${SHOTS}/sheets-details-${theme}-${lang}.png` });

    // "Open the sheet": the host is asked; the viewer opens nothing itself
    await frame.click("#tab-node [data-sheet-open]");
    let opens = await sent("sheet-open");
    expect(`${tag}: Open the sheet asks the host`, opens.length === 1 && opens[0].nodeId === "captain-varn" && opens[0].kind === "npc" && opens[0].has === true);

    // who can see the sheet: an ordinary edit, and the mark's words follow
    await frame.selectOption('#tab-node select[data-field="sheetVis"]', "players");
    await frame.waitForFunction(() => window.__advgraph.editor.doc.nodes.find((n) => n.id === "captain-varn").sheet.visibility === "players" && window.__advgraph.editor.pending === 0, null, { timeout: 5000 });
    const edits = await sent("edit");
    expect(`${tag}: the visibility is one update_node of sheet`, edits.length === 1 && JSON.stringify(edits[0].ops) === JSON.stringify([{ op: "update_node", id: "captain-varn", set: { sheet: { visibility: "players" } } }]));
    await frame.selectOption('#tab-node select[data-field="sheetVis"]', "gm");
    await frame.waitForFunction(() => window.__advgraph.editor.doc.nodes.find((n) => n.id === "captain-varn").sheet.visibility === "gm" && window.__advgraph.editor.pending === 0, null, { timeout: 5000 });

    // an NPC in the fight with no sheet: the note, and "Give them a sheet"
    await frame.evaluate(() => window.__advgraph.select("quay-goblin"));
    await frame.waitForSelector('#tab-node [data-sheet-box="none"] [data-sheet-open]', { timeout: 5000 });
    const none = await frame.textContent("#tab-node");
    expect(`${tag}: the goblin has the note and the offer`, none.includes("In a fight with no sheet") && none.includes(lang === "it" ? "Dagli una scheda" : "Give them a sheet") && none.includes("D&D 5e (2024)"));
    await frame.locator('#tab-node [data-sheet-box="none"]').scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/sheets-give-${theme}-${lang}.png` });
    await frame.click("#tab-node [data-sheet-open]");
    opens = await sent("sheet-open");
    expect(`${tag}: Give them a sheet asks the host, saying there is none yet`, opens.length === 2 && opens[1].nodeId === "quay-goblin" && opens[1].has === false);

    // removing a sheet is an edit, undone like any other
    await frame.evaluate(() => window.__advgraph.select("tide-witch"));
    await frame.waitForSelector("#tab-node [data-sheet-remove]", { timeout: 5000 });
    await frame.click("#tab-node [data-sheet-remove]");
    await frame.waitForFunction(() => !window.__advgraph.editor.doc.nodes.find((n) => n.id === "tide-witch").sheet && window.__advgraph.editor.pending === 0, null, { timeout: 5000 });
    expect(`${tag}: removed: the mark goes, the note about its ruleset too`, (await frame.locator('.cast [data-id="tide-witch"] [data-sheet-mark]').count()) === 0
      && !(await frame.evaluate(() => window.__advgraph.state.issues.some((i) => i.kind === "sheet_other_ruleset"))));
    await frame.evaluate(() => window.__advgraph.editor.undo());
    await frame.waitForFunction(() => !!window.__advgraph.editor.doc.nodes.find((n) => n.id === "tide-witch").sheet && window.__advgraph.editor.pending === 0, null, { timeout: 5000 });
    expect(`${tag}: undo puts the sheet back, whole`, await frame.evaluate(() => window.__advgraph.editor.doc.nodes.find((n) => n.id === "tide-witch").sheet.data.system.notes === "Will trade the ninth knot for a true name."));

    // the players' view: nothing of a GM-only sheet, the pregen's mark only
    await page.evaluate(() => window.audience("players"));
    await frame.waitForFunction(() => document.body.dataset.audience === "players", null, { timeout: 5000 });
    await frame.evaluate(() => window.__advgraph.setLens("cast"));
    const html = await frame.content();
    expect(`${tag}: the players' page holds no string of a GM-only sheet`, GM_SHEET.every((s) => !html.includes(s)));
    expect(`${tag}: nor a mark, a box or a button for one`, (await frame.locator("[data-sheet-mark], [data-sheet-open], [data-sheet-remove], select[data-field='sheetVis']").count()) === 0);
    const rows = await frame.evaluate(() => window.__advgraph.q("MATCH (n:Node) RETURN n.id AS id", {}).length);
    const prow = await frame.evaluate(() => [...window.__advgraph.state.G.nodes.values()].map((n) => [n.id, Object.keys(n.p).filter((k) => k.startsWith("sheet_")).join()]));
    expect(`${tag}: the players' graph carries a sheet's presence only for the pregen`, rows > 0 && prow.filter(([, k]) => k).map(([id]) => id).join() === "pregen-lamplighter");
    await page.screenshot({ path: `${SHOTS}/sheets-players-${theme}-${lang}.png` });
    expect(`${tag}: no page error (${errors.join("; ")})`, errors.length === 0);
    await page.close();
  }
}
