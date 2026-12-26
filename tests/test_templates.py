"""The templates: valid, clean under every check, bilingual, open content, and copied into an adventure."""

import json

import pytest

from adventure_graph import api, templates
from adventure_graph import model as M
from adventure_graph.access import assert_public


@pytest.mark.parametrize("tid", templates.ids())
def test_every_template_is_valid_open_and_clean(tid):
    doc = templates.load(tid)
    M.validate_document(doc)
    assert_public(doc)  # open content only: nothing commercial, tier public
    assert doc["adventure"]["licence"] == "CC0-1.0"
    assert doc["adventure"]["languages"] == ["en", "it"]
    a = api.load_document(doc)
    report = a.check()
    assert report["issues"] == 0, report["issues_list"]
    for n in doc["nodes"]:
        assert set(n["name"]) == {"en", "it"}, n["id"]
        if n.get("text"):
            assert set(n["text"]) == {"en", "it"}, n["id"]


def test_the_list_names_all_four():
    got = {t["id"]: t for t in templates.list_templates()}
    assert set(got) == {"mystery", "heist", "tavern-evening", "dungeon-delve"}
    assert got["mystery"]["title"] == {"en": "Mystery", "it": "Mistero"}


def test_the_mystery_has_three_secrets_of_three_clues_over_three_scenes_and_two_npcs():
    doc = templates.load("mystery")
    kinds = {}
    for n in doc["nodes"]:
        kinds.setdefault(n["kind"], []).append(n["id"])
    assert len(kinds["secret"]) == 3 and len(kinds["clue"]) == 9
    assert len(kinds["scene"]) == 3 and len(kinds["npc"]) == 2
    to = {}
    for e in doc["edges"]:
        if e["type"] == "points_to":
            to.setdefault(e["to"], set()).add(e["from"])
    assert all(len(v) == 3 for v in to.values()) and set(to) == set(kinds["secret"])
    sources = {e["from"] for e in doc["edges"] if e["type"] == "reveals"}
    assert sources == set(kinds["scene"]) | set(kinds["npc"])
    # removing one clue breaks the three clue rule: the checks are live on the template
    a = api.load_document(doc)
    with pytest.raises(api.Rejected):
        a.propose([{"op": "remove_node", "id": "clue-a1"}])


def test_the_dungeon_locks_are_requires_edges_and_the_tavern_rumours_are_clues():
    d = templates.load("dungeon-delve")
    req = {(e["from"], e["to"]) for e in d["edges"] if e["type"] == "requires"}
    assert req == {("open-shrine", "key-iron"), ("open-vault", "key-word")}
    assert sum(n["kind"] == "location" for n in d["nodes"]) == 6
    t = templates.load("tavern-evening")
    rumours = [n for n in t["nodes"] if "rumour" in n.get("tags", [])]
    assert {n["kind"] for n in rumours} == {"clue"} and {n["gm"]["truth"] for n in rumours} == {"true", "half", "false"}
    assert any(n["kind"] == "act" for n in t["nodes"])


def test_instantiate_makes_a_private_adventure_of_ones_own(tmp_path):
    doc = templates.instantiate("heist", adventure_id="the-glass-job", owner="u-42", title="Il colpo di vetro", lang="it")
    a = doc["adventure"]
    assert a["id"] == "the-glass-job" and a["tier"] == "private" and a["owner"] == "u-42"
    assert a["languages"] == ["it", "en"] and a["title"]["it"] == "Il colpo di vetro"
    assert a["origin"] == {"template": "heist", "version": "1"} and "x-template" not in a
    adv = api.load_document(doc, caller=api.Caller.of("u-42"), path=tmp_path / "glass.rl")
    assert adv.check()["issues"] == 0
    adv.close()
    with pytest.raises(api.AccessDenied):
        api.open_adventure(tmp_path / "glass.rl")  # private: only its owner
    # the template itself is untouched
    assert templates.load("heist")["adventure"]["id"] == "template-heist"
    assert json.loads(json.dumps(doc)) == doc
