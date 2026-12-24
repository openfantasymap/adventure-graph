"""The Crooked Milestone: the conversion, and that only its CC BY content is in the graph."""

import json
from collections import Counter

import pytest

from adventure_graph import api, interchange as I
from adventure_graph.importers.openizakaya import convert
from helpers import MILESTONE, MODULE, read

DOC = read(MILESTONE / "adventure.json")


def test_the_converted_adventure():
    kinds = Counter(n["kind"] for n in DOC["nodes"])
    assert kinds["act"] == 4 and kinds["clue"] == 31 and kinds["hook"] == 7 and kinds["lever"] == 8
    assert kinds["check"] == 10 and kinds["statblock"] == 2
    assert DOC["adventure"]["tier"] == "public" and DOC["adventure"]["licence"] == "CC-BY-4.0"
    assert any("Marco Montanari" in c["text"] for c in DOC["adventure"]["credits"])
    assert any("System Reference Document 5.2.1" in c["text"] for c in DOC["adventure"]["credits"])
    rumour = next(n for n in DOC["nodes"] if n["id"] == "c_beast")
    assert rumour["visibility"] == "players" and rumour["gm"]["truth"] == "false"
    assert rumour["text"]["it"].startswith("Si parla di una bestia")


def test_only_this_module_and_the_overlay_went_in():
    for n in DOC["nodes"]:
        origin = (n.get("provenance") or {}).get("origin", "")
        assert origin.startswith("openizakaya:crooked-milestone/") or origin == "overlay.json", n["id"]
        assert (n.get("provenance") or {}).get("source") in ("crooked-milestone", "srd-5.2.1"), n["id"]
    text = json.dumps(DOC, ensure_ascii=False).lower()
    assert "izakaya di mezzanotte" not in text and "izakaya-di-mezzanotte" not in text


def test_rules_are_namespaced_and_gm_only():
    for n in DOC["nodes"]:
        if n["kind"] in ("check", "statblock"):
            assert n["system"] == "srd-5.2.1" and n["visibility"] == "gm"


def test_tabula_ids_are_the_modules_own():
    """A tavern's notebook cites note ids; the graph's clue ids are those ids."""
    notes = {n["id"] for n in DOC["nodes"] if n["kind"] == "clue"}
    assert {"k_lease", "o_ninth_pier", "s_hut"} <= notes


@pytest.mark.skipif(not MODULE.exists(), reason="the OpenIzakaya module is not on this machine")
def test_conversion_is_reproducible():
    doc, side = convert(MODULE, read(MILESTONE / "overlay.json"))
    a = api.load_document(doc)
    a.check()
    assert I.dumps(a.document()) == (MILESTONE / "adventure.json").read_text(encoding="utf-8")
    for rel, text in side.items():
        assert (MILESTONE / rel).read_text(encoding="utf-8") == text
