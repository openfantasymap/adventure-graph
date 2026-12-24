"""Small hand-made adventures for the tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).with_name("fixtures")
MILESTONE = ROOT / "adventures" / "crooked-milestone"
MODULE = Path("/srv/games/openizakaya/modules/milestone")


def L(en: str, it: str | None = None) -> dict:
    return {"en": en, **({"it": it} if it else {})}


def node(id_, kind, name=None, vis="players", disc=None, **kw):
    n = {"id": id_, "kind": kind, "name": L(name or id_), "visibility": vis, **kw}
    if disc:
        n["disclosure"] = disc
    return n


def edge(a, t, b, vis="players", **kw):
    return {"from": a, "type": t, "to": b, "visibility": vis, **kw}


def clean() -> dict:
    """A small adventure every check passes: a start scene, a secret with three clues, a handout."""
    return {
        "format": "ofm-adventure/1",
        "adventure": {"id": "toy", "title": L("Toy"), "languages": ["en"], "tier": "public", "licence": "CC0-1.0"},
        "nodes": [
            node("start", "scene", "Arrival", data={"start": True}, text=L("The party arrives.")),
            node("cellar", "scene", "The cellar"),
            node("host", "npc", "The host", disc="open"),
            node("c1", "clue", "Mud", gm={"truth": "true"}),
            node("c2", "clue", "A key"),
            node("c3", "clue", "A whisper", gm={"truth": "false", "behind": L("Nobody whispered; it was the wind in the flue.")}),
            node("sec", "secret", "The cellar hides a door", text=L("There is a door behind the barrels.")),
            node("map-note", "handout", "A scrawled map", disc="open"),
            node("bg", "secret", "The host's real name", vis="gm", text=L("The host is the old baron's son, hiding from his creditors.")),
        ],
        "edges": [
            edge("start", "leads_to", "cellar"), edge("start", "reveals", "c1"), edge("start", "reveals", "c2"),
            edge("cellar", "reveals", "c3"), edge("host", "appears_in", "start"),
            edge("c1", "points_to", "sec", "gm"), edge("c2", "points_to", "sec", "gm"), edge("c3", "points_to", "sec", "gm"),
            edge("start", "hands_out", "map-note", data={"to": "table"}), edge("host", "hides", "bg", "gm"),
        ],
    }


def variant(**changes) -> dict:
    d = copy.deepcopy(clean())
    for k, v in changes.items():
        d[k] = v(d[k]) if callable(v) else v
    return d


def read(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))
