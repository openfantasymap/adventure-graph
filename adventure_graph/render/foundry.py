"""The adventure as a Foundry VTT Adventure document (v13), one per language.

The same shape as openizakaya-foundry's ``tools/build-adventure.mjs`` writes for this tavern
(``_id``, ``_key``, name, img, caption, description, folders, journal, scenes, the empty
document lists, and the cast in ``flags``), so the two can be compared, but built from the graph:

* **folders**: one for the players' journals, one for the GM's, one for scenes;
* **journals**: the credits and the open handouts for everyone (ownership OBSERVER); then one
  journal per kind (acts and scenes, places, NPCs, clues, secrets...) with a page per node.
  A page for a node players may learn is ownership NONE until the GM shares it; its GM fields
  sit in a ``<section class="secret">`` block, which Foundry shows only to owners. GM-only nodes'
  journals live in the GM folder;
* **links**: every edge is a ``@UUID[JournalEntry.<id>.JournalEntryPage.<id>]{name}`` link, so
  the graph is navigable inside Foundry;
* **scenes**: a map node with an ``ofm-scene/1`` file becomes a scene (walls, doors, windows,
  lights, the seats as flags, as ofm-map-canvas reads them);
* **cast**: NPCs, system-neutral, in ``flags`` (an Actor's type belongs to the world's system);
* **actors** (1.3): an NPC or a pregen **with a sheet** becomes an Actor carrying only what maps
  without knowing the system: its name, its portrait (when the sheet's ``img`` is a link), and in
  ``flags``: the node, its notes, its tracks as ``resources`` (``{key, label, value, max}``), and
  the raw sheet as it is (``flags.adventure-graph.sheet.data``). ``system`` and ``items`` are left
  empty: filling them is the world's system's business (AOTM's Character Vault maps a sheet onto
  an actor inside Foundry, where the system is known). The type is ``npc`` or, for a pregen,
  ``character`` (``actor_types`` says otherwise for a system that names them differently).

Images are not bundled: a scene's background is left to the GM (or ofm-map-canvas).
"""

from __future__ import annotations

import hashlib
import html
from typing import Any

from .. import model as M
from .common import KIND_TITLE, REL_WORDS, UI, audience_view, by_id, credits_lines, play_order, tx, words

MODULE_ID = "adventure-graph"
OWN = {"INHERIT": -1, "NONE": 0, "LIMITED": 1, "OBSERVER": 2, "OWNER": 3}
B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
WALL = {"wall": dict(move=20, sight=20, light=20, sound=20, door=0),
        "door": dict(move=20, sight=20, light=20, sound=20, door=1),
        "window": dict(move=20, sight=0, light=0, sound=10, door=0),
        "fence": dict(move=20, sight=10, light=10, sound=0, door=0),
        "water": dict(move=0, sight=0, light=0, sound=0, door=0)}
FT_PER_M = 3.281
GROUPS = [("act", "scene"), ("location", "map"), ("npc", "faction"), ("clue",), ("secret",), ("hook", "lever"),
          ("item", "handout"), ("pregen",), ("clock", "tracker", "asset"), ("honour",), ("ruleset", "check", "statblock")]


def stable_id(key: str) -> str:
    """A 16-character Foundry document id that is the same for the same key in every build."""
    n = int.from_bytes(hashlib.sha256(key.encode()).digest()[:12], "big")
    out = []
    for _ in range(16):
        n, r = divmod(n, 62)
        out.append(B62[r])
    return "".join(out)


def _e(s: Any) -> str:
    return html.escape(str(s), quote=False)


def _p(s: str) -> str:
    return "".join(f"<p>{_e(line)}</p>" for line in str(s).split("\n") if line.strip())


ACTOR_TYPES = {"npc": "npc", "pregen": "character"}


def _portrait(data: dict) -> str | None:
    img = data.get("img")
    return img if isinstance(img, str) and img.startswith(("https://", "http://")) and len(img) < 2000 else None


def sheet_resources(data: dict) -> list[dict]:
    """A sheet's tracks, read by shape only: AOTM's essential sheet (``system.tracks.<key> {label,
    value, max}``) and the usual ``{value, max}`` pairs of numbers under ``system.attributes`` and
    ``system.resources`` (hit points, in most sheets that follow Foundry's paths)."""
    def num(v: Any) -> bool:
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    out = []
    system = data.get("system") if isinstance(data.get("system"), dict) else {}
    for group in ("tracks", "attributes", "resources"):
        g = system.get(group)
        for key, t in sorted(g.items()) if isinstance(g, dict) else []:
            if isinstance(t, dict) and num(t.get("value")) and (group == "tracks" or num(t.get("max"))):
                label = t.get("label") if isinstance(t.get("label"), str) and t.get("label") else key
                out.append({"key": f"{group}.{key}", "label": label, "value": t["value"],
                            **({"max": t["max"]} if num(t.get("max")) else {})})
    return out[:16]


