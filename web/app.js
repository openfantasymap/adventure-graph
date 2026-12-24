// The adventure graph viewer: an ofm-adventure/1 export loaded into Relate's WASM build, drawn as
// the canvas layout, with a GM / players toggle, the checks, and a Cypher console.
//   ?data=<url of an ofm-adventure/1 file>   (default: data/<first dataset>.json)
import init, { RelateDb } from "./vendor/relate-wasm/relate.js";
import { loadDocument } from "./loader.js";
import { Q, EXAMPLES } from "./queries.js";

const COLOURS = {
  act: "#8a4b1f", scene: "#c07a2c", location: "#4f7a5a", npc: "#3d6c99", faction: "#5a4f99", clue: "#9a7f16",
  secret: "#9b3b3b", hook: "#2e7a7a", lever: "#4f7a22", item: "#7a6a52", handout: "#7a6a2d", map: "#4f6670",
  pregen: "#6b2c5a", clock: "#99503d", tracker: "#3d8a73", asset: "#6f6b62", ruleset: "#555", check: "#666", statblock: "#777",
};
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const state = { db: null, doc: null, layout: null, fold: null, audience: "gm", lang: "en", sel: null, known: [] };

function q(cypher, params) {
  const res = JSON.parse(state.db.execute(cypher, params ? JSON.stringify(params) : null));
  if (res.error) throw new Error(res.error);
  return res.rows;
}

async function fetchJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

async function start() {
  await init({ module_or_path: new URL("./vendor/relate-wasm/relate_bg.wasm", import.meta.url) });
  const params = new URLSearchParams(location.search);
  let url = params.get("data");
  if (!url) {
    const ds = await fetchJson("data/datasets.json");
    url = `data/${ds.datasets[0]}.json`;
  }
  state.doc = await fetchJson(url);
  state.db = new RelateDb();
  const t = performance.now();
  const counts = loadDocument(state.db, state.doc);
  const base = url.replace(/\.json$/, "");
  state.layout = await fetchJson(`${base}.layout.json`).catch(() => null);
  state.fold = await fetchJson(`${base}.fold.json`).catch(() => null);
  state.checks = await fetchJson("data/checks.json").catch(() => []);
  const adv = state.doc.adventure;
  state.lang = params.get("lang") || adv.languages[0];
  $("lang").innerHTML = adv.languages.map((l) => `<option ${l === state.lang ? "selected" : ""}>${l}</option>`).join("");
  $("title").textContent = adv.title[state.lang] || adv.title.en;
  document.title = `${adv.title.en} · adventure graph`;
  $("dataset").textContent = `${counts.nodes} nodes · ${counts.edges} edges · ${adv.tier || "public"} · Relate WASM ${Math.round(performance.now() - t)} ms`;
  if (state.fold) state.known = [...new Set([...Object.keys(state.fold.table || {}), ...Object.keys((state.fold.seats || {}).s1 || {})])];
  $("examples").innerHTML = `<option value="">Example queries…</option>` + EXAMPLES.map(([l], i) => `<option value="${i}">${esc(l)}</option>`).join("");
  $("cypher").value = EXAMPLES[0][1];
  wire();
  draw();
  renderChecks();
  if (params.get("players") !== null) setAudience("players");
  const pick = params.get("node") || location.hash.slice(1);
  if (pick) select(decodeURIComponent(pick));
  window.__advgraph = { q, select, setAudience, state };
  document.body.dataset.ready = "1";
}

function visible() {
  const p = { lang: state.lang, known: state.known };
  return state.audience === "gm"
    ? { nodes: q(Q.nodesGM, p), edges: q(Q.edgesGM, p) }
    : { nodes: q(Q.nodesPlayers, p), edges: q(Q.edgesPlayers, p) };
}

