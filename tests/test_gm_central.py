import copy

import pytest

from adventure_graph import api
from adventure_graph.importers.gm_central import convert, export_gm_central
from helpers import FIX, read

GRAPH = read(FIX / "gm-central-graph.json")
GRAPH.pop("_about")


def test_import_then_export_is_lossless():
    doc, _ = convert(GRAPH, adventure={"id": "bridge", "title": {"en": "The bridge"}, "owner": "u-gm"})
    adv = api.load_document(doc, caller=api.Caller.of("u-gm"))
    assert export_gm_central(adv.document()) == GRAPH
    assert adv.render("gm-central") == GRAPH


def test_what_it_becomes():
    doc, entries = convert(GRAPH, adventure={"id": "bridge", "title": {"en": "The bridge"}, "owner": "u-gm"}, tabula=True)
    byid = {n["id"]: n for n in doc["nodes"]}
    kinds = sorted({n["kind"] for n in doc["nodes"]})
    assert kinds == ["act", "asset", "clock", "handout", "location", "map", "npc", "scene", "tracker"]
    smuggler = byid["b1b1b1b1-2222-4c1e-9d3b-000000000002"]           # attached to two scenes: one node
    assert smuggler["data"]["disposition"] == "hostile" and smuggler["gm"]["notes"] == "Has a boat."
    clock = byid["c0c0c0c0-3333-4c1e-9d3b-000000000001"]
    assert clock["data"]["totalSegments"] == 6 and clock["play"]["filledSegments"] == 2   # live value: a snapshot
    assert all(n["visibility"] == "gm" for n in doc["nodes"])
    assert doc["adventure"]["tier"] == "private"
    states = {e["body"]["refs"][0].split("/")[-1]: e["body"]["state"] for e in entries}
    assert states == {"6f1c0b52-0b7e-4a39-9a51-1f9a7c3e0a01": "resolved", "6f1c0b52-0b7e-4a39-9a51-1f9a7c3e0a02": "seen"}
    issues = {i["kind"] for i in api.load_document(doc, caller=api.Caller.of("u-gm")).check()["issues_list"]}
    assert "unreachable_scene" in issues      # the optional cellar: no edge leads to it


def test_the_raw_openapi_example_is_refused_not_merged():
    """gm-central's OpenAPI example gives every node the id 'id': importing it would merge them."""
    raw = copy.deepcopy(GRAPH)
    for n in raw["nodes"][:2]:
        n["id"] = "id"
    with pytest.raises(ValueError, match="appears twice"):
        convert(raw)
