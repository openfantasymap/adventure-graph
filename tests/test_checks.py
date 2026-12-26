"""Every check, with a fixture that triggers it and the clean fixture that does not."""

import pytest

from adventure_graph import api
from helpers import clean, edge, node, variant


def kinds(doc) -> dict:
    out = {}
    for i in api.load_document(doc).check()["issues_list"]:
        out.setdefault(i["kind"], []).append(i)
    return out


def test_the_clean_adventure_passes():
    assert kinds(clean()) == {}


def drop_edge(a, t, b):
    return lambda es: [e for e in es if (e["from"], e["type"], e["to"]) != (a, t, b)]


def test_three_clue_rule():
    k = kinds(variant(edges=drop_edge("c3", "points_to", "sec")))
    assert [i["nodes"][0] for i in k["three_clue_rule"]] == ["sec"]
    assert "2 clues" in k["three_clue_rule"][0]["detail"]


def test_three_clue_rule_counts_rules_checks_apart():
    d = clean()
    d["edges"] = drop_edge("c3", "points_to", "sec")(d["edges"])
    d["nodes"] += [node("srd", "ruleset", system="srd-5.2.1", disc="open"),
                   node("chk", "check", vis="gm", system="srd-5.2.1")]
    d["edges"] += [edge("chk", "points_to", "sec", "gm"), edge("chk", "at", "cellar", "gm"), edge("chk", "in_rules", "srd", "gm")]
    k = kinds(d)
    assert "three_clue_rule" not in k
    assert "only 2 without the optional rules" in k["three_clue_rule_rules"][0]["detail"]


def test_gm_only_secrets_are_background_not_puzzles():
    assert "three_clue_rule" not in kinds(clean())  # 'bg' is GM-only and has no clue: fine


def test_unreachable_scene():
    d = clean()
    d["nodes"].append(node("island", "scene", "An island"))
    d["nodes"].append(node("after", "scene", "After the island"))
    d["edges"].append(edge("island", "leads_to", "after"))
    k = kinds(d)
    assert sorted(i["nodes"][0] for i in k["unreachable_scene"]) == ["after", "island"]


def test_reachability_runs_through_clues_and_acts():
    d = clean()
    d["nodes"] += [node("act2", "act", "Act two"), node("hall", "scene", "The hall"), node("vault", "scene", "The vault")]
    d["edges"] += [edge("cellar", "leads_to", "act2"), edge("hall", "part_of", "act2"),
                   edge("c3", "leads_to", "vault"), edge("vault", "part_of", "act2"), edge("hall", "leads_to", "vault")]
    assert "unreachable_scene" not in kinds(d)


def test_no_start():
    d = clean()
    d["nodes"][0]["data"] = {}
    assert "no_start" in kinds(d)


def test_npc_nowhere_and_offstage():
    d = clean()
    d["nodes"] += [node("ghost", "npc", "A ghost"), node("baron", "npc", "The old baron", data={"offstage": True})]
    d["edges"].append(edge("baron", "knows", "sec", "gm"))
    k = kinds(d)
    assert [i["nodes"] for i in k["npc_nowhere"]] == [["ghost"]]
    assert "reached only through sec" in k["npc_offstage"][0]["detail"]


def test_handout_no_recipient():
    k = kinds(variant(edges=drop_edge("start", "hands_out", "map-note")))
    assert k["handout_no_recipient"][0]["nodes"] == ["map-note"]


def test_handout_given_to_a_pregen_has_a_recipient():
    d = variant(edges=drop_edge("start", "hands_out", "map-note"))
    d["nodes"].append(node("pc-a", "pregen", "Ada"))
    d["edges"].append(edge("map-note", "given_to", "pc-a"))
    assert "handout_no_recipient" not in kinds(d)


def test_clue_no_target():
    d = clean()
    d["nodes"].append(node("c4", "clue", "A red herring"))
    d["edges"].append(edge("cellar", "reveals", "c4"))
    assert kinds(d)["clue_no_target"][0]["nodes"] == ["c4"]


def test_requirement_unrevealable():
    d = clean()
    d["nodes"].append(node("c5", "clue", "A clue nobody gives"))
    d["edges"] += [edge("cellar", "requires", "c5"), edge("c5", "points_to", "sec", "gm")]
    assert kinds(d)["requirement_unrevealable"][0]["nodes"] == ["cellar", "c5"]


