"""The adventure as a JSON Canvas 1.0 board (``.canvas``; https://jsoncanvas.org/spec/1.0/), for Obsidian
and the other apps that read it.

Layout: the acts across the top, each a group holding its scenes in play order; under them one
group per kind (clues, secrets, NPCs, places...) as a grid. A node's own ``layout`` (gm-central's
x, y) wins when every played node has one. Colours by kind; GM-only nodes say so in their first
line and carry a red edge on the board. Edges that a group already shows (a scene part of its
act) are not drawn twice.

``files`` maps node ids to vault notes: then nodes are file nodes pointing at the notes (inside a
vault); otherwise they are self-contained text nodes.
"""

from __future__ import annotations

import hashlib

from .common import KIND_TITLE, REL_WORDS, UI, audience_view, play_order, tx, words

COLOURS = {
    "act": "#8a4b1f", "scene": "#c07a2c", "location": "#4f7a5a", "npc": "#3d6c99", "faction": "#5a4f99",
    "clue": "#b89b2e", "secret": "#9b3b3b", "hook": "#2e8a8a", "lever": "#5d8a2e", "item": "#7a6a52",
    "handout": "#8a7a3d", "map": "#4f6670", "pregen": "#6b2c5a", "clock": "#99503d", "tracker": "#3d8a73",
    "asset": "#6f6b62", "honour": "#a8841f", "ruleset": "#555555", "check": "#666666", "statblock": "#777777",
}
EDGE_COLOURS = {"leads_to": "4", "reveals": "3", "points_to": "1", "requires": "2", "hides": "6", "offers": "5"}
W, H, GAP, PAD = 300, 140, 40, 60
COLS = 4


