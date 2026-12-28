"""The players' view: what one seat (or the whole table) knows, from a Tabula fold.

    {"format": "ofm-adventure-players/1", "adventure": {id, title, credits}, "lang", "seat",
     "through": <seq>, "nodes": [{id, kind, name, text, data, sheet?, state}], "edges": [{from, type, to}]}

Only players-visible nodes that are open or that the fold says the table (or this seat) has
seen, been given, or resolved; no GM field, no GM-only edge, no play snapshot, and a node's sheet
only when it says ``visibility: players`` (a pregen's, by default; never an NPC's GM sheet). It is what AOTM's
player screen, player-central's endpoints, or a VTT's player journal show.
"""

from __future__ import annotations

from .. import model as M
from .common import audience_view, play_order, tx

FORMAT = "ofm-adventure-players/1"


def players_view(doc: dict, *, fold: dict | None = None, seat: str | None = None, lang: str | None = None,
                 pc: str | None = None) -> dict:
    view = audience_view(doc, "players", fold=fold, seat=seat, pc=pc)
    lang = lang or doc["adventure"]["languages"][0]
    adv = doc["adventure"]
    nodes = []
    for n in play_order(view):
        out = {"id": n["id"], "ref": M.ref(adv["id"], n["id"]), "kind": n["kind"], "name": tx(n["name"], lang)}
        if n.get("text"):
            out["text"] = tx(n["text"], lang)
        if n.get("data"):
            out["data"] = {k: (tx(v, lang) if isinstance(v, dict) else v) for k, v in n["data"].items()}
        if n.get("sheet"):   # audience_view kept it: a sheet the players may have (a pregen's, usually)
            out["sheet"] = n["sheet"]
        out["state"] = n.get("state", "open" if n.get("disclosure") == "open" else "seen")
        nodes.append(out)
    return {"format": FORMAT, "adventure": {"id": adv["id"], "title": tx(adv["title"], lang),
                                            "credits": [c["text"] for c in adv.get("credits") or []]},
            "lang": lang, "seat": seat, "through": (fold or {}).get("through"),
            "nodes": nodes, "edges": [{"from": e["from"], "type": e["type"], "to": e["to"]} for e in view["edges"]]}