function draw() {
  const svg = $("svg");
  const { nodes, edges } = visible();
  const L = state.layout || { nodes: {}, groups: [] };
  const S = 0.5, W = 150, H = 48;
  const pos = {};
  let i = 0;
  for (const n of nodes) {
    const p = L.nodes[n.id] || [(i % 12) * 340, 4000 + Math.floor(i / 12) * 180];
    pos[n.id] = [p[0] * S, p[1] * S];
    i++;
  }
  const xs = Object.values(pos).map((p) => p[0]), ys = Object.values(pos).map((p) => p[1]);
  const box = [Math.min(...xs) - 40, Math.min(...ys) - 60, Math.max(...xs) - Math.min(...xs) + W + 80, Math.max(...ys) - Math.min(...ys) + H + 100];
  state.box = box;
  if (!state.view) {
    // start on the acts and scenes, readable; "Fit" shows everything
    const svgEl = $("svg"), aspect = (svgEl.clientHeight || 600) / (svgEl.clientWidth || 800);
    const w = Math.min(box[2], 900);
    state.view = [box[0], box[1], w, w * aspect];
  }
  svg.setAttribute("viewBox", state.view.join(" "));
  const shown = new Set(nodes.map((n) => n.id));
  const groups = (L.groups || []).filter((g) => g.members.some((m) => shown.has(m)));
  const out = [];
  for (const g of groups) {
    out.push(`<g class="group"><rect x="${g.x * S}" y="${g.y * S}" width="${g.w * S}" height="${g.h * S}" rx="10"/><text x="${g.x * S + 12}" y="${g.y * S - 8}">${esc(g.label)}</text></g>`);
  }
  for (const e of edges) {
    if (!pos[e.a] || !pos[e.b]) continue;
    const [ax, ay] = pos[e.a], [bx, by] = pos[e.b];
    out.push(`<line class="edge" data-a="${esc(e.a)}" data-b="${esc(e.b)}" x1="${ax + W / 2}" y1="${ay + H / 2}" x2="${bx + W / 2}" y2="${by + H / 2}"/>`);
  }
  for (const n of nodes) {
    const [x, y] = pos[n.id];
    const gm = n.visibility === "gm";
    const name = n.name.length > 22 ? n.name.slice(0, 21) + "…" : n.name;
    out.push(`<g class="node${gm ? " gm" : ""}" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.kind + ": " + n.name)}">` +
      `<rect x="${x}" y="${y}" width="${W}" height="${H}" rx="8" fill="${COLOURS[n.kind] || "#666"}"/>` +
      `<text x="${x + 8}" y="${y + 19}">${esc(name)}</text>` +
      `<text x="${x + 8}" y="${y + 37}" style="font-size:10px;opacity:.85">${esc(n.kind)}${gm ? " · GM" : ""}</text></g>`);
  }
  svg.innerHTML = out.join("");
  const kinds = [...new Set(nodes.map((n) => n.kind))];
  $("legend").innerHTML = kinds.map((k) => `<span style="background:${COLOURS[k] || "#666"}">${esc(k)}</span>`).join("") +
    (state.audience === "gm" ? `<span class="gmkey">GM only</span>` : "");
  if (state.sel && !shown.has(state.sel)) { state.sel = null; $("tab-node").innerHTML = `<p class="hint">That node is not visible to players.</p>`; }
  if (state.sel) highlight(state.sel);
}

function highlight(id) {
  const svg = $("svg");
  const near = new Set([id]);
  svg.querySelectorAll(".edge").forEach((l) => {
    const hot = l.dataset.a === id || l.dataset.b === id;
    l.classList.toggle("hot", hot);
    if (hot) { near.add(l.dataset.a); near.add(l.dataset.b); }
  });
  svg.querySelectorAll(".node").forEach((g) => {
    g.classList.toggle("sel", g.dataset.id === id);
    g.classList.toggle("dim", !near.has(g.dataset.id));
  });
}

function fieldRows(p, prefix) {
  const out = [];
  for (const [k, v] of Object.entries(p)) {
    if (!k.startsWith(prefix)) continue;
    const rest = k.slice(prefix.length);
    const m = rest.match(/^(.*)_([a-z]{2})$/);
    if (m && m[2] !== state.lang) continue;
    out.push([m ? m[1] : rest, Array.isArray(v) ? v.join(", ") : v]);
  }
  return out;
}

