"""What every renderer shares: the audience filter, localised text, and the order of things."""

from __future__ import annotations

import re
from typing import Any

from .. import model as M
from ..tabula import known_to

KIND_ORDER = ["act", "scene", "location", "npc", "faction", "clue", "secret", "hook", "lever", "item", "handout",
              "map", "pregen", "clock", "tracker", "asset", "honour", "ruleset", "check", "statblock"]
KIND_TITLE = {
    "en": {"act": "Acts", "scene": "Scenes", "location": "Locations", "npc": "NPCs", "faction": "Factions",
           "clue": "Clues", "secret": "Secrets", "hook": "Hooks", "lever": "Levers", "item": "Items",
           "handout": "Handouts", "map": "Maps", "pregen": "Pregenerated characters", "clock": "Clocks",
           "tracker": "Trackers", "asset": "Files", "honour": "Honours", "ruleset": "Rules", "check": "Checks",
           "statblock": "Statblocks"},
    "it": {"act": "Atti", "scene": "Scene", "location": "Luoghi", "npc": "PNG", "faction": "Fazioni",
           "clue": "Indizi", "secret": "Segreti", "hook": "Agganci", "lever": "Leve", "item": "Oggetti",
           "handout": "Consegne", "map": "Mappe", "pregen": "Personaggi pregenerati", "clock": "Orologi",
           "tracker": "Tracce", "asset": "File", "honour": "Onorificenze", "ruleset": "Regole", "check": "Prove",
           "statblock": "Statistiche"},
}
REL_WORDS = {
    "en": {"leads_to": "leads to", "reveals": "reveals", "points_to": "points to", "knows": "knows", "hides": "hides",
           "is_in": "is in", "appears_in": "appears in", "part_of": "part of", "member_of": "member of",
           "offers": "offers", "has": "has", "given_to": "given to", "hands_out": "hands out",
           "requires": "requires", "depicts": "depicts", "uses_stats": "uses stats", "at": "at",
           "in_rules": "in rules", "attached_to": "attached to", "relates_to": "relates to"},
    "it": {"leads_to": "porta a", "reveals": "rivela", "points_to": "indica", "knows": "conosce", "hides": "nasconde",
           "is_in": "è in", "appears_in": "appare in", "part_of": "parte di", "member_of": "membro di",
           "offers": "offre", "has": "ha", "given_to": "dato a", "hands_out": "consegna",
           "requires": "richiede", "depicts": "raffigura", "uses_stats": "usa le statistiche", "at": "in",
           "in_rules": "nelle regole", "attached_to": "legato a", "relates_to": "in relazione con"},
}
UI = {
    "en": {"gm": "GM only", "gmNotes": "For the GM", "links": "Links", "linkedFrom": "Linked from", "data": "Details",
           "play": "Play state (snapshot)", "credits": "Credits", "source": "Source", "players": "For the players",
           "truth": "truth", "index": "Index"},
    "it": {"gm": "Solo per il master", "gmNotes": "Per il master", "links": "Collegamenti", "linkedFrom": "Collegato da",
           "data": "Dettagli", "play": "Stato al tavolo (istantanea)", "credits": "Crediti", "source": "Fonte",
           "players": "Per i giocatori", "truth": "verità", "index": "Indice"},
}


def words(table: dict, lang: str) -> dict:
    return table.get(lang) or table["en"]


def tx(v: Any, lang: str, fallback: str = "") -> str:
    if isinstance(v, dict):
        return v.get(lang) or v.get("en") or next(iter(v.values()), fallback)
    return fallback if v is None else str(v)


def kind_rank(kind: str) -> int:
    return KIND_ORDER.index(kind) if kind in KIND_ORDER else len(KIND_ORDER)


