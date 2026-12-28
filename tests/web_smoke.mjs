// Load the viewer's dataset into Relate's WASM build under Node and run every query the page uses,
// every example, and every browser check; then compare the checks' rows with the stored issues.
//   docker run --rm -v "$PWD":/app -w /app node:22-slim node tests/web_smoke.mjs [file.json]
import { readFileSync } from "node:fs";
import { initSync, RelateDb } from "../web/vendor/relate-wasm/relate.js";
import { loadDocument } from "../web/loader.js";
import { Q, EXAMPLES } from "../web/queries.js";
import { readGraph, clueCount, discoverable } from "../web/graph.js";
import { storyModel, layoutStory, storyPositions } from "../web/story.js";
import { evaluate, acceptedRulesets, otherRulesetSources } from "../web/checks.js";
import * as O from "../web/ops.js";

initSync({ module: readFileSync(new URL("../web/vendor/relate-wasm/relate_bg.wasm", import.meta.url)) });
const file = process.argv[2] || new URL(`../web/data/${JSON.parse(readFileSync(new URL("../web/data/datasets.json", import.meta.url))).datasets[0]}.json`, import.meta.url);
const doc = JSON.parse(readFileSync(file));
const db = new RelateDb();
const t = Date.now();
const counts = loadDocument(db, doc);
console.log(`loaded ${counts.nodes} nodes, ${counts.edges} edges, ${counts.issues} issues in ${Date.now() - t} ms`);
let failed = 0;
const ask = (label, cypher, params) => {
  const res = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (res.error) { failed++; console.log(`FAIL ${label}: ${res.error}`); return []; }
  console.log(`ok   ${label}: ${res.rows.length} rows  ${JSON.stringify(res.rows[0] ?? null).slice(0, 120)}`);
  return res.rows;
};
const expect = (label, cond) => { if (!cond) { failed++; console.log(`FAIL ${label}`); } else console.log(`ok   ${label}`); };
const some = doc.nodes.find((n) => n.visibility === "players") || doc.nodes[0];
const params = { id: some.id, lang: doc.adventure.languages[0], known: [] };
const rows = {};
for (const [name, cypher] of Object.entries(Q)) rows[name] = ask(name, cypher, params);
for (const [label, cypher] of EXAMPLES) ask(label, cypher);
expect("every node loaded", rows.nodesGM.length === doc.nodes.length);
expect("every edge loaded", rows.edgesGM.length === doc.edges.length);
expect("players see no GM-only node", rows.nodesPlayers.every((n) => n.visibility === "players"));
expect("players see only open nodes without a fold", rows.nodesPlayers.every((n) => n.disclosure === "open"));
expect("issues stored in the export are queryable", rows.issues.length === (doc.issues || []).length);
const checks = JSON.parse(readFileSync(new URL("../web/data/checks.json", import.meta.url)));
for (const c of checks) {
  const r = ask(`check ${c.name}`, c.cypher);
  if (c.name === "clue_no_target") {
    const stored = (doc.issues || []).filter((i) => i.kind === "clue_no_target").length;
    expect(`check ${c.name} in WASM finds what Python stored (${stored})`, r.length === stored);
  }
  if (c.name === "handout_no_recipient") {
    const stored = (doc.issues || []).filter((i) => i.kind === "handout_no_recipient").length;
    expect(`check ${c.name} in WASM finds what Python stored (${stored})`, r.length === stored);
  }
}