function select(id) {
  const rows = q(Q.node, { id });
  if (!rows.length) return;
  const p = rows[0].p;
  if (state.audience === "players" && !(p.visibility === "players" && (p.disclosure === "open" || state.known.includes(id)))) return;
  state.sel = id;
  highlight(id);
  const name = p[`name_${state.lang}`] || p.name_en || id;
  const text = p[`text_${state.lang}`] || p.text_en || "";
  const gm = state.audience === "gm";
  let links = q(Q.links, { id, lang: state.lang });
  if (!gm) links = links.filter((l) => l.rvis === "players" && l.mvis === "players");
  const data = fieldRows(p, "d_");
  const gmRows = gm ? fieldRows(p, "gm_").concat(fieldRows(p, "play_").map(([k, v]) => [`play: ${k}`, v])) : [];
  const issues = gm ? q(Q.nodeIssues, { id }) : [];
  const fold = state.fold && (state.fold.table[id] || (state.fold.seats.s1 || {})[id]);
  $("tab-node").innerHTML =
    `<div class="kind">${esc(p.kind)}${p.system ? " · " + esc(p.system) : ""}${p.visibility === "gm" ? `<span class="tag gm">GM only</span>` : ""}</div>` +
    `<h2>${esc(name)}</h2>${text ? `<p>${esc(text)}</p>` : ""}` +
    (data.length ? `<dl>${data.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : "") +
    (gmRows.length ? `<div class="gmbox"><h3>For the GM</h3><dl>${gmRows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>` : "") +
    (fold ? `<p class="hint">At the table (example evening): <b>${esc(fold.state)}</b></p>` : "") +
    (links.length ? `<h3>Links</h3><ul class="links">${links.map((l) => `<li>${l.out ? esc(l.type.replace(/_/g, " ")) + " → " : "← " + esc(l.type.replace(/_/g, " ")) + " "}<a data-go="${esc(l.id)}">${esc(l.name)}</a>${gm && l.rvis === "gm" ? `<span class="tag gm">GM</span>` : ""}</li>`).join("")}</ul>` : "") +
    (issues.length ? `<h3>Issues</h3>${issues.map((i) => `<div class="issue ${i.severity}"><b>${esc(i.kind)}</b> ${esc(i.detail)}</div>`).join("")}` : "") +
    `<p class="cy">adv:${esc(state.doc.adventure.id)}/${esc(id)}</p>`;
  showTab("node");
}

function renderChecks() {
  const issues = q(Q.issues);
  $("issue-count").textContent = issues.length ? `(${issues.length})` : "";
  const gm = state.audience === "gm";
  $("tab-checks").innerHTML = gm
    ? `<p class="hint">Stored in the file by <code>advgraph check</code>. Warnings are design feedback for the writer.</p>` +
      issues.map((i) => `<div class="issue ${i.severity}"><b>${esc(i.kind)}</b> · ${esc(i.severity)}<br>${esc(i.detail)}</div>`).join("") +
      `<h3>Run the Cypher checks here</h3><button class="runall" id="runall">Run in the browser</button><div id="live"></div>`
    : `<p class="hint">The checks are the GM's: switch to GM to see them.</p>`;
  const b = $("runall");
  if (b) b.onclick = () => {
    $("live").innerHTML = state.checks.map((c) => {
      let n = "error";
      try { n = q(c.cypher).length; } catch (e) { n = "error: " + e.message; }
      return `<div class="issue ${c.severity}"><b>${esc(c.name)}</b>: ${esc(n)} row(s)<div class="cy">${esc(c.cypher)}</div></div>`;
    }).join("");
  };
}

function showTab(t) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  for (const x of ["node", "checks", "cypher"]) $(`tab-${x}`).hidden = x !== t;
}

function setAudience(a) {
  state.audience = a;
  $("as-gm").classList.toggle("on", a === "gm");
  $("as-players").classList.toggle("on", a === "players");
  $("as-gm").setAttribute("aria-pressed", a === "gm");
  $("as-players").setAttribute("aria-pressed", a === "players");
  const b = $("banner");
  b.hidden = false;
  b.className = "banner" + (a === "gm" ? " gm" : "");
  b.textContent = a === "gm"
    ? "GM view: everything, GM-only nodes outlined in red."
    : state.fold
      ? `Players’ view: open nodes, and what seat s1 and the table know after the example evening (Tabula log, through entry ${state.fold.through}).`
      : "Players’ view: open nodes only.";
  $("tab-cypher").hidden = true;
  document.querySelector('[data-tab="cypher"]').hidden = a !== "gm";
  draw();
  renderChecks();
  if (state.sel) select(state.sel); else showTab("node");
}

function wire() {
  $("as-gm").onclick = () => setAudience("gm");
  $("as-players").onclick = () => setAudience("players");
  $("lang").onchange = (e) => { state.lang = e.target.value; $("title").textContent = state.doc.adventure.title[state.lang]; draw(); if (state.sel) select(state.sel); };
  document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
  $("svg").addEventListener("click", (e) => { const g = e.target.closest(".node"); if (g) select(g.dataset.id); });
  $("svg").addEventListener("keydown", (e) => { const g = e.target.closest(".node"); if (g && (e.key === "Enter" || e.key === " ")) select(g.dataset.id); });
  $("tab-node").addEventListener("click", (e) => { const a = e.target.closest("[data-go]"); if (a) select(a.dataset.go); });
  $("search").addEventListener("change", (e) => {
    const s = e.target.value.trim().toLowerCase();
    const n = visible().nodes.find((x) => x.name.toLowerCase().includes(s) || x.id.includes(s));
    if (n) select(n.id);
  });
  $("examples").onchange = (e) => { if (e.target.value !== "") $("cypher").value = EXAMPLES[+e.target.value][1]; };
  $("run").onclick = () => {
    try {
      const rows = q($("cypher").value);
      const cols = rows.length ? Object.keys(rows[0]) : [];
      $("result").innerHTML = `<p>${rows.length} row(s)</p><table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>` +
        rows.slice(0, 200).map((r) => `<tr>${cols.map((c) => `<td>${esc(typeof r[c] === "object" ? JSON.stringify(r[c]) : r[c])}</td>`).join("")}</tr>`).join("") + "</table>";
    } catch (err) { $("result").textContent = err.message; }
  };
  // pan and zoom
  const svg = $("svg");
  const zoom = (f) => {
    const [x, y, w, h] = state.view;
    state.view = [x + (w - w * f) / 2, y + (h - h * f) / 2, w * f, h * f];
    svg.setAttribute("viewBox", state.view.join(" "));
  };
  $("zoom-in").onclick = () => zoom(1 / 1.4);
  $("zoom-out").onclick = () => zoom(1.4);
  $("zoom-fit").onclick = () => {
    const aspect = svg.clientHeight / svg.clientWidth, [x, y, w, h] = state.box;
    const W = Math.max(w, h / aspect);
    state.view = [x, y, W, W * aspect];
    svg.setAttribute("viewBox", state.view.join(" "));
  };
  let drag = null;
  svg.addEventListener("pointerdown", (e) => { if (e.target.closest(".node")) return; drag = [e.clientX, e.clientY, [...state.view]]; svg.setPointerCapture(e.pointerId); });
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const k = state.view[2] / svg.clientWidth;
    state.view = [drag[2][0] - (e.clientX - drag[0]) * k, drag[2][1] - (e.clientY - drag[1]) * k, drag[2][2], drag[2][3]];
    svg.setAttribute("viewBox", state.view.join(" "));
  });
  svg.addEventListener("pointerup", () => (drag = null));
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const f = e.deltaY > 0 ? 1.15 : 1 / 1.15;
    const r = svg.getBoundingClientRect();
    const [x, y, w, h] = state.view;
    const px = x + ((e.clientX - r.left) / r.width) * w, py = y + ((e.clientY - r.top) / r.height) * h;
    state.view = [px - (px - x) * f, py - (py - y) * f, w * f, h * f];
    svg.setAttribute("viewBox", state.view.join(" "));
  }, { passive: false });
}

start().catch((err) => {
  $("dataset").textContent = "failed";
  $("tab-node").innerHTML = `<p class="issue error">${esc(err.message)}</p>`;
  document.body.dataset.ready = "failed";
});