@pytest.mark.parametrize("where", ["text", "data", "visible_to"])
def test_dangling_ref(where):
    d = clean()
    if where == "text":
        d["nodes"][1]["text"] = {"en": "Behind [[no-such-node|the barrels]]."}
    elif where == "data":
        d["nodes"][1]["data"] = {"nextRef": "no-such-node"}
    else:
        d["nodes"].append(node("diary", "handout", "A diary", vis="pcs", visible_to=["no-such-pc"]))
        d["edges"].append(edge("start", "hands_out", "diary"))
    assert kinds(d)["dangling_ref"][0]["detail"].count("no-such") == 1


def test_gm_leak_by_edge():
    d = clean()
    d["edges"].append(edge("host", "knows", "bg", "players"))
    leak = kinds(d)["gm_leak"][0]
    assert leak["severity"] == "error" and "bg is GM-only" in leak["detail"]


def test_gm_leak_by_link_in_players_text():
    d = clean()
    d["nodes"][0]["text"] = {"en": "The host greets you ([[bg|his name]])."}
    assert "links [[bg]]" in kinds(d)["gm_leak"][0]["detail"]


def test_gm_leak_by_copied_text():
    d = clean()
    d["nodes"][7]["text"] = {"en": "The map says: The host is the old baron's son, hiding from his creditors."}
    assert "repeats GM-only text of bg" in kinds(d)["gm_leak"][0]["detail"]


def test_gm_leak_of_a_nodes_own_gm_note():
    d = clean()
    d["nodes"][5]["text"] = {"en": "Nobody whispered; it was the wind in the flue."}
    assert "repeats GM-only text of c3" in kinds(d)["gm_leak"][0]["detail"]


def test_missing_translation():
    d = clean()
    d["adventure"]["languages"] = ["en", "it"]
    d["nodes"][0]["name"] = {"en": "Arrival", "it": "Arrivo"}
    k = kinds(d)
    assert "missing_translation" in k and all(i["severity"] == "info" for i in k["missing_translation"])


def test_commercial_dataset_public_only_when_a_dataset_is_named():
    def issues(src):
        d = clean()
        d["adventure"]["sources"] = [{"id": "buy", "platform": "drivethrurpg", "productId": "drivethrurpg:1",
                                      "licence": "commercial", **src}]
        d["adventure"].update(tier="entitled", owner="u")
        return {i["kind"] for i in api.load_document(d, caller=api.Caller.of("u", ["drivethrurpg:1"])).check()["issues_list"]}
    assert "commercial_dataset_public" not in issues({})  # a book with no index: nothing public
    assert "commercial_dataset_public" in issues({"dataset": "github:someone/index", "datasetVisibility": "public"})
    assert "commercial_dataset_public" in issues({"dataset": "github:someone/index"})  # unknown
    assert "commercial_dataset_public" in issues({"packId": "invented-pack"})  # a pack, somewhere unknown
    assert "commercial_dataset_public" not in issues({"dataset": "github:someone/index", "packId": "invented-pack",
                                                      "datasetVisibility": "private"})


def test_commercial_in_public_and_dataset_repo():
    d = clean()
    d["adventure"]["sources"] = [{"id": "buy", "platform": "itchio", "productId": "itchio:1", "licence": "commercial",
                                  "datasetVisibility": "public"}]
    d["adventure"]["tier"] = "private"
    d["adventure"]["owner"] = "u"
    d["nodes"][1]["provenance"] = {"source": "buy"}
    k = {i["kind"] for i in api.load_document(d, caller=api.Caller.of("u", ["itchio:1"])).check()["issues_list"]}
    assert "commercial_dataset_public" in k and "commercial_in_public" not in k
    d["adventure"]["sources"][0]["datasetVisibility"] = "private"
    d["adventure"]["tier"] = "public"   # a public graph may not hold a commercial source at all...
    from adventure_graph.model import ModelError
    with pytest.raises(ModelError):
        api.load_document(d)
    d["adventure"]["sources"][0]["licence"] = "open"          # ...nor text marked commercial
    d["nodes"][1]["provenance"] = {"licence": "commercial"}
    k = {i["kind"] for i in api.load_document(d).check()["issues_list"]}
    assert "commercial_in_public" in k
