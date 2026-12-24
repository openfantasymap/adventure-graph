// Load the viewer's dataset into Relate's WASM build under Node and run every query the page uses,
// every example, and every browser check; then compare the checks' rows with the stored issues.
//   docker run --rm -v "$PWD":/app -w /app node:22-slim node tests/web_smoke.mjs [file.json]
import { readFileSync } from "node:fs";
import { initSync, RelateDb } from "../web/vendor/relate-wasm/relate.js";
import { loadDocument } from "../web/loader.js";
import { Q, EXAMPLES } from "../web/queries.js";
import { readGraph, clueCount, discoverable } from "../web/graph.js";
import { storyModel, layoutStory, storyPositions } from "../web/story.js";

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
process.exit(failed ? 1 : 0);