def sheet_notes(data: dict) -> str:
    system = data.get("system") if isinstance(data.get("system"), dict) else {}
    return "\n".join(str(system[k]) for k in ("concept", "notes") if isinstance(system.get(k), str) and system[k].strip())


def render_foundry(doc: dict, *, lang: str | None = None, maps: dict[str, dict] | None = None,
                   gm_view: bool = True, actor_types: dict[str, str] | None = None) -> dict:
    lang = lang or doc["adventure"]["languages"][0]
    adv = doc["adventure"]
    view = doc if gm_view else audience_view(doc, "players")
    U, R, K = words(UI, lang), words(REL_WORDS, lang), words(KIND_TITLE, lang)
    title = tx(adv["title"], lang)
    key = lambda k: stable_id(f"{adv['id']}:{lang}:{k}")  # noqa: E731
    nodes = by_id(view)
    folders = [
        {"_id": key("folder-public"), "name": title, "type": "JournalEntry", "folder": None, "sorting": "m",
         "sort": 0, "color": "#8a4b1f", "flags": {}},
        {"_id": key("folder-gm"), "name": f"{title} — {U['gmNotes']}", "type": "JournalEntry", "folder": None,
         "sorting": "m", "sort": 100, "color": "#6b2c5a", "flags": {}},
        {"_id": key("folder-scenes"), "name": title, "type": "Scene", "folder": None, "sorting": "m", "sort": 0,
         "color": "#8a4b1f", "flags": {}},
    ]
    f_pub, f_gm, f_scene = (f["_id"] for f in folders)

    # where each node's page lives
    extra = tuple(sorted({n["kind"] for n in view["nodes"]} - {k for g in GROUPS for k in g}))
    groups = GROUPS + ([extra] if extra else [])
    group_of = {k: g for g in groups for k in g}
    page_of: dict[str, tuple[str, str]] = {}
    for n in view["nodes"]:
        g = group_of[n["kind"]]
        page_of[n["id"]] = (key("journal-" + "-".join(g)), key("page-" + n["id"]))
    open_handouts = [n for n in play_order(view) if n["kind"] == "handout" and n.get("disclosure") == "open"
                     and n.get("visibility") == "players"]
    for n in open_handouts:
        page_of[n["id"]] = (key("journal-players"), key("page-" + n["id"]))

    def link(nid: str) -> str:
        j, p = page_of[nid]
        return f"@UUID[JournalEntry.{j}.JournalEntryPage.{p}]{{{tx(nodes[nid]['name'], lang, nid)}}}"

    outs: dict[str, list[dict]] = {}
    for e in view["edges"]:
        outs.setdefault(e["from"], []).append(e)

    def page_html(n: dict) -> str:
        parts = []
        if n.get("text"):
            parts.append(_p(M.WIKILINK_RE.sub(lambda m: m.group(2) or tx(nodes.get(m.group(1), {}).get("name"), lang,
                                                                             m.group(1)), tx(n["text"], lang))))
        data = n.get("data") or {}
        if data:
            parts.append("<ul>" + "".join(f"<li><strong>{_e(k)}</strong>: {_e(tx(v, lang) if isinstance(v, dict) else ', '.join(map(str, v)) if isinstance(v, list) else v)}</li>"
                                          for k, v in data.items()) + "</ul>")
        players_links = [e for e in outs.get(n["id"], []) if e.get("visibility") == "players"]
        gm_links = [e for e in outs.get(n["id"], []) if e.get("visibility", "gm") == "gm"]
        if players_links:
            parts.append(f"<h3>{_e(U['links'])}</h3><ul>" + "".join(
                f"<li>{_e(R.get(e['type'], e['type']))} {link(e['to'])}</li>"
                for e in sorted(players_links, key=M.edge_sort_key)) + "</ul>")
        gm_bits = []
        for k, v in (n.get("gm") or {}).items():
            gm_bits.append(f"<p><strong>{_e(k)}</strong>: {_e(tx(v, lang) if isinstance(v, dict) else v)}</p>")
        if gm_links:
            gm_bits.append("<ul>" + "".join(f"<li>{_e(R.get(e['type'], e['type']))} {link(e['to'])}</li>"
                                            for e in sorted(gm_links, key=M.edge_sort_key)) + "</ul>")
        if gm_bits and n.get("visibility", "gm") != "gm":
            parts.append(f'<section class="secret" id="secret-{stable_id(n["id"])}"><h3>{_e(U["gmNotes"])}</h3>'
                         + "".join(gm_bits) + "</section>")
        elif gm_bits:
            parts.append(f"<h3>{_e(U['gmNotes'])}</h3>" + "".join(gm_bits))
        parts.append(f'<p><em>{_e(M.ref(adv["id"], n["id"]))}</em></p>')
        return "".join(parts)

    def page(n: dict, sort: int) -> dict:
        own = OWN["OBSERVER"] if (n.get("visibility") == "players" and n.get("disclosure") == "open") else OWN["NONE"]
        return {"_id": page_of[n["id"]][1], "name": tx(n["name"], lang, n["id"]), "type": "text",
                "text": {"content": page_html(n), "format": 1}, "sort": sort,
                "title": {"show": True, "level": 1}, "ownership": {"default": own},
                "flags": {MODULE_ID: {"node": n["id"], "kind": n["kind"], "ref": M.ref(adv["id"], n["id"]),
                                      "visibility": n.get("visibility", "gm"),
                                      **({"disclosure": n["disclosure"]} if n.get("disclosure") else {})}}}

    credits_html = "".join(_p(c) for c in credits_lines(view))
    journal = [{"_id": key("journal-credits"), "name": f"{title} — {U['credits']}", "folder": f_pub, "sort": 0,
                "ownership": {"default": OWN["OBSERVER"]}, "flags": {MODULE_ID: {"kind": "credits"}},
                "pages": [{"_id": key("page-credits"), "name": U["credits"], "type": "text",
                           "text": {"content": credits_html, "format": 1}, "sort": 100,
                           "title": {"show": True, "level": 1}, "flags": {}}]}]
    if open_handouts:
        journal.append({"_id": key("journal-players"), "name": f"{title} — {U['players']}", "folder": f_pub, "sort": 100,
                        "ownership": {"default": OWN["OBSERVER"]}, "flags": {MODULE_ID: {"kind": "players"}},
                        "pages": [page(n, 100 * (i + 1)) for i, n in enumerate(open_handouts)]})
    ordered = [n for n in play_order(view) if n not in open_handouts]
    for gi, g in enumerate(groups):
        members = [n for n in ordered if n["kind"] in g]
        if not members:
            continue
        all_gm = all(n.get("visibility", "gm") == "gm" for n in members)
        jid = key("journal-" + "-".join(g))
        journal.append({"_id": jid, "name": " · ".join(K.get(k, k) for k in g), "folder": f_gm if all_gm else f_pub,
                        "sort": 200 + 100 * gi, "ownership": {"default": OWN["NONE"]},
                        "flags": {MODULE_ID: {"kinds": list(g)}},
                        "pages": [page(n, 100 * (i + 1)) for i, n in enumerate(members)]})

    scenes = []
    for n in play_order(view):
        if n["kind"] != "map" or (n.get("data") or {}).get("format") != "ofm-scene/1":
            continue
        desc = (maps or {}).get(next((f for f in (n.get("data") or {}).get("files", []) if f.endswith(f"-{lang}.ofm-scene.json")),
                                     ((n.get("data") or {}).get("files") or [None])[0]))
        if not desc:
            continue
        gp = 100
        cols, rows = desc["size"]
        r1 = lambda v: round(v * 10) / 10  # noqa: E731
        scenes.append({
            "_id": key("scene-" + n["id"]), "name": tx(n["name"], lang), "navName": tx(n["name"], lang),
            "folder": f_scene, "sort": 0, "active": False, "navigation": True, "navOrder": 0,
            "background": {"src": None}, "foreground": None, "thumb": None,
            "width": cols * gp, "height": rows * gp, "padding": 0, "backgroundColor": "#1b1410",
            "initial": {"x": cols * gp // 2, "y": rows * gp // 2, "scale": 0.75},
            "grid": {"type": 1, "size": gp, "distance": desc["grid"]["distance"], "units": desc["grid"]["units"],
                     "style": "solidLines", "thickness": 1, "color": "#000000", "alpha": 0.15},
            "tokenVision": True, "fog": {"exploration": False},
            "environment": {"darknessLevel": 0.25, "globalLight": {"enabled": True}},
            "journal": page_of[n["id"]][0], "journalEntryPage": page_of[n["id"]][1],
            "walls": [{"_id": key(f"wall-{n['id']}-{i}"), "c": [r1(v * gp) for v in w["c"]],
                       **WALL.get(w["kind"], WALL["wall"]), "dir": 0, "ds": 0, "flags": {MODULE_ID: {"kind": w["kind"]}}}
                      for i, w in enumerate(desc.get("walls", []))],
            "lights": [{"_id": key(f"light-{n['id']}-{i}"), "x": r1(l["x"] * gp), "y": r1(l["y"] * gp), "rotation": 0,
                        "walls": True, "vision": False, "hidden": False,
                        "config": {"bright": r1(l["bright_m"] * FT_PER_M), "dim": r1(l["dim_m"] * FT_PER_M),
                                   "color": l["color"], "alpha": 0.25 if l["kind"] == "candle" else 0.35,
                                   "animation": {"type": None if l["kind"] == "lantern" else "torch", "speed": 2,
                                                 "intensity": 2}},
                        "flags": {MODULE_ID: {"kind": l["kind"]}}} for i, l in enumerate(desc.get("lights", []))],
            "regions": [], "tokens": [], "notes": [], "drawings": [], "tiles": [], "sounds": [], "templates": [],
            "ownership": {"default": OWN["NONE"]},
            "flags": {MODULE_ID: {"node": n["id"], "ref": M.ref(adv["id"], n["id"]), "format": "ofm-scene/1",
                                  "spots": [{**s, "px": r1(s["x"] * gp), "py": r1(s["y"] * gp)} for s in desc.get("spots", [])]}},
        })

    cast = [{"node": n["id"], "ref": M.ref(adv["id"], n["id"]), "name": tx(n["name"], lang),
             "role": tx((n.get("data") or {}).get("role") or n.get("text"), lang),
             "looks": tx((n.get("data") or {}).get("looks"), lang), "visibility": n.get("visibility", "gm"),
             "_id": key("actor-" + n["id"]),
             "stats": sorted(e["to"] for e in outs.get(n["id"], []) if e["type"] == "uses_stats"),
             **({"sheet": n["sheet"]["template"]} if n.get("sheet") else {})}
            for n in play_order(view) if n["kind"] == "npc"]
    # an NPC or a pregen with a sheet is an Actor: what maps without knowing the system, and the
    # raw sheet in flags. A players' render holds only the sheets players may have (audience_view).
    types = {**ACTOR_TYPES, **(actor_types or {})}
    sheeted = [n for n in play_order(view) if n["kind"] in M.SHEET_KINDS and n.get("sheet")]
    actors = []
    if sheeted:
        folders.append({"_id": key("folder-actors"), "name": title, "type": "Actor", "folder": None, "sorting": "m",
                        "sort": 0, "color": "#8a4b1f", "flags": {}})
    for i, n in enumerate(sheeted):
        sh = n["sheet"]
        data = sh["data"]
        name = data.get("name") if isinstance(data.get("name"), str) and data["name"].strip() else tx(n["name"], lang, n["id"])
        img = _portrait(data)
        shown = M.sheet_visibility(n) == "players" and n.get("visibility") == "players" and n.get("disclosure") == "open"
        notes = "\n".join(x for x in (tx((n.get("data") or {}).get("role") or n.get("text"), lang), sheet_notes(data)) if x)
        j, p = page_of[n["id"]]
        actors.append({
            "_id": key("actor-" + n["id"]), "name": name[:200], "type": types.get(n["kind"], "npc"), "img": img,
            "system": {}, "items": [], "effects": [], "folder": key("folder-actors"), "sort": 100 * (i + 1),
            "prototypeToken": {"name": name[:200], **({"texture": {"src": img}} if img else {})},
            "ownership": {"default": OWN["OBSERVER"] if shown else OWN["NONE"]},
            "flags": {MODULE_ID: {"node": n["id"], "kind": n["kind"], "ref": M.ref(adv["id"], n["id"]),
                                  "visibility": n.get("visibility", "gm"),
                                  "journal": f"JournalEntry.{j}.JournalEntryPage.{p}",
                                  **({"notes": notes} if notes else {}),
                                  "resources": sheet_resources(data),
                                  "sheet": {k: sh[k] for k in ("ruleset", "template", "visibility", "data") if k in sh}}},
        })
    desc_html = (_p(tx(adv.get("description"), lang)) if adv.get("description") else "") + credits_html
    return {
        "_id": key("adventure"), "_key": f"!adventures!{key('adventure')}", "name": title, "img": None,
        "caption": tx(adv.get("description"), lang)[:200] if adv.get("description") else title,
        "description": desc_html, "sort": 0,
        "actors": actors, "combats": [], "items": [], "tables": [], "macros": [], "cards": [], "playlists": [],
        "scenes": scenes, "journal": journal, "folders": folders,
        "flags": {MODULE_ID: {"adventure": adv["id"], "version": adv.get("version"), "lang": lang,
                              "format": M.FORMAT, "cast": cast}},
    }