// the lenses' graph and the Story layout, as the page builds them
const q = (cypher, p) => { const r = JSON.parse(db.execute(cypher, p ? JSON.stringify(p) : null)); if (r.error) throw new Error(r.error); return r.rows; };
const lang = doc.adventure.languages[0];
const G = readGraph(q, { audience: "gm", lang, known: [] });
expect(`the GM graph holds every node (${G.nodes.size}) and edge (${G.edges.length})`, G.nodes.size === doc.nodes.length && G.edges.length === doc.edges.length);
const known = doc.nodes.filter((n) => n.visibility === "players").slice(0, 25).map((n) => n.id);
const P = readGraph(q, { audience: "players", lang, known });
const gmKeys = [...P.nodes.values()].flatMap((n) => Object.keys(n.p)).concat(P.edges.flatMap((e) => Object.keys(e.p))).filter((k) => /^(gm|play)_/.test(k));
expect(`the players' graph holds no gm_ or play_ property (${P.nodes.size} nodes, ${P.edges.length} edges)`, gmKeys.length === 0);
expect("the players' graph holds no GM-only node", [...P.nodes.values()].every((n) => n.p.visibility === "players"));
const layout = (g) => { const m = storyModel(g); return { m, lay: layoutStory(g, m, { positions: storyPositions(g) }) }; };
const one = layout(G), two = layout(readGraph(q, { audience: "gm", lang, known: [] }));
expect("the Story layout is the same on every load", JSON.stringify(one.lay) === JSON.stringify(two.lay));
const scenes = doc.nodes.filter((n) => n.kind === "scene").length;
expect(`the Story layout places every scene (${Object.keys(one.lay.nodes).length}/${scenes})`, Object.keys(one.lay.nodes).length === scenes);
const boxes = Object.entries(one.lay.nodes);
const overlaps = [];
for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
  const [, a] = boxes[i], [, b] = boxes[j];
  if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h) overlaps.push([boxes[i][0], boxes[j][0]]);
}
expect(`no two Story cards overlap${overlaps.length ? ": " + JSON.stringify(overlaps.slice(0, 3)) : ""}`, overlaps.length === 0);
// every edge segment is horizontal or vertical, and none crosses a card it does not start or end at
let crossing = 0, diagonal = 0;
for (const p of one.lay.paths) for (let i = 1; i < p.pts.length; i++) {
  const [x1, y1] = p.pts[i - 1], [x2, y2] = p.pts[i];
  if (Math.abs(x1 - x2) > 0.5 && Math.abs(y1 - y2) > 0.5) diagonal++;
  for (const [id, b] of boxes) {
    if (id === p.a || id === p.b) continue;
    const lo = [Math.min(x1, x2), Math.min(y1, y2)], hi = [Math.max(x1, x2), Math.max(y1, y2)];
    if (lo[0] < b.x + b.w - 1 && hi[0] > b.x + 1 && lo[1] < b.y + b.h - 1 && hi[1] > b.y + 1) crossing++;
  }
}
expect(`the Story edges (${one.lay.paths.length}) run orthogonally`, diagonal === 0);
expect(`no Story edge runs through a card (${crossing})`, crossing === 0);
console.log(`     story: ${one.m.columns.length} columns, ${one.m.lanes.length} rows (${one.m.lanes.map((l) => l.label).join(", ")}), ${one.lay.width}x${one.lay.height}`);
// the three clue count the Mystery lens shows agrees with the stored check
for (const i of (doc.issues || []).filter((x) => x.kind === "three_clue_rule")) {
  const s = i.nodes[0], c = clueCount(G, s);
  expect(`three clue count of ${s} (${c.clues}) is under three, as the check says`, discoverable(G, s) && c.clues < 3);
}

// ---- the editor's logic (web/ops.js, web/checks.js), DOM-free
// the browser's checks find exactly what the library stored, issue ids included
const js = evaluate(doc), stored = doc.issues || [];
expect(`the browser's checks find the library's ${stored.length} issues, same ids and words`,
  JSON.stringify(js.map((i) => [i.id, i.detail])) === JSON.stringify([...stored].sort((a, b) => (a.id < b.id ? -1 : 1)).map((i) => [i.id, i.detail])));
