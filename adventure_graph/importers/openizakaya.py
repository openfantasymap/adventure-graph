"""An OpenIzakaya module (``openizakaya/1``) as an adventure graph.

A tavern is a subgraph of an adventure: the evenings are acts, the regulars' beats and the
overheard conversations are scenes, the regulars and walk-ins are NPCs, the notes (rumours)
are clues with their truth kept for the GM, the hooks and levers stay hooks and levers, the
areas are locations, and the optional rules hints become system-specific checks.

What the module states is converted mechanically (this file). What it only implies, the
secrets behind the undercurrent and which clue points to which, is design work: it lives in an
**overlay** (a JSON file of nodes and edges, merged by id) next to the converted adventure, so
the mechanical part can be rerun whenever the module changes.

    convert(module_dir, overlay=None) -> (document, {path: text} side files)

Only the module folder is read: nothing outside it (and nothing of any other module) can enter
the graph.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .. import model as M

REPO = "https://github.com/sirmmo/openizakaya"
LIGHT = {"fire": (4.5, 9, "#ff8a30"), "lantern": (4.5, 9, "#ffd08a"), "candle": (1.5, 3, "#ffc870"),
         "torch": (6, 12, "#ff9b40")}
WORDS = {
    "opening": {"en": "Opening: {t}", "it": "Apertura: {t}"},
    "finale": {"en": "Finale", "it": "Finale"},
    "and": {"en": " and ", "it": " e "},
    "secret": {"en": "{n}’s secret", "it": "Il segreto di {n}"},
    "credits": {"en": "Credits", "it": "Crediti"},
    "board": {"en": "The board", "it": "La lavagna"},
    "places": {"en": "Where to sit", "it": "Dove sedersi"},
    "plan": {"en": "{t}: the floor plan", "it": "{t}: la pianta"},
    "seats": {"en": "seats", "it": "posti"},
}


def _read(base: Path, rel: str) -> Any:
    return json.loads((base / rel).read_text(encoding="utf-8"))


def _loc(d: Any, langs: list[str]) -> dict | None:
    if isinstance(d, dict):
        out = {l: d[l] for l in langs if isinstance(d.get(l), str) and d[l]}
        return out or None
    if isinstance(d, str) and d:
        return {langs[0]: d}
    return None


def _fill(word: str, langs: list[str], **kw: dict) -> dict:
    return {l: WORDS[word].get(l, WORDS[word]["en"]).format(**{k: (v.get(l) or v.get("en") or next(iter(v.values())))
                                                                   for k, v in kw.items()}) for l in langs}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


class _Builder:
    def __init__(self, langs: list[str], module: str):
        self.langs, self.module = langs, module
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}

    def node(self, id_: str, kind: str, name: dict, origin: str, **kw: Any) -> dict:
        n = {"id": id_, "kind": kind, "name": name, **{k: v for k, v in kw.items() if v not in (None, {}, [])},
             "provenance": {"origin": f"openizakaya:{self.module}/{origin}", "source": kw.pop("source", None) or self.module}}
        n.pop("source", None)
        if id_ in self.nodes:
            raise ValueError(f"two nodes would be {id_!r}")
        self.nodes[id_] = n
        return n

    def edge(self, a: str, rtype: str, b: str, vis: str = "players", **kw: Any) -> None:
        key = (a, rtype, b, kw.get("id") or "")
        if key in self.edges:
            old = self.edges[key]
            for ns in ("data", "gm"):
                if kw.get(ns):
                    old.setdefault(ns, {}).update(kw[ns])
            return
        self.edges[key] = {"from": a, "type": rtype, "to": b, "visibility": vis,
                           **{k: v for k, v in kw.items() if v}}


def _scene_files(base: Path) -> dict[str, dict]:
    idx = _read(base, "data/scenes/index.json")["scenes"]
    return {s: _read(base, f"data/scenes/{s}.json") for s in idx}


def _lines(scene: dict):
    for ln in scene.get("lines", []):
        yield ln
        for ch in ln.get("choice", []) or []:
            yield ch


def ofm_scene(module: dict, gm: dict, plan: dict, lang: str) -> dict:
    """The venue as an ``ofm-scene/1`` description (what ofm-map-canvas and the Foundry renderer read)."""
    langs = module["languages"]
    tx = lambda o: (o.get(lang) or o.get(langs[0]) or "") if isinstance(o, dict) else (o or "")  # noqa: E731
    areas = gm.get("areas", [])
    seats = sorted(((int(k), v) for k, v in plan.get("seats", {}).items()))
    area_of = {s: a for a in areas for s in a["seats"]}
    spots = [{"id": f"seat-{s}", "kind": "seat", "seat": s, "area": area_of[s]["id"] if s in area_of else None,
              "name": f"{tx(area_of[s]['name'])}, {s}" if s in area_of else str(s), "x": x, "y": y, "r": 0.5}
             for s, (x, y) in seats]
    notes = []
    for a in areas:
        at = [(x, y) for s, (x, y) in seats if s in a["seats"]]
        if at:
            notes.append({"x": round(sum(p[0] for p in at) / len(at), 3),
                          "y": round(max(0.3, min(p[1] for p in at) - 0.6), 3), "text": tx(a["name"])})
    return {
        "format": "ofm-scene/1", "source": "openizakaya", "title": tx(module["title"]),
        "ref": f"{module['id']}@{module['version']}", "link": REPO,
        "grid": {"type": "square", "distance": plan.get("grid", {}).get("distance", 5),
                 "units": plan.get("grid", {}).get("units", "ft")},
        "size": plan["size"], "ground": plan.get("ground", "cobbles"),
        "floors": [{"role": r.get("role", "wood"), "poly": r["poly"], **({"color": r["color"]} if r.get("color") else {})}
                   for r in plan.get("rooms", [])],
        "lines": [],
        "walls": [{"c": w[:4], "kind": w[4] if len(w) > 4 else "wall"} for w in plan.get("walls", [])],
        "lights": [{"x": l["x"], "y": l["y"], "kind": l["kind"], "bright_m": LIGHT.get(l["kind"], LIGHT["lantern"])[0],
                    "dim_m": LIGHT.get(l["kind"], LIGHT["lantern"])[1], "color": LIGHT.get(l["kind"], LIGHT["lantern"])[2]}
                   for l in plan.get("lights", [])],
        "props": [{"x": p["x"], "y": p["y"], "w": p.get("w", 1), "h": p.get("h", 1), "rot": p.get("rot", 0),
                   "kind": p["kind"]} for p in plan.get("props", [])],
        "notes": notes, "spots": spots,
    }


def convert(module_dir: str | Path, overlay: dict | None = None) -> tuple[dict, dict[str, str]]:
    base = Path(module_dir)
    mod = _read(base, "module.json")
    if mod.get("format") != "openizakaya/1":
        raise ValueError(f"{base}/module.json is not an openizakaya/1 module")
    gm = _read(base, "data/gm.json")
    cast = _read(base, "data/cast.json")["people"]
    notes_file = _read(base, "data/notes.json")
    events = _read(base, "data/events.json")
    season = _read(base, "data/season.json")
    menu = _read(base, "data/menu.json")
    people = {p: _read(base, f"data/people/{p}.json") for p in _read(base, "data/people/index.json")["people"]}
    scenes = _scene_files(base)
    langs = mod["languages"]
    mid = mod["id"]
    B = _Builder(langs, mid)
    L = lambda d: _loc(d, langs)  # noqa: E731
    title = L(mod["title"])
    srd = (gm.get("rules") or {}).get("srd-5.2.1")

    # -------------------------------------------------------------- the people
    persons: dict[str, dict] = {k: v for k, v in cast.items() if k != "narr"}
    for who, p in people.items():
        persons[who] = p["person"]
    keeper = gm.get("staff", {}).get("keeper")
    for who, p in sorted(persons.items()):
        is_reg = who in people
        origin = f"data/people/{who}.json#/person" if is_reg else f"data/cast.json#/people/{who}"
        data: dict[str, Any] = {"role": L(p.get("role")), "looks": L(gm.get("looks", {}).get(who)),
                                "cast": p.get("kind")}
        if p.get("seat"):
            data["seat"] = p["seat"]
        reg = gm.get("regulars", {}).get(who) or {}
        B.node(who, "npc", L(p.get("full") or p.get("name")) or {langs[0]: who}, origin,
               text=L(p.get("role")), visibility="players",
               disclosure="open" if who == keeper or p.get("kind") in ("host", "voice") else "revealed",
               data={k: v for k, v in data.items() if v}, gm={"wants": L(reg.get("wants"))} if reg.get("wants") else None)
        if reg.get("secret"):
            sid = f"secret-{who}"
            B.node(sid, "secret", _fill("secret", langs, n=L(p.get("name")) or {langs[0]: who}),
                   f"data/gm.json#/regulars/{who}/secret", text=L(reg["secret"]), visibility="players",
                   disclosure="revealed")
            B.edge(who, "hides", sid, "players")
    for who, o in sorted((gm.get("offstage") or {}).items()):
        en = o.get("en", "") if isinstance(o, dict) else str(o)
        name = {l: (o.get(l) or en).split(",")[0].strip() for l in langs} if isinstance(o, dict) else {langs[0]: who}
        B.node(who, "npc", name, f"data/gm.json#/offstage/{who}", visibility="gm", data={"offstage": True},
               gm={"about": L(o)})

    # --------------------------------------------------------------- the places
    venue = "venue"
    B.node(venue, "location", L(mod.get("venueName")) or title, "module.json#/venueName", visibility="players",
           disclosure="open", data={"seats": mod["venue"]["seats"], "sign": mod.get("sign")} if mod.get("sign") else
           {"seats": mod["venue"]["seats"]})
    area_of_seat: dict[int, str] = {}
    for i, a in enumerate(gm.get("areas", [])):
        aid = f"area-{a['id']}"
        flags = {k: True for k in ("quiet", "outside") if a.get(k)}
        B.node(aid, "location", L(a["name"]), f"data/gm.json#/areas/{i}", text=L(a.get("about")),
               visibility="players", disclosure="open", data={"seats": a["seats"], **flags})
        B.edge(aid, "is_in", venue, "players")
        for s in a["seats"]:
            area_of_seat[s] = aid
    for seat, heard in sorted((gm.get("earshot") or {}).items(), key=lambda kv: int(kv[0])):
        frm = area_of_seat.get(int(seat))
        targets = sorted({area_of_seat[h] for h in heard if h in area_of_seat})
        for t in targets:
            B.edge(frm, "relates_to", t, "gm", data={"relation": "overhears", "seat": int(seat),
                                                      "seats": [h for h in heard if area_of_seat.get(h) == t]})
    for who, p in persons.items():
        if p.get("seat") and p["seat"] in area_of_seat:
            B.edge(who, "is_in", area_of_seat[p["seat"]], "players", data={"seat": p["seat"]})

    # ------------------------------------------------------------ the evenings
    weeks = {w["w"]: w for w in season.get("weeks", [])}
    evs = gm.get("evenings", [])
    for e in evs:
        n = e["n"]
        night = (weeks.get(n) or {}).get("nights", [{}])[0]
        ev = events.get("events", {}).get(night.get("event")) or {}
        B.node(f"evening-{n}", "act", L(e["title"]), f"data/gm.json#/evenings/{n - 1}", text=L(ev.get("summary")),
               visibility="players", disclosure="revealed",
               data={k: v for k, v in {"n": n, "start": True if n == 1 else None, "weather": night.get("weather"),
                                       "event": night.get("event")}.items() if v is not None},
               gm={"coming": L(e.get("coming"))})
        if n > 1:
            B.edge(f"evening-{n - 1}", "leads_to", f"evening-{n}", "players", data={"flow": "linear"})

    def in_weeks(sid: str, w: list[int]) -> None:
        for n in range(w[0], w[1] + 1):
            if f"evening-{n}" in B.nodes:
                B.edge(sid, "part_of", f"evening-{n}", "players")

    file_scene: dict[str, str] = {}
    joins: dict[str, dict] = {}
    for who, p in people.items():
        for j in p.get("joins", []):
            joins[j["id"]] = {**j, "_who": who}
    # the regulars' beats
    for who, p in sorted(people.items()):
        beats = p["arc"]["beats"]
        for i, b in enumerate(beats):
            files = sorted({v for k, v in b.get("visit", {}).items() if v in scenes} | ({b["main"]} if b.get("main") in scenes else set()))
            for f in files:
                file_scene[f] = b["id"]
            B.node(b["id"], "scene", L(b["title"]), f"data/people/{who}.json#/arc/beats/{i}", text=L(b.get("summary")),
                   visibility="players", disclosure="revealed",
                   data={"regular": who, "beat": b["n"], "weeks": b["weeks"], "files": files,
                         **({"visit": next(iter(b["visit"]))} if b.get("visit") else {})})
            in_weeks(b["id"], b["weeks"])
            B.edge(who, "appears_in", b["id"], "players")
            if b.get("with"):
                B.edge(b["with"], "appears_in", b["id"], "players")
            if i:
                needs = b.get("needs") or []
                B.edge(beats[i - 1]["id"], "leads_to", b["id"], "players",
                       data={"flow": "branch" if needs else "linear"},
                       gm={"precondition": "; ".join(needs)} if needs else None)
            for need in b.get("needs") or []:
                kind, _, jid = need.partition(":")
                j = joins.get(jid) if kind == "join" else None
                if not j:
                    B.nodes[b["id"]]["data"]["needsRefs"] = [need]  # an unknown join: flagged by dangling_ref
                    continue
                for nid in j["notes"]:
                    B.edge(b["id"], "requires", nid, "players", data={"join": jid})
                    B.edge(nid, "leads_to", b["id"], "players",
                           data={"join": jid, "joinKind": j["kind"], "ask": L(j), "short": L(j.get("short"))})
    # conversations and the house's scenes that are no beat
    conv_weeks: dict[str, list[int]] = {}
    for who, p in people.items():
        for c in p.get("conversations", []):
            conv_weeks[c["id"]] = c["weeks"]
    for c in events.get("conversations", []):
        conv_weeks[c["id"]] = c["weeks"]
    intro_of = {ev["intro"]: k for k, ev in events.get("events", {}).items() if ev.get("intro")}
    ev_n = {night.get("event"): w for w, wk in weeks.items() for night in wk.get("nights", [])}
    endings = set((mod.get("ending") or {}).get("scenes") or [])

    def cast_name(ids: list[str]) -> dict:
        names = [persons.get(c, {}).get("name") or persons.get(c, {}).get("full") or {"en": c} for c in ids]
        return {l: WORDS["and"][l if l in WORDS["and"] else "en"].join(
            (nm.get(l) or nm.get("en") or next(iter(nm.values()))) for nm in names) for l in langs}

    for sid, sc in sorted(scenes.items()):
        if sid in file_scene:
            continue
        origin = f"data/scenes/{sid}.json"
        cast_ids = [c for c in sc.get("cast", []) if c in persons]
        if sid in intro_of:
            ev = events["events"][intro_of[sid]]
            n = ev_n.get(intro_of[sid])
            B.node(sid, "scene", _fill("opening", langs, t=L(ev["title"])), origin, text=L(ev.get("summary")),
                   visibility="players", disclosure="revealed", data={"files": [sid], "opening": True})
            if n:
                B.edge(sid, "part_of", f"evening-{n}", "players")
        elif sid in endings:
            B.node(sid, "scene", _fill("finale", langs), origin, visibility="players", disclosure="revealed",
                   data={"files": [sid], "ending": True})
            if evs:
                B.edge(f"evening-{evs[-1]['n']}", "leads_to", sid, "players", data={"flow": "linear"})
        else:
            B.node(sid, "scene", cast_name(sc.get("pair") or cast_ids), origin, text=L(sc.get("teaser")),
                   visibility="players", disclosure="revealed",
                   data={"files": [sid], "overheard": bool(sc.get("overheard"))})
            if sid in conv_weeks:
                in_weeks(sid, conv_weeks[sid])
        file_scene[sid] = sid
        for c in cast_ids:
            B.edge(c, "appears_in", sid, "players")
    for sid, sc in scenes.items():  # everyone a beat's own files put on stage
        for c in sc.get("cast", []):
            if c in persons:
                B.edge(c, "appears_in", file_scene[sid], "players")

    # ---------------------------------------------------------------- the clues
    subjects = dict(notes_file.get("subjects", {}))
    for p in people.values():
        subjects.update(p.get("subjects", {}))
    all_notes = [(n, "data/notes.json#/notes/" + str(i)) for i, n in enumerate(notes_file.get("notes", []))]
    for who, p in people.items():
        all_notes += [(n, f"data/people/{who}.json#/notes/{i}") for i, n in enumerate(p.get("notes", []))]
    for n, origin in sorted(all_notes, key=lambda x: x[0]["id"]):
        ru = gm.get("rumours", {}).get(n["id"]) or {}
        subj = L(subjects.get(n.get("subject"))) or {langs[0]: n.get("subject") or n["id"]}
        about = persons.get(n.get("about"), {})
        who_nm = about.get("name") or {langs[0]: n.get("about", "")}
        name = {l: f"{subj.get(l, subj.get(langs[0]))[:1].upper()}{subj.get(l, subj.get(langs[0]))[1:]} "
                   f"({who_nm.get(l) or who_nm.get('en') or n.get('about')})" for l in langs}
        B.node(n["id"], "clue", name, origin, text=L(n), visibility="players", disclosure="revealed",
               data={"subject": n.get("subject")} if n.get("subject") else None,
               gm={k: v for k, v in {"truth": ru.get("truth"), "behind": L(ru.get("behind"))}.items() if v})
        if n.get("about") in persons:
            B.edge(n["about"], "knows", n["id"], "players")
    note_ids = {n["id"] for n, _ in all_notes}
    for sid, sc in scenes.items():
        for ln in _lines(sc):
            if ln.get("note") in note_ids:
                B.edge(file_scene[sid], "reveals", ln["note"], "players", data={"line": ln["id"]})

    # ------------------------------------------------------- hooks and levers
    flags_set: dict[str, str] = {}
    for sid, sc in scenes.items():
        for ln in _lines(sc):
            for f in ((ln.get("set") or {}).get("flag") or {}):
                flags_set.setdefault(f, file_scene[sid])
    for i, h in enumerate(gm.get("hooks", [])):
        hid = f"hook-{h['id']}"
        B.node(hid, "hook", L(h["title"]), f"data/gm.json#/hooks/{i}", text=L(h.get("pitch")), visibility="players",
               disclosure="revealed", gm={"text": L(h.get("gm"))})
        if h.get("who") in persons:
            B.edge(h["who"], "offers", hid, "players")
        if h.get("beat"):
            if h["beat"] in B.nodes:
                B.edge(h["beat"], "offers", hid, "players")
            else:
                B.nodes[hid].setdefault("data", {})["beatRef"] = h["beat"]
    for i, lv in enumerate(gm.get("levers", [])):
        lid = f"lever-{lv['id']}"
        cond = lv.get("if")
        B.node(lid, "lever", L(lv["title"]), f"data/gm.json#/levers/{i}", text=L(lv.get("text")), visibility="players",
               disclosure="open" if not cond else "revealed",
               data={k: v for k, v in {"lever": lv.get("kind"), "price": lv.get("price")}.items() if v is not None},
               gm={"condition": cond} if cond else None)
        if keeper:
            B.edge(keeper, "offers", lid, "players")
        if cond:
            kind, _, arg = cond.partition(":")
            if kind == "heard" and arg in B.nodes:
                B.edge(arg, "offers", lid, "players")
            elif kind == "flag" and arg in flags_set:
                B.edge(flags_set[arg], "offers", lid, "players", gm={"flag": arg})
            elif kind == "night":
                m = re.match(r">=\s*(\d+)", arg)
                if m and f"evening-{m.group(1)}" in B.nodes:
                    B.edge(f"evening-{m.group(1)}", "offers", lid, "players")

    # --------------------------------------------------------------- handouts
    def cp(v: int) -> str:
        return f"{v // 100} gp" if v % 100 == 0 and v >= 100 else f"{v // 10} sp" if v % 10 == 0 and v >= 10 else f"{v} cp"
    board = {l: "\n".join(f"- {it['name'].get(l, it['name']['en'])}"
                          f"{(' — ' + it['sub'].get(l, it['sub']['en'])) if it.get('sub') else ''}: {cp(it['price'])}"
                          for it in menu.get("items", [])) for l in langs}
    places = {l: "\n".join(f"- {a['name'].get(l, a['name']['en'])} ({WORDS['seats'].get(l, 'seats')} "
                           f"{', '.join(map(str, a['seats']))}): {a.get('about', {}).get(l, '')}"
                           for a in gm.get("areas", [])) for l in langs}
    credit_line = f"{title.get('en')}, by Marco Montanari, CC BY 4.0 ({REPO})" if "Montanari" in \
        (base / "CREDITS.md").read_text(encoding="utf-8") else f"{title.get('en')}, CC BY 4.0"
    credits = {l: credit_line + ((" " + srd["attribution"]) if srd else "") for l in langs}
    for hid, word, text, origin in (("handout-credits", "credits", credits, "CREDITS.md"),
                                    ("handout-board", "board", board, "data/menu.json#/items"),
                                    ("handout-places", "places", places, "data/gm.json#/areas")):
        B.node(hid, "handout", _fill(word, langs), origin, text=text, visibility="players", disclosure="open",
               data={"to": "table"})
        B.edge(f"evening-{evs[0]['n']}" if evs else venue, "hands_out", hid, "players", data={"to": "table"})

    # -------------------------------------------------------------------- map
    side: dict[str, str] = {}
    plan_path = base / "data/scene.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        for l in langs:
            side[f"maps/venue-{l}.ofm-scene.json"] = json.dumps(ofm_scene(mod, gm, plan, l), ensure_ascii=False,
                                                                 indent=1) + "\n"
        B.node("venue-plan", "map", _fill("plan", langs, t=title), "data/scene.json", visibility="players",
               disclosure="open", data={"format": "ofm-scene/1",
                                        "files": [f"maps/venue-{l}.ofm-scene.json" for l in langs],
                                        "size": plan["size"]})
        B.edge("venue-plan", "depicts", venue, "players")

    # ------------------------------------------------------------- the rules
    if srd:
        B.node("srd-5.2.1", "ruleset", {l: srd.get("name", "SRD 5.2.1") for l in langs}, "data/gm.json#/rules/srd-5.2.1",
               text={l: srd["attribution"] for l in langs}, visibility="players", disclosure="open",
               system="srd-5.2.1", source="srd-5.2.1",
               gm={k: L(srd.get(k)) for k in ("about", "creatures", "levers") if srd.get(k)})
        line_scene = {ln["id"]: file_scene[sid] for sid, sc in scenes.items() for ln in _lines(sc) if ln.get("id")}
        for i, c in enumerate(srd.get("checks", [])):
            cid = f"check-{c['id']}"
            B.node(cid, "check", {l: f"{c['check']}, DC {c['dc']}" for l in langs},
                   f"data/gm.json#/rules/srd-5.2.1/checks/{i}", text=L(c.get("reveals")), visibility="gm",
                   system="srd-5.2.1", source="srd-5.2.1",
                   data={"check": c["check"], "dc": c["dc"], "line": c.get("at", {}).get("line")})
            B.edge(cid, "in_rules", "srd-5.2.1", "gm")
            sc_id = line_scene.get(c.get("at", {}).get("line"))
            if sc_id:
                B.edge(cid, "at", sc_id, "gm", data={"line": c["at"]["line"]})
            else:
                B.nodes[cid]["data"]["lineRef"] = c.get("at", {}).get("line", "")

    meta = {
        "id": mid, "title": title, "version": str(mod.get("version", "1")), "languages": langs, "tier": "public",
        "licence": "CC-BY-4.0",
        "credits": [{"text": credit_line, "licence": "CC-BY-4.0", "url": REPO}]
                   + ([{"text": srd["attribution"], "licence": "CC-BY-4.0", "url": "https://www.dndbeyond.com/srd"}] if srd else []),
        "sources": [{"id": mid, "platform": "open", "title": title.get("en"), "publisher": "Marco Montanari",
                     "licence": "open", "url": REPO}]
                   + ([{"id": "srd-5.2.1", "platform": "open", "title": "System Reference Document 5.2.1",
                        "publisher": "Wizards of the Coast LLC", "licence": "open", "url": "https://www.dndbeyond.com/srd"}]
                      if srd else []),
        "origin": {"format": "openizakaya/1", "module": mid, "version": str(mod.get("version")), "repo": REPO},
        "systems": ["srd-5.2.1"] if srd else [],
    }
    doc = {"format": M.FORMAT, "adventure": meta, "nodes": list(B.nodes.values()), "edges": list(B.edges.values())}
    if overlay:
        doc = apply_overlay(doc, overlay)
    return doc, side


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("name", "text"):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def apply_overlay(doc: dict, overlay: dict) -> dict:
    """Merge an overlay: nodes patch or add by id (``null`` removes a field), edges add (or patch
    the same from/type/to), ``remove_edges`` drops edges, ``adventure`` patches the meta."""
    nodes = {n["id"]: n for n in doc["nodes"]}
    for n in overlay.get("nodes", []):
        if n["id"] in nodes:
            nodes[n["id"]] = _merge(nodes[n["id"]], n)
        else:
            nodes[n["id"]] = {**n, "provenance": {"origin": "overlay.json", "source": doc["adventure"]["id"],
                                                  **(n.get("provenance") or {})}}
    edges = {(e["from"], e["type"], e["to"], e.get("id") or ""): e for e in doc["edges"]}
    for e in overlay.get("remove_edges", []):
        edges.pop((e["from"], e["type"], e["to"], e.get("id") or ""), None)
    for e in overlay.get("edges", []):
        k = (e["from"], e["type"], e["to"], e.get("id") or "")
        edges[k] = _merge(edges[k], e) if k in edges else {"visibility": "players", **e}
    adv = _merge(doc["adventure"], overlay.get("adventure", {}))
    return {**doc, "adventure": adv, "nodes": list(nodes.values()), "edges": list(edges.values())}
