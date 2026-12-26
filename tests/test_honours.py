"""Honours (revision 1.1): the kind, its icons, the templates' and The Crooked Milestone's honours."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from adventure_graph import api, honour_icons, templates
from adventure_graph import interchange as I
from adventure_graph import model as M

ROOT = Path(__file__).resolve().parent.parent


def doc_with(node):
    return {"format": M.FORMAT, "revision": "1.1",
            "adventure": {"id": "h", "title": {"en": "H"}, "version": "1", "languages": ["en"], "tier": "public",
                          "licence": "CC0-1.0"},
            "nodes": [node], "edges": []}


def test_an_honour_validates_and_round_trips():
    n = {"id": "honour-x", "kind": "honour", "name": {"en": "Brave"}, "visibility": "players", "disclosure": "revealed",
         "data": {"criteria": {"en": "Was brave."}, "icon": "star"}}
    d = doc_with(n)
    M.validate_document(d)
    assert M.label_of("honour") == "Honour"
    a = api.load_document(d)
    out = a.export()
    assert [x for x in out["nodes"] if x["id"] == "honour-x"][0]["data"]["icon"] == "star"


def test_an_icon_outside_the_set_is_refused():
    n = {"id": "honour-x", "kind": "honour", "name": {"en": "Brave"}, "data": {"icon": "dragon"}}
    with pytest.raises(M.ModelError) as e:
        M.validate_document(doc_with(n))
    assert "data.icon" in str(e.value)


def test_the_icons_are_svg_and_the_committed_files_match():
    assert len(honour_icons.keys()) == 12 and honour_icons.DEFAULT in honour_icons.ICONS
    for k in honour_icons.keys():
        svg = honour_icons.svg(k)
        root = ET.fromstring(svg)
        assert root.tag.endswith("svg") and root.get("viewBox") == "0 0 64 64"
        assert (ROOT / "web/icons/honours" / f"{k}.svg").read_text(encoding="utf-8") == svg
        assert set(honour_icons.names(k)) == {"en", "it"}
    assert sorted(p.stem for p in (ROOT / "web/icons/honours").glob("*.svg")) == sorted(honour_icons.keys())


@pytest.mark.parametrize("tid", templates.ids())
def test_every_template_suggests_one_honour(tid):
    doc = templates.load(tid)
    hs = [n for n in doc["nodes"] if n["kind"] == "honour"]
    assert len(hs) == 1
    h = hs[0]
    assert h["visibility"] == "players" and h["disclosure"] == "revealed"
    assert h["data"]["icon"] in honour_icons.ICONS
    assert set(h["data"]["criteria"]) == {"en", "it"}
    assert "placeholder" not in h.get("tags", [])


def test_the_crooked_milestone_has_its_two_honours():
    doc = I.read_json(ROOT / "adventures/crooked-milestone/adventure.json")
    hs = {n["id"]: n for n in doc["nodes"] if n["kind"] == "honour"}
    assert set(hs) == {"honour-low-road", "honour-bedside"}
    assert hs["honour-low-road"]["name"]["en"] == "Walked the Low Road"
    assert hs["honour-bedside"]["data"]["icon"] == "candle"
    assert hs["honour-bedside"]["provenance"]["origin"] == "overlay.json"
    # Not shown to the players until given: the example evening never cites them.
    view = json.loads((ROOT / "adventures/crooked-milestone/renders/players-view-s1-en.json").read_text(encoding="utf-8"))
    assert "honour-low-road" not in json.dumps(view)