// rulesets (1.2): the note about a book from another ruleset, in the same words and with the same id
{
  const rd = JSON.parse(readFileSync(new URL("./fixtures/rulesets-adventure.json", import.meta.url)));
  const got = evaluate(rd), want = [...(rd.issues || [])].sort((a, b) => (a.id < b.id ? -1 : 1));
  expect(`rulesets: the browser's checks find the fixture's ${want.length} stored issue(s), same ids and words`,
    want.length === 1 && want[0].kind === "source_other_ruleset" && JSON.stringify(got.map((i) => [i.id, i.severity, i.detail, i.nodes])) === JSON.stringify(want.map((i) => [i.id, i.severity, i.detail, i.nodes])));
  const multi = { ...rd, adventure: { ...rd.adventure, multiRuleset: true } };
  expect("rulesets: silent with multiRuleset", evaluate(multi).every((i) => i.kind !== "source_other_ruleset"));
  const none = { ...rd, adventure: { ...rd.adventure, rulesets: undefined } };
  expect("rulesets: silent with no ruleset", evaluate(none).every((i) => i.kind !== "source_other_ruleset"));
  const alone = { ...rd, adventure: { ...rd.adventure, compatibleRulesets: [] } };
  expect("rulesets: without the compatibility the 2014 book is another ruleset's too", evaluate(alone).filter((i) => i.kind === "source_other_ruleset").length === 2);
  expect("rulesets: the helpers", acceptedRulesets(rd.adventure).has("dnd-5e-2014") && acceptedRulesets(multi.adventure) === null && otherRulesetSources(rd.adventure).map((x) => x.id).join() === "book-frontier");
}
// every kind of operation, and its inverse, gives the document back
const clue1 = doc.nodes.find((n) => n.kind === "clue" && doc.edges.some((e) => e.to === n.id));
const anEdge = doc.edges.find((e) => e.type === "reveals");
const batch = [
  O.addOps(doc, "clue", "Fresh ink", { secret: doc.nodes.find((n) => n.kind === "secret").id, foundIn: doc.nodes.find((n) => n.kind === "scene").id }).ops,
  O.updateOps(doc, clue1.id, { name: { it: "Prova" }, text: { en: "Changed." }, gm: { truth: "half" }, layout: { x: 3, y: 4 } }).ops,
  O.visibilityOps(doc, clue1.id, "gm").ops,
  O.removeOps(doc, clue1.id).ops,
  O.unlinkOps(doc, anEdge.from, anEdge.type, anEdge.to).ops,
  O.checkOps(doc, { check: "Wisdom (Insight)", dc: 15, at: doc.nodes.find((n) => n.kind === "scene").id, pointsTo: doc.nodes.find((n) => n.kind === "secret").id }).ops,
];
const canon = (d) => JSON.stringify(O.canonical({ ...d, issues: [] }));
for (const ops of batch) {
  const after = O.applyOps(doc, ops).doc;
  const back = O.applyOps(after, O.inverseOps(doc, ops)).doc;
  expect(`undo of ${ops.map((o) => o.op).join(", ")} gives the document back`, canon(back) === canon(doc));
}
// a node's source, page and section (the Source field): set, changed, removed; each undone exactly
{
  const src = { id: "invented-book", platform: "own", title: "An invented book", licence: "open" };
  const withSrc = { ...doc, adventure: { ...doc.adventure, sources: [...(doc.adventure.sources || []), src] } };
  const target = withSrc.nodes.find((n) => !(n.provenance || {}).source) || withSrc.nodes[0];
  const steps = [
    ["set", { provenance: { source: src.id, pageLabel: "13", section: "Part 1 > The Lamp Room" } }],
    ["page only", { provenance: { pageLabel: "14" } }],
    ["none", { provenance: { source: null, pageLabel: null, section: null } }],
  ];
  let cur = withSrc;
  for (const [label, set] of steps) {
    const ops = O.updateOps(cur, target.id, set).ops;
    const after = O.applyOps(cur, ops).doc;
    const back = O.applyOps(after, O.inverseOps(cur, ops)).doc;
    expect(`source field (${label}): its inverse puts the node back`, canon(back) === canon(cur));
    cur = after;
  }
  const set = O.applyOps(withSrc, O.updateOps(withSrc, target.id, steps[0][1]).ops).doc;
  const p = set.nodes.find((n) => n.id === target.id).provenance;
  expect("source field: provenance {source, pageLabel, section}", p.source === src.id && p.pageLabel === "13" && p.section === "Part 1 > The Lamp Room");
  expect("source field: none clears all three", !["source", "pageLabel", "section"].some((k) => (cur.nodes.find((n) => n.id === target.id).provenance || {})[k]));
  let msg = "";
  try { O.applyOps(withSrc, O.updateOps(withSrc, target.id, { provenance: { source: "no-such-source" } }).ops); } catch (e) { msg = e.reason || String(e); }
  expect("source field: a source the adventure does not have is refused", msg.includes("no-such-source") || msg.includes("sources"));
}
// a commercial source with no dataset has nothing public; one naming a dataset not known private does
{
  const base = { id: "b", platform: "drivethrurpg", productId: "drivethrurpg:1", title: "Invented", licence: "commercial" };
  const k = (s) => evaluate({ ...doc, adventure: { ...doc.adventure, tier: "entitled", owner: "u", sources: [s] } }).some((i) => i.kind === "commercial_dataset_public");
  expect("commercial_dataset_public: not for a book with no dataset", !k(base));
  expect("commercial_dataset_public: for a dataset not known private", k({ ...base, dataset: "github:someone/index" }) && k({ ...base, packId: "p" }));
  expect("commercial_dataset_public: not for a private dataset", !k({ ...base, packId: "p", dataset: "github:someone/index", datasetVisibility: "private" }));
}
{
  // a book only cited (use: reference) is not commercial content: no issue in a public adventure
  const cite = { id: "book-x", platform: "drivethrurpg", productId: "drivethrurpg:1", licence: "commercial", use: "reference", title: "X" };
  const n0 = doc.nodes[0];
  const cited = { ...doc, adventure: { ...doc.adventure, tier: "public", sources: [cite] },
    nodes: doc.nodes.map((n) => (n.id === n0.id ? { ...n, provenance: { source: "book-x", pageLabel: "42" } } : n)) };
  expect("a cited book (use: reference) is allowed in a public adventure", !evaluate(cited).some((i) => i.kind === "commercial_in_public"));
  const derived = { ...cited, adventure: { ...cited.adventure, sources: [{ ...cite, use: "derived" }] } };
  expect("a derived book in a public adventure is commercial_in_public", evaluate(derived).some((i) => i.kind === "commercial_in_public" && i.nodes[0] === n0.id));
  const own = { ...cited, nodes: cited.nodes.map((n) => (n.id === n0.id ? { ...n, provenance: { ...n.provenance, licence: "commercial" } } : n)) };
  expect("text marked commercial under a reference is still commercial_in_public", evaluate(own).some((i) => i.kind === "commercial_in_public" && i.nodes[0] === n0.id));
}
// GM-only text copied into players' text is an error the editor refuses
const leak = O.applyOps(doc, O.updateOps(doc, clue1.id, { text: { en: `Players read: ${clue1.gm.behind.en}` } }).ops).doc;
expect("copying GM-only text into players' text is a gm_leak error", evaluate(leak).some((i) => i.kind === "gm_leak" && i.severity === "error" && i.nodes[0] === clue1.id));
// making a node GM-only also makes its players' links GM-only, so it leaks nothing
const hidden = O.applyOps(doc, O.visibilityOps(doc, clue1.id, "gm").ops).doc;
expect("making a node GM-only adds no gm_leak", !evaluate(hidden).some((i) => i.kind === "gm_leak"));
// invalid operations are refused with the library's reasons
for (const [ops, why] of [[[{ op: "update_node", id: clue1.id, set: { kind: "npc" } }], "cannot change"], [[{ op: "add_node", node: { id: clue1.id, kind: "clue", name: { en: "x" } } }], "already exists"],
  [[{ op: "remove_edge", from: clue1.id, type: "knows", to: clue1.id }], "no edge"], [[{ op: "teleport" }], "unknown op"], [[{ op: "update_node", id: clue1.id, set: { name: null } }], "name must be"]]) {
  let msg = "";
  try { O.applyOps(doc, ops); } catch (e) { msg = e.reason || String(e); }
  expect(`refused: ${ops[0].op} (${why})`, msg.includes(why));
}
// the relationship types the editor offers follow MODEL.md
expect("clue -> secret: points to first", O.relationsFor("clue", "secret")[0] === "points_to");
expect("scene -> clue: reveals first", O.relationsFor("scene", "clue")[0] === "reveals");
expect("scene -> scene: leads to first", O.relationsFor("scene", "scene")[0] === "leads_to");
expect("npc -> faction: member of", O.relationsFor("npc", "faction")[0] === "member_of");
expect("secret -> scene: nothing but relates_to", JSON.stringify(O.relationsFor("secret", "scene")) === JSON.stringify(["relates_to"]));
// the edit layout leaves room for "+ scene" in every row and act: no button on a card
const ed = layoutStory(G, one.m, { positions: storyPositions(G), edit: true });
const onCard = ed.plus.filter((p) => Object.values(ed.nodes).some((b) => p.x < b.x + b.w && b.x < p.x + p.w && p.y < b.y + b.h && b.y < p.y + p.h));
expect(`edit mode: ${ed.plus.length} "+ scene" buttons, none on a card (${onCard.length})`, ed.plus.length === one.m.lanes.length * (one.m.acts.length ? one.m.columns.length : 1) && onCard.length === 0);

