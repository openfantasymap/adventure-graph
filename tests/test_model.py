import json

import jsonschema
import pytest

from adventure_graph import model as M
from helpers import FIX, MILESTONE, ROOT, clean, node, read

SCHEMA = json.loads((ROOT / "schemas" / "adventure-graph-1.schema.json").read_text())


def test_flatten_round_trip_keeps_every_part():
    n = {"id": "oduya", "kind": "npc", "name": {"en": "Oduya Fenn", "it": "Oduya Fenn"}, "text": {"en": "a guard"},
         "visibility": "pcs", "visible_to": ["pc-a"], "disclosure": "open", "tags": ["regular"],
         "layout": {"x": 0.8008281904610115, "y": 6.0}, "data": {"seat": 1, "seats": [1, 2], "role": {"en": "r", "it": "r"},
                                                                   "offstage": False},
         "gm": {"wants": {"en": "to know"}, "truth": "half"}, "play": {"status": "active"},
         "provenance": {"origin": "x.json#/a", "source": "s", "page": 12, "pageLabel": "10"}}
    labels, props = M.flatten_node(n)
    assert labels == ["Node", "NPC"]
    assert props["d_role_it"] == "r" and props["gm_wants_en"] == "to know" and props["prov_page"] == 12
    assert M.unflatten_node(props) == M.normalise_node(n)


def test_edges_round_trip():
    e = {"id": "e-1", "from": "a", "type": "leads_to", "to": "b", "visibility": "players",
         "data": {"flow": "branch", "ask": {"en": "Ask her"}}, "gm": {"precondition": "after the storm"}}
    rtype, props = M.flatten_edge(e)
    assert rtype == "LEADS_TO"
    assert M.unflatten_edge("a", rtype, "b", props) == M.normalise_edge(e)


@pytest.mark.parametrize("bad, why", [
    ({"id": "Bad Id", "kind": "npc", "name": {"en": "x"}}, "id must be"),
    ({"id": "x", "kind": "npc", "name": "x"}, "name must be localised"),
    ({"id": "x", "kind": "npc", "name": {"en": "x"}, "data": {"my_key": 1}}, "no underscores"),
    ({"id": "x", "kind": "npc", "name": {"en": "x"}, "data": {"deep": {"a": {"b": 1}}}}, "values are text"),
    ({"id": "x", "kind": "check", "name": {"en": "x"}}, "set system"),
    ({"id": "x", "kind": "npc", "name": {"en": "x"}, "visibility": "pcs"}, "needs visible_to"),
    ({"id": "x", "kind": "npc", "name": {"en": "x"}, "visibility": "everyone"}, "visibility is one of"),
])
def test_validation_names_the_problem(bad, why):
    problems = []
    M.validate_node(bad, problems)
    assert any(why in p for p in problems), problems


def test_document_validation_refuses_dangling_edges_and_twins():
    d = clean()
    d["edges"].append({"from": "start", "type": "leads_to", "to": "nowhere"})
    d["nodes"].append(node("host", "npc"))
    with pytest.raises(M.ModelError) as e:
        M.validate_document(d)
    text = " ".join(e.value.problems)
    assert "'nowhere' is not a node" in text and "appears twice" in text


def test_refs():
    assert M.ref("crooked-milestone", "k_lease") == "adv:crooked-milestone/k_lease"
    assert M.parse_ref("adv:crooked-milestone@1/k_lease") == {"adventure": "crooked-milestone", "version": "1", "node": "k_lease"}
    assert M.parse_ref("crooked-milestone/k_lease") is None


@pytest.mark.parametrize("path", [MILESTONE / "adventure.json", FIX / "commercial-adventure.json"])
def test_documents_follow_the_json_schema(path):
    doc = read(path)
    doc.pop("_about", None)
    jsonschema.Draft202012Validator(SCHEMA).validate(doc)
    M.validate_document(doc)


def test_schema_refuses_what_the_model_refuses():
    v = jsonschema.Draft202012Validator(SCHEMA)
    d = clean()
    d["nodes"][0]["visibility"] = "everyone"
    assert not v.is_valid(d)
    d = clean()
    d["adventure"]["sources"] = [{"id": "x", "platform": "itchio", "licence": "commercial"}]  # no productId
    assert not v.is_valid(d)
