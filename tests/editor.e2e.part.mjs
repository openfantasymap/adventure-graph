// The editor (?edit), run by tests/viewer.e2e.mjs: a short mystery built from a blank page (two
// secrets, three clues each, three scenes, two NPCs), on a desktop and on a 390 px phone; then the
// viewer inside a host page that fakes gm-central's side of the postMessage contract: a refusal
// rolled back, a suggestion shown as a ghost and accepted, and undo sent as inverse operations.
import { writeFileSync } from "node:fs";

export async function run({ browser, open, expect, lens, noHScroll, leaks, BASE, SHOTS, BLOCKED }) {
  const shot = (page, name) => page.screenshot({ path: `${SHOTS}/${name}.png` });
  const dialogOpen = (page) => page.evaluate(() => document.getElementById("ed-dialog").open);
  async function fill(page, values) {
    for (const [name, value] of values) {
      const el = page.locator(`#ed-dialog [name="${name}"]`).first();
      const type = await el.evaluate((x) => (x.tagName === "SELECT" ? "select" : x.type));
      if (type === "select") await el.selectOption(String(value));
      else if (type === "radio") await page.check(`#ed-dialog [name="${name}"][value="${value}"]`);
      else await el.fill(String(value));
    }
  }
  async function submit(page) {
    await page.click("#ed-dialog button[type=submit]");
    await page.waitForTimeout(150);
  }
  async function create(page, button, values) {
    await page.click(button);
    await page.waitForTimeout(80);
    await fill(page, values);
    if (values.screenshot) await shot(page, values.screenshot);
    await submit(page);
  }
  /** drag from a handle to the middle of another element, with the mouse */
  async function drag(page, from, to) {
    const a = await page.locator(from).first().boundingBox(), b = await page.locator(to).first().boundingBox();
    await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
    await page.mouse.down();
    await page.mouse.move(a.x + 40, a.y + 30, { steps: 4 });
    await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 8 });
    await page.mouse.up();
    await page.waitForTimeout(120);
  }
  const badge = (page, secret) => page.locator(`.s-card[data-id="${secret}"] .three`).first().textContent();
  const select = (page, id) => page.evaluate((x) => window.__advgraph.select(x), id);
  const panelField = (page, f) => page.locator(`#tab-node [data-field="${f}"]`);
  async function setField(page, f, v) { await panelField(page, f).fill(v); await panelField(page, f).press("Tab"); await page.waitForTimeout(150); }

  // ------------------------------------------------ standalone, desktop
  {
    const { page, errors } = await open({ width: 1366, height: 860 }, false, "light", "?edit&new");
    const tag = "editor desktop";
    expect(`${tag}: a blank adventure says how to start`, (await page.textContent("#view")).includes("A new adventure: start with a secret or a scene."));
    expect(`${tag}: each lens has a one-line hint in edit mode`, (await page.textContent("#lens-about")).startsWith("Editing:"));
    await shot(page, "editor-desktop-empty");
    // three scenes: the first from the empty state, then from the toolbar
    await create(page, '#view [data-new="scene"]', [["name", "The inn at dusk"]]);
    await create(page, '#stage-tools [data-new="scene"]', [["name", "The cellar"], ["after", "the-inn-at-dusk"]]);
    await create(page, '#stage-tools [data-new="scene"]', [["name", "The mill on the weir"]]);
    expect(`${tag}: three scenes in the Story lens`, (await page.locator("svg.story .node[data-kind=scene]").count()) === 3);
    expect(`${tag}: the first scene is where play starts`, await page.evaluate(() => window.__advgraph.editor.doc.nodes.find((n) => n.id === "the-inn-at-dusk").data.start === true));
    // connect: drag a scene's handle onto another, choose the relationship
    await drag(page, 'svg.story .node[data-id="the-inn-at-dusk"] .handle', 'svg.story .node[data-id="the-mill-on-the-weir"]');
    expect(`${tag}: dragging a handle onto a card asks how they are linked`, await dialogOpen(page));
    const choices = await page.locator("#ed-dialog .ed-radio label").allTextContents();
    expect(`${tag}: only the links valid for scene and scene, next scene first (${choices.length})`, choices[0].includes("leads to") && !choices.some((c) => c.includes("points to")));
    await shot(page, "editor-desktop-link");
    await submit(page);
    expect(`${tag}: the link is drawn`, (await page.locator('svg.story path.edge[data-a="the-inn-at-dusk"][data-b="the-mill-on-the-weir"]').count()) === 1);
    // the mystery: two secrets, three clues each
    await lens(page, "mystery");
    await create(page, '#stage-tools [data-new="secret"]', [["name", "The miller poisoned the well"]]);
    await create(page, '#stage-tools [data-new="secret"]', [["name", "The innkeeper hides a smuggler"]]);
    const A = "the-miller-poisoned-the-well", B = "the-innkeeper-hides-a-smuggler";
    expect(`${tag}: a new secret shows 0/3 clues`, (await badge(page, A)).includes("0/3"));
    const clue = (s) => `.s-card[data-id="${s}"] [data-new="clue"]`;
    await create(page, clue(A), [["name", "Dead fish below the weir"], ["where", "the-mill-on-the-weir"]]);
    await create(page, clue(A), [["name", "The miller's wet sleeves"], ["where", "new:npc"], ["newName", "Old Hob the miller"], ["truth", "half"]]);
    expect(`${tag}: one clue in: 1/3, then 2/3`, (await badge(page, A)).includes("2/3"));
    await page.click(clue(A));
    await fill(page, [["name", "A receipt for arsenic"], ["where", "new:scene"]]);
    await fill(page, [["newName", "The apothecary's ledger"]]);
    await shot(page, "editor-desktop-clue-dialog");
    await submit(page);
    expect(`${tag}: the first secret reaches 3/3`, (await badge(page, A)).includes("3/3") && (await page.locator(`.s-card[data-id="${A}"] .three-ok`).count()) === 1);
    await create(page, clue(B), [["name", "Muddy boots in the cellar"], ["where", "the-cellar"]]);
    await create(page, clue(B), [["name", "A stranger's coat on the peg"], ["where", "new:npc"], ["newName", "Marta the innkeeper"]]);
    // a clue found in a scene, for no secret yet, then dragged onto the secret
    await select(page, "the-inn-at-dusk");
    await page.click('#tab-node [data-new="clue"][data-found="the-inn-at-dusk"]');
    await fill(page, [["name", "A false name in the guest book"], ["secret", ""]]);
    await submit(page);
    expect(`${tag}: a clue for no secret is listed apart`, (await page.locator('.clue-row[data-id="a-false-name-in-the-guest-book"]').count()) === 1);
    await drag(page, '.clue-row[data-id="a-false-name-in-the-guest-book"] .handle', `.s-card[data-id="${B}"] h4`);
    const c2 = await page.locator("#ed-dialog .ed-radio label").allTextContents();
    expect(`${tag}: clue onto secret offers "points to" first`, c2[0].includes("points to"));
    await submit(page);
    expect(`${tag}: the second secret reaches 3/3`, (await badge(page, B)).includes("3/3"));
    expect(`${tag}: both badges are green`, (await page.locator(".s-card .three-ok").count()) === 2 && (await page.locator(".s-card .three-short").count()) === 0);
    // "link to…" from the panel: an NPC appears in a scene
    const hobNowhere = () => page.evaluate(() => window.__advgraph.editor.doc.issues.some((i) => i.kind === "npc_nowhere" && i.nodes[0] === "old-hob-the-miller"));
    const missingBefore = await page.textContent("#editbar .missing");
    const before = await hobNowhere();
    await select(page, "old-hob-the-miller");
    await page.click("#tab-node [data-link]");
    await page.fill("#ed-find", "mill");
    await page.click('#ed-dialog [data-pick="the-mill-on-the-weir"]');
    const c3 = await page.locator("#ed-dialog .ed-radio label").allTextContents();
    expect(`${tag}: NPC to scene offers "appears in" first`, c3[0].includes("appears in"));
    await submit(page);
    const missingAfter = await page.textContent("#editbar .missing");
    expect(`${tag}: what's missing moves with the edit`, before && !(await hobNowhere()) && missingBefore !== missingAfter && !missingAfter.includes("Old Hob the miller: in no scene"));
    // undo, redo
    await page.click("#ed-undo");
    await page.waitForTimeout(150);
    expect(`${tag}: undo puts the issue back`, await hobNowhere());
    await page.click("#ed-redo");
    await page.waitForTimeout(150);
    expect(`${tag}: redo fixes it again`, !(await hobNowhere()));
    // text in the Details panel, in English and Italian; truth; visibility
    await lens(page, "mystery");
    await select(page, A);
    await setField(page, "name", "The miller poisoned the town well");
    expect(`${tag}: a new name shows in the lens`, (await page.textContent(`.s-card[data-id="${A}"] h4`)).includes("the town well"));
    await setField(page, "text", "Hob tipped arsenic into the well to ruin the brewer.");
    await setField(page, "gm", "He did it for the brewer's debts.");
    await page.click('#tab-node [data-ed-lang="it"]');
    await setField(page, "name", "Il mugnaio ha avvelenato il pozzo");
    expect(`${tag}: writing in Italian keeps the English beside it`, (await page.textContent("#tab-node .ed-field[data-for=name] .other-lang")).includes("EN: The miller poisoned the town well"));
    const n = await page.evaluate((id) => window.__advgraph.editor.doc.nodes.find((x) => x.id === id), A);
    expect(`${tag}: name, text and GM text are saved per language`, n.name.en === "The miller poisoned the town well" && n.name.it === "Il mugnaio ha avvelenato il pozzo" && n.text.en.startsWith("Hob tipped") && n.gm.notes.en.startsWith("He did it"));
    await page.click('#tab-node [data-ed-lang="en"]');
    await shot(page, "editor-desktop-mystery");
    // GM-only text copied into what the players see is refused, with the issue in words
    await setField(page, "text", "He did it for the brewer's debts.");
    expect(`${tag}: GM text copied into players' text is refused in words`, (await page.textContent("#ed-notice")).includes("GM-only content visible to players") &&
      (await page.evaluate((id) => window.__advgraph.editor.doc.nodes.find((x) => x.id === id).text.en, A)).startsWith("Hob tipped"));
    await shot(page, "editor-desktop-refused");
    await page.click("#ed-notice [data-notice-ok]");
    // a rules check
    await page.click(`.s-card[data-id="${A}"] [data-new="check"]`);
    await fill(page, [["check", "Wisdom (Medicine)"], ["dc", "15"], ["at", "the-mill-on-the-weir"]]);
    await submit(page);
    expect(`${tag}: a rules check counts apart from the clues`, (await badge(page, A)).includes("+1 rules check"));
    // remove, with confirmation, and undo it
    await select(page, "muddy-boots-in-the-cellar");
    await page.click("#tab-node [data-remove]");
    expect(`${tag}: removing asks first`, (await page.textContent("#ed-dialog")).includes("You can undo it"));
    await page.click("#ed-dialog [data-yes]");
    await page.waitForTimeout(150);
    expect(`${tag}: removing a clue moves the badge back to 2/3`, (await badge(page, B)).includes("2/3"));
    await page.click("#ed-undo");
    await page.waitForTimeout(150);
    expect(`${tag}: undoing the removal brings it and its links back`, (await badge(page, B)).includes("3/3"));
    // drag a scene onto another row / act is covered by layout; story screenshot
    await lens(page, "story");
    await shot(page, "editor-desktop-story");
    await lens(page, "cast");
    await shot(page, "editor-desktop-cast");
    const bad = await page.evaluate((re) => [...document.querySelectorAll("*")].flatMap((el) => [el.id, ...(el.getAttribute("class") || "").split(/\s+/)]).filter((x) => x && new RegExp(re, "i").test(x)), BLOCKED.source);
    expect(`${tag}: no class or id name an ad blocker hides ${bad.slice(0, 3).join(", ")}`, bad.length === 0);
    // the file
    const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#ed-save")]);
    const path = `${SHOTS}/editor-mystery.json`;
    await dl.saveAs(path);
    const out = JSON.parse((await import("node:fs")).readFileSync(path, "utf8"));
    const count = (k) => out.nodes.filter((x) => x.kind === k).length;
    expect(`${tag}: download JSON gives the adventure (${count("secret")} secrets, ${count("clue")} clues, ${count("scene")} scenes, ${count("npc")} NPCs)`,
      out.format === "ofm-adventure/1" && count("secret") === 2 && count("clue") === 6 && count("scene") === 4 && count("npc") === 2 && !out.issues.some((i) => i.kind === "three_clue_rule"));
    writeFileSync(`${SHOTS}/editor-ops.json`, JSON.stringify(await page.evaluate(() => window.__advgraph.editor.history()), null, 1) + "\n");
    // try as a player
    await page.click("#ed-try");
    await page.check('#ed-dialog input[value="the-inn-at-dusk"]');
    await page.check('#ed-dialog input[value="the-mill-on-the-weir"]');
    await shot(page, "editor-desktop-try");
    await submit(page);
    await lens(page, "mystery");
    const shown = await page.evaluate(() => [...document.querySelectorAll("#view [data-id]")].map((e) => e.dataset.id));
    expect(`${tag}: try as a player: the clues of the scenes played, not the others`, shown.includes("dead-fish-below-the-weir") && shown.includes("a-false-name-in-the-guest-book") && !shown.includes("muddy-boots-in-the-cellar"));
    expect(`${tag}: try as a player: no editing in the players' view`, (await page.locator("#view .new-btn, #view .handle, #editbar:not([hidden]), #tab-node [data-field]").count()) === 0);
    const html = await page.evaluate(() => document.documentElement.outerHTML + document.body.innerText);
    expect(`${tag}: try as a player: no GM-only text in the page`, !html.includes("He did it for the brewer") && !html.includes("Wisdom (Medicine)"));
    await shot(page, "editor-desktop-try-players");
    await page.click("#try-back");
    expect(`${tag}: back to editing`, (await page.locator("#editbar:not([hidden])").count()) === 1);
    expect(`${tag}: no page error`, errors.length === 0);
    if (errors.length) console.log(errors);
    await page.close();
  }

  // ------------------------------------------------ dark theme, the Crooked Milestone
  {
    const { page, errors } = await open({ width: 1366, height: 860 }, false, "dark", "?edit&lens=mystery");
    await select(page, "secret-pell");
    await page.waitForTimeout(150);
    await shot(page, "editor-desktop-dark-mystery");
    await page.click("#ed-try");
    await page.locator('#ed-dialog input[name="scene"]').nth(0).check();
    await page.locator('#ed-dialog input[name="scene"]').nth(1).check();
    await page.locator('#ed-dialog input[name="scene"]').nth(5).check();
    await submit(page);
    for (const l of ["story", "mystery", "cast", "places"]) {
      await lens(page, l);
      const leaked = await leaks(page);
      expect(`editor, try as a player, ${l}: none of the GM-only strings in the page`, leaked.length === 0);
      if (leaked.length) console.log("  leaked:", leaked.slice(0, 3));
    }
    expect("editor dark: no page error", errors.length === 0);
    await page.close();
  }

  // ------------------------------------------------ standalone, phone
  {
    const { page, errors } = await open({ width: 390, height: 844 }, true, "light", "?edit&new");
    const tag = "editor phone";
    await shot(page, "editor-phone-empty");
    await create(page, '#view [data-new="secret"]', [["name", "The bridge was sabotaged"]]);
    await lens(page, "mystery");
    await page.click("#sheet-close");
    await page.click('.s-card [data-new="clue"]');
    await fill(page, [["name", "Saw marks on the pier"], ["where", "new:scene"]]);
    await fill(page, [["newName", "At the broken bridge"]]);
    await shot(page, "editor-phone-dialog");
    await submit(page);
    expect(`${tag}: a clue and its new scene from the bottom sheet`, (await badge(page, "the-bridge-was-sabotaged")).includes("1/3"));
    expect(`${tag}: no horizontal page scroll in Mystery`, await noHScroll(page));
    await lens(page, "story");
    expect(`${tag}: Story is a list with + scene in each act`, (await page.locator(".outline .o-scene").count()) === 1);
    await page.click('.outline .o-scene .o-name');
    await page.waitForTimeout(200);
    expect(`${tag}: the details open as a sheet to write in`, await page.evaluate(() => document.getElementById("panel").classList.contains("open")) && (await panelField(page, "name").count()) === 1);
    await setField(page, "name", "At the broken bridge, at dawn");
    expect(`${tag}: renamed in the list`, (await page.textContent(".outline")).includes("At the broken bridge, at dawn"));
    await shot(page, "editor-phone-sheet");
    await page.click("#sheet-close");
    await page.click('#stage-tools [data-new="scene"]');
    await fill(page, [["name", "The ferryman's hut"], ["after", "at-the-broken-bridge"]]);
    await submit(page);
    await page.click("#sheet-close");
    await page.waitForTimeout(300);
    await shot(page, "editor-phone-story");
    expect(`${tag}: no horizontal page scroll in Story`, await noHScroll(page));
    expect(`${tag}: no page error`, errors.length === 0);
    if (errors.length) console.log(errors);
    await page.close();
  }

  // ------------------------------------------------ through a host (fakes gm-central)
  {
    const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.route("**/edit-host.html", (r) => r.fulfill({ contentType: "text/html", body: `<!doctype html><title>host</title>
      <style>body{margin:0} iframe{width:1366px;height:900px;border:0}</style>
      <iframe id="f" src="./?edit&embed&lock&lens=mystery"></iframe>
      <script type="module">
        import { applyOps } from "./ops.js";
        import { evaluate } from "./checks.js";
        const f = document.getElementById("f");
        let doc = await (await fetch("data/crooked-milestone.json")).json();
        const proposals = new Map();
        window.got = []; window.refuseNext = null;
        const send = (m) => setTimeout(() => f.contentWindow.postMessage(m, location.origin), 200);
        const apply = (ops, clientId) => {
          try { const r = applyOps(doc, ops); doc = { ...r.doc, issues: evaluate(r.doc) }; send({ advgraph: "applied", clientId, doc, issues: doc.issues }); }
          catch (e) { send({ advgraph: "refused", clientId, reason: e.reason || String(e), newIssues: [] }); }
        };
        addEventListener("message", (e) => {
          if (e.origin !== location.origin || e.source !== f.contentWindow) return;
          const m = e.data; window.got.push(m);
          if (m.advgraph === "ready" && !window.loaded) { window.loaded = true; f.contentWindow.postMessage({ advgraph: "load", doc }, location.origin); }
          else if (m.advgraph === "edit") {
            if (window.refuseNext) { const r = window.refuseNext; window.refuseNext = null; send({ advgraph: "refused", clientId: m.clientId, ...r }); }
            else apply(m.ops, m.clientId);
          } else if (m.advgraph === "suggest" && m.kind === "clues") {
            const proposalId = "p-" + m.requestId;
            const ops = [
              { op: "add_node", node: { id: "pell-ink", kind: "clue", name: { en: "Fresh ink on an old survey" }, visibility: "players", disclosure: "revealed", gm: { truth: "true" } } },
              { op: "add_edge", edge: { from: "pell-ink", type: "points_to", to: m.nodeId, visibility: "gm" } },
              { op: "add_edge", edge: { from: "pell-1", type: "reveals", to: "pell-ink", visibility: "players" } },
              { op: "add_node", node: { id: "pell-margin", kind: "clue", name: { en: "A second hand in the margin" }, visibility: "players", disclosure: "revealed", gm: { truth: "true" } } },
              { op: "add_edge", edge: { from: "pell-margin", type: "points_to", to: m.nodeId, visibility: "gm" } },
              { op: "add_edge", edge: { from: "pell-2", type: "reveals", to: "pell-margin", visibility: "players" } },
            ];
            proposals.set(proposalId, ops);
            send({ advgraph: "proposal", proposalId, ops, summary: "two more clues for Pell's secret", licence: "CC-BY-4.0 (the adventure's)",
              provenance: { model: "test-model-1", external: false, usesPurchased: true,
                sources: [{ title: "The Crooked Milestone", licence: "CC BY 4.0" }, { title: "The Gilded Lantern Heist", page: 12, purchased: true, licence: "commercial" }] } });
          } else if (m.advgraph === "proposal-accept") apply(proposals.get(m.proposalId), m.clientId);
        });
      </script>` }));
    await page.goto(BASE + "edit-host.html", { waitUntil: "load" });
    await page.waitForFunction(() => window.got && window.got.filter((m) => m.advgraph === "ready").length >= 2, null, { timeout: 60000 });
    const frame = page.frames().find((x) => x !== page.mainFrame());
    expect("host: the viewer says it speaks the edit protocol", await page.evaluate(() => window.got.some((m) => m.advgraph === "ready" && m.edit === true && m.protocol === 1)));
    expect("host: no file buttons with a host (the host saves)", (await frame.locator("#ed-save").count()) === 0);
    // the refusal path: removing a clue, refused by the host, rolled back
    await frame.evaluate(() => window.__advgraph.select("p_clerk"));
    await frame.waitForTimeout(150);
    await page.evaluate(() => { window.refuseNext = { reason: "Refused: the edit would add 1 issue(s) (three_clue_rule). Secret Pell's secret has 0 clues leading to it (none); the three clue rule asks for at least 3.",
      newIssues: [{ id: "three_clue_rule:x", kind: "three_clue_rule", severity: "warning", detail: "Secret Pell's secret has 0 clues leading to it (none); the three clue rule asks for at least 3.", nodes: ["secret-pell"] }] }; });
    await frame.click("#tab-node [data-remove]");
    await frame.click("#ed-dialog [data-yes]");
    await frame.waitForTimeout(30);
    const optimistic = await frame.locator('.clue-row[data-id="p_clerk"]').count();
    const sent = await page.evaluate(() => window.got.filter((m) => m.advgraph === "edit").pop());
    expect("host: an edit is posted as ops with a clientId", sent && sent.clientId && sent.ops[0].op === "remove_node" && sent.ops[0].id === "p_clerk" && sent.acceptWarnings === true);
    await frame.waitForTimeout(300);
    expect("host: the change shows at once, before the host answers", optimistic === 0);
    expect("host: a refusal rolls it back", (await frame.locator('.clue-row[data-id="p_clerk"]').count()) >= 1);
    const note = await frame.textContent("#ed-notice");
    expect("host: the refusal is shown in words, with the issue it would create", note.includes("Not saved") && note.includes("Fewer than three clues") && note.includes("rolled back"));
    await shot(page, "editor-host-refused");
    await frame.click("#ed-notice [data-notice-ok]");
    // a suggestion: ghost preview, provenance, accept
    await frame.evaluate(() => window.__advgraph.select("secret-pell"));
    await frame.waitForTimeout(150);
    expect("host: a secret offers Suggest clues", (await frame.locator('#tab-node [data-suggest="clues"]').count()) === 1);
    await frame.click('#tab-node [data-suggest="clues"]');
    await frame.waitForSelector("#ed-notice .proposal", { timeout: 5000 });
    const asked = await page.evaluate(() => window.got.find((m) => m.advgraph === "suggest"));
    expect("host: suggest posts its kind and node", asked.kind === "clues" && asked.nodeId === "secret-pell");
    expect("host: the proposal is a ghost preview in the lens", (await frame.locator('#view .ghost[data-id="pell-ink"], #view .ghost[data-id="pell-margin"]').count()) === 2);
    const prov = await frame.textContent("#ed-notice .proposal");
    expect("host: provenance and licence are shown", prov.includes("test-model-1") && prov.includes("your purchased book") && /Uses your purchased book\s*yes/.test(prov) && /Sent to an external model\s*no/.test(prov) && prov.includes("CC-BY-4.0"));
    await shot(page, "editor-host-proposal");
    await frame.click('#ed-notice [data-proposal="accept"]');
    await frame.waitForTimeout(400);
    const acc = await page.evaluate(() => window.got.find((m) => m.advgraph === "proposal-accept"));
    expect("host: accept posts proposal-accept with the proposal id", acc && acc.proposalId.startsWith("p-") && acc.clientId);
    expect("host: accepted, the ghost is a real card and the badge moves to 3/3", (await frame.locator("#view .ghost").count()) === 0 &&
      (await frame.locator('.clue-row[data-id="pell-ink"]').count()) >= 1 && (await frame.textContent('.s-card[data-id="secret-pell"] .three')).includes("3/3"));
    // undo: sent as the inverse operations
    await frame.click("#ed-undo");
    await frame.waitForTimeout(400);
    const undo = await page.evaluate(() => window.got.filter((m) => m.advgraph === "edit").pop());
    expect("host: undo is sent as inverse ops", undo.kind === "undo" && undo.ops.some((o) => o.op === "remove_node" && o.id === "pell-ink") && undo.ops.findIndex((o) => o.op === "remove_edge") < undo.ops.findIndex((o) => o.op === "remove_node"));
    expect("host: after the host applies the undo, the badge is back to 1/3", (await frame.textContent('.s-card[data-id="secret-pell"] .three')).includes("1/3"));
    // a suggestion dismissed
    await frame.evaluate(() => window.__advgraph.select("secret-pell"));
    await frame.click('#tab-node [data-suggest="clues"]');
    await frame.waitForSelector("#ed-notice .proposal", { timeout: 5000 });
    await frame.click('#ed-notice [data-proposal="dismiss"]');
    await frame.waitForTimeout(150);
    expect("host: dismiss posts proposal-dismiss and clears the ghost", (await page.evaluate(() => window.got.some((m) => m.advgraph === "proposal-dismiss"))) && (await frame.locator("#view .ghost").count()) === 0);
    expect("host: no page error", errors.length === 0);
    if (errors.length) console.log(errors);
    await page.close();
  }
}