// ---- sheets (1.3, MODEL.md §2.4): the browser's checks, rows, operations and Details box ----
{
  const { sheetBoxHTML, sheetMark, summaryHTML, sheetVisibility } = await import("../web/sheets.js");
  const sd = JSON.parse(readFileSync(new URL("./fixtures/sheets-adventure.json", import.meta.url)));
  const got = evaluate(sd);
  expect("sheets: the browser finds exactly the issues the library stored", JSON.stringify(got) === JSON.stringify([...sd.issues].sort((a, b) => (a.id < b.id ? -1 : 1))));
  expect("sheets: an NPC in a fight with no sheet, and a sheet for another ruleset, as notes", got.some((i) => i.kind === "npc_no_sheet" && i.severity === "info" && i.nodes[0] === "quay-goblin")
    && got.some((i) => i.kind === "sheet_other_ruleset" && i.severity === "info" && i.nodes[0] === "tide-witch"));
  const sdb = new RelateDb();
  loadDocument(sdb, sd);
  const sq = (cypher, params) => JSON.parse(sdb.execute(cypher, params ? JSON.stringify(params) : null)).rows;
  const known = sd.nodes.map((n) => n.id);
  const gmRows = sq(Q.graphNodesGM, { lang: "en", known }).map((r) => r.p);
  expect("sheets: the store's rows say which nodes have a sheet, and never hold its data", gmRows.filter((p) => p.sheet_template).map((p) => p.id).join() === "captain-varn,pregen-lamplighter,tide-witch"
    && !JSON.stringify(gmRows).includes("second ledger") && !JSON.stringify(gmRows).includes("sheet_data"));
  const plRows = sq(Q.graphNodesPlayers, { lang: "en", known }).map((r) => Object.fromEntries(r.kv));
  const varn = plRows.find((p) => p.id === "captain-varn"), oda = plRows.find((p) => p.id === "pregen-lamplighter");
  expect("sheets: the players' rows carry nothing of a GM-only sheet (not even that it exists)", varn && !Object.keys(varn).some((k) => k.startsWith("sheet_")));
  expect("sheets: the players' rows say a players' sheet is there", oda && oda.sheet_template === "dnd5e" && oda.sheet_visibility === "players");
  expect("sheets: the mark is for cards with a sheet, in both languages", sheetMark(gmRows.find((p) => p.id === "captain-varn")).includes("Has a character sheet")
    && sheetMark(oda, "it").includes("i giocatori possono leggere") && sheetMark(varn) === "" && sheetMark(gmRows.find((p) => p.id === "quay-goblin")) === "");
  // operations: fields merge one by one, `data` whole; the inverse gives the document back
  const node0 = (d, id) => d.nodes.find((n) => n.id === id);
  const canon = (d) => JSON.stringify(O.canonical({ ...d, issues: [] }));
  for (const [label, set] of [["visibility", { sheet: { visibility: "players" } }], ["data", { sheet: { data: { name: "Varn", system: {} } } }], ["removal", { sheet: null }], ["public", { sheet: { public: null } }]]) {
    const ops = [{ op: "update_node", id: "captain-varn", set }];
    const after = O.applyOps(sd, ops).doc;
    const back = O.applyOps(after, O.inverseOps(sd, ops)).doc;
    expect(`sheets: undoing a change of ${label} gives the document back`, canon(back) === canon(sd) && canon(after) !== canon(sd));
  }
  const vis = O.applyOps(sd, [{ op: "update_node", id: "captain-varn", set: { sheet: { visibility: "players" } } }]).doc;
  expect("sheets: a change of visibility keeps the sheet's data", sheetVisibility(node0(vis, "captain-varn")) === "players" && node0(vis, "captain-varn").sheet.data.name === "Captain Ilse Varn");
  const given = O.applyOps(sd, [{ op: "update_node", id: "quay-goblin", set: { sheet: { template: "essential", data: { name: "Quay Goblin" } } } }]).doc;
  expect("sheets: giving the goblin a sheet answers the note", !evaluate(given).some((i) => i.kind === "npc_no_sheet"));
  expect("sheets: a document with a sheet says revision 1.3", O.canonical({ ...sd, revision: "1.1" }).revision === "1.3" && O.canonical(doc).revision === (doc.revision || "1.0"));
  for (const [set, why] of [[{ sheet: { template: "essential" } }, "sheet.data is an object"], [{ sheet: { template: "essential", data: {}, visibility: "all" } }, "sheet.visibility"],
    [{ sheet: { template: "essential", data: { x: "y".repeat(300000) } } }, "a sheet holds at most 262144"], [{ sheet: { template: "Bad Slug", data: {} } }, "sheet.template"]]) {
    let msg = "";
    try { O.applyOps(sd, [{ op: "update_node", id: "quay-goblin", set }]); } catch (e) { msg = e.reason || String(e); }
    expect(`sheets: refused (${why})`, msg.includes(why));
  }
  let msg = "";
  try { O.applyOps(sd, [{ op: "update_node", id: "arrival", set: { sheet: { template: "essential", data: {} } } }]); } catch (e) { msg = e.reason || String(e); }
  expect("sheets: refused on a scene (only an npc or a pregen has a sheet)", msg.includes("only an npc or a pregen has a sheet"));
  // Details: the GM's box, the players' box, and a host's summary shown as text only
  const info = { lang: "en", template: { id: "dnd5e", title: "D&D 5e" }, summaries: { "captain-varn": { name: "Captain Ilse Varn", template: "D&D 5e", tracks: [{ label: "Hit points", value: 27, max: 27 }], stats: [{ label: "<b>AC</b>", value: 15 }] } } };
  const edit = sheetBoxHTML(node0(sd, "captain-varn"), { mode: "edit", host: true, info });
  expect("sheets: Details shows the host's summary, the visibility and Open the sheet", edit.includes("Hit points") && edit.includes("27 / 27") && edit.includes('data-field="sheetVis"') && edit.includes("Open the sheet") && edit.includes("data-sheet-remove"));
  expect("sheets: a summary is text, never markup", edit.includes("&lt;b&gt;AC&lt;/b&gt;") && !edit.includes("<b>AC</b>") && summaryHTML(null) === "");
  expect("sheets: an NPC with none gets Give them a sheet, with a host", sheetBoxHTML(node0(sd, "quay-goblin"), { mode: "edit", host: true, info }).includes("Give them a sheet")
    && !sheetBoxHTML(node0(sd, "quay-goblin"), { mode: "edit", host: false }).includes("data-sheet-open") && sheetBoxHTML(node0(sd, "quay-goblin"), { mode: "gm", host: true }) === "");
  expect("sheets: a scene has no sheet box", sheetBoxHTML(node0(sd, "arrival"), { mode: "edit", host: true }) === "");
  expect("sheets: players get a box only for a players' sheet", sheetBoxHTML(node0(sd, "captain-varn"), { mode: "players" }) === "" && sheetBoxHTML(node0(sd, "pregen-lamplighter"), { mode: "players" }).includes("data-sheet-box"));
  expect("sheets: the box in Italian", sheetBoxHTML(node0(sd, "captain-varn"), { mode: "edit", host: true, info: { ...info, lang: "it" } }).includes("Chi può vedere la scheda"));
  sdb.free?.();
}

process.exit(failed ? 1 : 0);