def play_order(doc: dict) -> list[dict]:
    """Nodes in reading order: by kind, acts by data.n, scenes by act then beat, the rest by name."""
    nodes = doc["nodes"]
    act_n = {n["id"]: (n.get("data") or {}).get("n", 99) for n in nodes if n["kind"] == "act"}
    first_act: dict[str, int] = {}
    for e in doc["edges"]:
        if e["type"] == "part_of" and e["to"] in act_n:
            first_act[e["from"]] = min(first_act.get(e["from"], 99), act_n[e["to"]])

    def key(n: dict):
        d = n.get("data") or {}
        if n["kind"] == "act":
            return (kind_rank("act"), d.get("n", 99), n["id"])
        if n["kind"] == "scene":
            return (kind_rank("scene"), first_act.get(n["id"], 99), 0 if d.get("opening") else 1,
                    1 if d.get("ending") else 0, d.get("beat", 0), n["id"])
        return (kind_rank(n["kind"]), tx(n.get("name"), "en").lower(), n["id"])
    return sorted(nodes, key=key)


LINK_RE = M.WIKILINK_RE


def strip_links(text: str, keep: set[str]) -> str:
    """Remove ``[[id]]`` links to nodes the audience may not see (keeping the shown words)."""
    def sub(m: re.Match) -> str:
        target, shown = m.group(1).strip(), m.group(2)
        if target in keep or target.startswith("adv:"):
            return m.group(0)
        return shown or "…"
    return LINK_RE.sub(sub, text or "")


def audience_view(doc: dict, audience: str = "gm", *, fold: dict | None = None, seat: str | None = None,
                  pc: str | None = None) -> dict:
    """The document as an audience may see it.

    ``gm``: everything. ``players``: nodes visible to players (or, for ``pcs``, to ``pc``) that are
    either open or known through the Tabula ``fold`` (for the table, or for ``seat``); without a
    fold, open nodes only. GM-only fields, play snapshots, GM-only sheets, GM-only edges and edges
    to hidden nodes are dropped, and ``[[links]]`` to hidden nodes become plain words.
    """
    if audience == "gm":
        return doc
    known = known_to(fold, seat)
    keep: list[dict] = []
    for n in doc["nodes"]:
        vis = n.get("visibility", "gm")
        if vis == "gm" or (vis == "pcs" and (not pc or pc not in (n.get("visible_to") or []))):
            continue
        if n.get("disclosure", "revealed") != "open" and n["id"] not in known:
            continue
        keep.append(n)
    ids = {n["id"] for n in keep}

    def clean(v: Any) -> Any:
        if isinstance(v, str):
            return strip_links(v, ids)
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items()}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v

    nodes = []
    for n in keep:
        out = {k: clean(v) for k, v in n.items() if k not in ("gm", "play", "visible_to", "sheet")}
        sheet = M.players_sheet(n)   # a GM-only sheet never leaves the GM's view (MODEL.md §2.4)
        if sheet:
            out["sheet"] = sheet
        if out.get("data"):
            out["data"] = {k: v for k, v in out["data"].items()
                           if not (k.endswith("Ref") or k.endswith("Refs"))
                           or all(x in ids for x in (v if isinstance(v, list) else [v]))}
        if n.get("provenance"):
            out["provenance"] = {k: v for k, v in n["provenance"].items() if k != "origin"}
        if known.get(n["id"]):
            out["state"] = known[n["id"]]
        nodes.append(out)
    edges = [{k: clean(v) for k, v in e.items() if k not in ("gm", "play")} for e in doc["edges"]
             if e.get("visibility", "gm") == "players" and e["from"] in ids and e["to"] in ids]
    adv = {k: v for k, v in doc["adventure"].items() if k not in ("owner",)}
    return {**{k: v for k, v in doc.items() if k not in ("issues", "edits")}, "adventure": adv, "nodes": nodes,
            "edges": edges}


def by_id(doc: dict) -> dict[str, dict]:
    return {n["id"]: n for n in doc["nodes"]}


def credits_lines(doc: dict) -> list[str]:
    return [c["text"] for c in doc["adventure"].get("credits") or []]