def _cid(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def render_canvas(doc: dict, *, lang: str | None = None, audience: str = "gm", fold: dict | None = None,
                  seat: str | None = None, files: dict[str, str] | None = None, with_layout: bool = False):
    lang = lang or doc["adventure"]["languages"][0]
    view = audience_view(doc, audience, fold=fold, seat=seat)
    U, R, K = words(UI, lang), words(REL_WORDS, lang), words(KIND_TITLE, lang)
    order = play_order(view)
    ids = {n["id"] for n in order}
    acts = [n for n in order if n["kind"] == "act"]
    act_of: dict[str, str] = {}
    for e in view["edges"]:
        if e["type"] == "part_of" and e["to"] in ids and e["from"] not in act_of \
                and any(a["id"] == e["to"] for a in acts):
            act_of[e["from"]] = e["to"]

    cnodes: list[dict] = []
    groups: list[dict] = []
    pos: dict[str, tuple[int, int]] = {}

    def text_of(n: dict) -> str:
        gm = n.get("visibility", "gm") == "gm"
        head = f"**{tx(n['name'], lang, n['id'])}**"
        meta = f"*{n['kind']}{' · ' + n.get('state') if n.get('state') else ''}*"
        lines = ([f"**[{U['gm']}]**"] if gm and audience == "gm" else []) + [head, meta]
        if n.get("text"):
            t = tx(n["text"], lang)
            lines.append(t if len(t) <= 280 else t[:277] + "…")
        return "\n\n".join(lines)

    def add(n: dict, x: int, y: int) -> None:
        pos[n["id"]] = (x, y)
        node = {"id": _cid("n:" + n["id"]), "x": x, "y": y, "width": W, "height": H,
                "color": "1" if (n.get("visibility", "gm") == "gm" and audience == "gm") else COLOURS.get(n["kind"], "#666666")}
        if files and n["id"] in files:
            node.update({"type": "file", "file": files[n["id"]]})
        else:
            node.update({"type": "text", "text": text_of(n)})
        cnodes.append(node)

    laid = [n for n in order if n.get("layout") and "x" in n["layout"] and "y" in n["layout"]]
    if laid and len(laid) == len(order):
        for n in order:
            add(n, int(round(n["layout"]["x"])), int(round(n["layout"]["y"])))
    else:
        x0 = 0
        top = 0
        tallest = 0
        loose = [n for n in order if n["kind"] == "scene" and n["id"] not in act_of]
        columns = [(a, [n for n in order if act_of.get(n["id"]) == a["id"]]) for a in acts]
        if loose:
            columns.append((None, loose))
        for act, scenes in columns:
            gx, gy = x0, top
            gh = PAD + (H + GAP) * (len(scenes) + (1 if act else 0)) + PAD
            label = tx(act["name"], lang) if act else K["scene"]
            cnodes.append({"id": _cid("g:" + (act["id"] if act else "scenes")), "type": "group", "x": gx, "y": gy,
                           "width": W + 2 * PAD, "height": gh, "label": label,
                           "color": COLOURS["act"]})
            groups.append({"label": label, "x": gx, "y": gy, "w": W + 2 * PAD, "h": gh,
                           "members": ([act["id"]] if act else []) + [x["id"] for x in scenes]})
            y = gy + PAD
            if act:
                add(act, gx + PAD, y)
                y += H + GAP
            for s in scenes:
                add(s, gx + PAD, y)
                y += H + GAP
            tallest = max(tallest, gh)
            x0 += W + 2 * PAD + GAP * 2
        top += tallest + GAP * 3
        x0 = 0
        rest_kinds: list[str] = []
        for n in order:
            if n["kind"] not in ("act", "scene") and n["kind"] not in rest_kinds:
                rest_kinds.append(n["kind"])
        row_h = 0
        row_w = max(x0, 4 * (COLS * (W + GAP) + 2 * PAD))
        for kind in rest_kinds:
            members = [n for n in order if n["kind"] == kind]
            cols = min(COLS, len(members))
            rows = (len(members) + cols - 1) // cols
            gw, gh = 2 * PAD + cols * (W + GAP) - GAP, 2 * PAD + rows * (H + GAP) - GAP
            if x0 and x0 + gw > row_w:
                x0, top, row_h = 0, top + row_h + GAP * 3, 0
            cnodes.append({"id": _cid("g:" + kind), "type": "group", "x": x0, "y": top, "width": gw, "height": gh,
                           "label": K.get(kind, kind), "color": COLOURS.get(kind, "#666666")})
            groups.append({"label": K.get(kind, kind), "x": x0, "y": top, "w": gw, "h": gh,
                           "members": [x["id"] for x in members]})
            for i, n in enumerate(members):
                add(n, x0 + PAD + (i % cols) * (W + GAP), top + PAD + (i // cols) * (H + GAP))
            x0 += gw + GAP * 2
            row_h = max(row_h, gh)

    cedges = []
    for e in view["edges"]:
        if e["from"] not in pos or e["to"] not in pos:
            continue
        if e["type"] == "part_of" and act_of.get(e["from"]) == e["to"]:
            continue
        (ax, ay), (bx, by) = pos[e["from"]], pos[e["to"]]
        if abs(bx - ax) >= abs(by - ay):
            fs, ts = ("right", "left") if bx >= ax else ("left", "right")
        else:
            fs, ts = ("bottom", "top") if by >= ay else ("top", "bottom")
        edge = {"id": _cid(f"e:{e['from']}|{e['type']}|{e['to']}|{e.get('id', '')}"),
                "fromNode": _cid("n:" + e["from"]), "fromSide": fs, "toNode": _cid("n:" + e["to"]), "toSide": ts,
                "toEnd": "arrow", "label": R.get(e["type"], e["type"])}
        if e["type"] in EDGE_COLOURS:
            edge["color"] = EDGE_COLOURS[e["type"]]
        cedges.append(edge)
    cnodes.sort(key=lambda n: (0 if n["type"] == "group" else 1, n["y"], n["x"], n["id"]))
    cedges.sort(key=lambda e: e["id"])
    canvas = {"nodes": cnodes, "edges": cedges}
    if with_layout:
        return canvas, {"nodes": {k: list(v) for k, v in sorted(pos.items())}, "groups": groups}
    return canvas
