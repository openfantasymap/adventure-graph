// Load the viewer's dataset into Relate's WASM build under Node and run every query the page uses,
// every example, and every browser check; then compare the checks' rows with the stored issues.
//   docker run --rm -v "$PWD":/app -w /app node:22-slim node tests/web_smoke.mjs [file.json]
import { readFileSync } from "node:fs";
import { initSync, RelateDb } from "../web/vendor/relate-wasm/relate.js";
import { loadDocument } from "../web/loader.js";
import { Q, EXAMPLES } from "../web/queries.js";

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
process.exit(failed ? 1 : 0);
