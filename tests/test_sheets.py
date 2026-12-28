"""Character sheets on NPC and pregen nodes (revision 1.3, MODEL.md §2.4): the shape and its
bounds, the round trip, edits, the two notes, the Foundry actors, and the rule that matters most:
a GM-only sheet never leaves the GM's view. Everything here is invented."""

import copy
import json

import jsonschema
import pytest

from adventure_graph import api, interchange as I, model as M
from adventure_graph.access import Caller
from adventure_graph.render.foundry import sheet_resources
from helpers import FIX, ROOT, clean, edge, node, read

MIRA = Caller.of(user="mira")
SECRET = "Keeps a second ledger sewn into her coat lining."
CUTLASS = "Boarding cutlass with a notched guard"


def quay() -> dict:
    return read(FIX / "sheets-adventure.json")


def sheet(**kw) -> dict:
    return {"template": "essential", "data": {"name": "X", "system": {"tracks": {}}}, **kw}


def with_sheet(s, kind="npc", target="host") -> dict:
    d = clean()
    if kind == "pregen":
        d["nodes"].append(node("pc", "pregen", "A pregen", disc="open", sheet=s))
    else:
        next(n for n in d["nodes"] if n["id"] == target)["sheet"] = s
    return d


def problems(d) -> str:
    with pytest.raises(M.ModelError) as e:
        M.validate_document(d)
    return " | ".join(e.value.problems)


# ---------------------------------------------------------------- the model --

def test_only_an_npc_or_a_pregen_has_a_sheet():
    M.validate_document(with_sheet(sheet()))
    M.validate_document(with_sheet(sheet(), kind="pregen"))
    assert "only an npc or a pregen has a sheet" in problems(with_sheet(sheet(), target="start"))


def test_the_shape_and_its_bounds():
    assert "sheet is an object" in problems(with_sheet("dnd5e"))
    assert "sheet.template" in problems(with_sheet({"data": {}}))
    assert "sheet.template" in problems(with_sheet(sheet(template="Not A Slug")))
    assert "sheet.data is an object" in problems(with_sheet({"template": "essential", "data": [1, 2]}))
    assert "sheet.data is an object" in problems(with_sheet({"template": "essential"}))
    assert "sheet.ruleset" in problems(with_sheet(sheet(ruleset="Not An Id")))
    assert "sheet.visibility" in problems(with_sheet(sheet(visibility="pcs")))
    assert "sheet has no field 'owner'" in problems(with_sheet(sheet(owner="mira")))
    assert "sheet.public" in problems(with_sheet(sheet(public=["hp", "hp"])))
    assert "sheet.public" in problems(with_sheet(sheet(public=[f"f{i}" for i in range(33)])))
    assert "sheet.public" in problems(with_sheet(sheet(public=["has space"])))
    M.validate_document(with_sheet(sheet(ruleset="gmc:savage-worlds", visibility="players", public=["tracks.hp", "portrait"])))


def test_a_sheet_is_bounded_in_size_and_depth_and_is_plain_json():
    big = sheet()
    big["data"]["notes"] = "x" * (M.SHEET_MAX_BYTES + 1)
    assert "a sheet holds at most 262144" in problems(with_sheet(big))
    ok = sheet()
    ok["data"]["notes"] = "x" * (M.SHEET_MAX_BYTES - 200)
    M.validate_document(with_sheet(ok))
    deep = cur = {}
    for _ in range(M.SHEET_MAX_DEPTH + 2):
        cur["d"] = {}
        cur = cur["d"]
    assert "nested at most" in problems(with_sheet({"template": "essential", "data": deep}))
    assert "plain JSON" in problems(with_sheet({"template": "essential", "data": {"x": float("nan")}}))
    assert "plain JSON" in problems(with_sheet({"template": "essential", "data": {"x": {1, 2}}}))


def test_visibility_defaults_gm_for_an_npc_players_for_a_pregen():
    d = with_sheet(sheet())
    d["nodes"].append(node("pc", "pregen", "A pregen", disc="open", sheet=sheet()))
    out = I.normalise_document(d)
    by = {n["id"]: n for n in out["nodes"]}
    assert by["host"]["sheet"]["visibility"] == "gm" and by["pc"]["sheet"]["visibility"] == "players"
    assert M.sheet_visibility(by["host"]) == "gm" and M.sheet_visibility(by["start"]) is None
    assert M.players_sheet(by["host"]) is None and M.players_sheet(by["pc"])["template"] == "essential"


def test_round_trip_and_revision():
    doc = quay()
    assert doc["revision"] == "1.3" == M.FORMAT_REVISION
    with api.load_document(doc, caller=MIRA) as a:
        out = a.document()
        assert I.dumps(out) == I.dumps(doc)                       # .json -> .rl -> .json: the same bytes
        with api.load_document(out, caller=MIRA) as b:
            assert I.dumps(b.document()) == I.dumps(doc)
        varn = a.describe("captain-varn")["node"]
        assert varn["sheet"]["data"]["system"]["attributes"]["hp"] == {"max": 27, "value": 27}
        assert varn["sheet"]["public"] == ["attributes.hp", "portrait"]
        # flat in the store, so Cypher can ask about sheets without reading them
        rows = a.query("MATCH (n:Node) WHERE n.sheet_template IS NOT NULL RETURN n.id AS id, n.sheet_template AS t, "
                       "n.sheet_visibility AS v ORDER BY id")["rows"]
        assert [(r["id"], r["t"], r["v"]) for r in rows] == [("captain-varn", "dnd5e", "gm"), ("pregen-lamplighter", "dnd5e", "players"),
                                                             ("tide-witch", "essential", "gm")]
    jsonschema.Draft202012Validator(json.loads((ROOT / "schemas" / "adventure-graph-1.schema.json").read_text())).validate(doc)


def test_a_document_without_a_sheet_is_what_it_was():
    d = clean()
    assert I.normalise_document(d)["revision"] == "1.1"
    assert "sheet" not in json.dumps(I.normalise_document(d))
    milestone = read(ROOT / "adventures" / "crooked-milestone" / "adventure.json")
    assert I.dumps(I.normalise_document(milestone)) == I.dumps(milestone)       # not a byte changes
    with api.load_document(milestone) as a:
        assert a.render("foundry")["actors"] == []
        assert not [i for i in a.check()["issues_list"] if i["kind"] in ("npc_no_sheet", "sheet_other_ruleset")]


def test_the_schema_refuses_what_the_model_refuses():
    v = jsonschema.Draft202012Validator(json.loads((ROOT / "schemas" / "adventure-graph-1.schema.json").read_text()))
    for bad in ({"data": {}}, {"template": "essential"}, {"template": "essential", "data": {}, "visibility": "pcs"},
                {"template": "essential", "data": {}, "owner": "x"}, {"template": "essential", "data": []}):
        d = I.normalise_document(clean())
        d["nodes"][0]["sheet"] = bad
        assert list(v.iter_errors(d)), bad


# ---------------------------------------------------------------- edits --

def test_a_sheet_is_given_changed_and_removed_by_checked_edits():
    with api.load_document(clean()) as a:
        s = {"ruleset": "dnd-5.2", "template": "dnd5e", "data": {"name": "The host", "system": {"attributes": {"hp": {"value": 7, "max": 9}}}}}
        r = a.propose([{"op": "update_node", "id": "host", "set": {"sheet": s}}], accept_warnings=True)
        assert r["accepted"] and a.document()["revision"] == "1.3"
        # fields merge one by one; `data` is replaced whole, never merged into the old sheet
        a.propose([{"op": "update_node", "id": "host", "set": {"sheet": {"visibility": "players", "public": ["hp"]}}}])
        got = a.describe("host")["node"]["sheet"]
        assert got["visibility"] == "players" and got["public"] == ["hp"] and got["data"]["name"] == "The host"
        a.propose([{"op": "update_node", "id": "host", "set": {"sheet": {"data": {"name": "Host", "system": {}}, "public": None}}}])
        got = a.describe("host")["node"]["sheet"]
        assert got["data"] == {"name": "Host", "system": {}} and "public" not in got and got["ruleset"] == "dnd-5.2"
        # removing it, and putting it back by reverting that edit
        e = a.propose([{"op": "update_node", "id": "host", "set": {"sheet": None}}])
        assert "sheet" not in a.describe("host")["node"]
        assert a.query("MATCH (n:Node {id: 'host'}) RETURN n.sheet_data AS d")["rows"] == [{"d": None}]
        a.revert(e["edit"])
        assert a.describe("host")["node"]["sheet"]["data"]["name"] == "Host"


def test_an_invalid_sheet_is_refused_and_nothing_is_written():
    with api.load_document(clean()) as a:
        before = I.dumps(a.document())
        for bad in ({"sheet": {"template": "essential"}}, {"sheet": {"template": "essential", "data": {"x": "y" * 300000}}},
                    {"sheet": {"template": "essential", "data": {}, "visibility": "everyone"}}):
            with pytest.raises(api.Rejected):
                a.propose([{"op": "update_node", "id": "host", "set": bad}])
        with pytest.raises(api.Rejected) as e:
            a.propose([{"op": "update_node", "id": "start", "set": {"sheet": sheet()}}])
        assert "only an npc or a pregen has a sheet" in e.value.reason
        with pytest.raises(api.Rejected):
            a.propose([{"op": "add_node", "node": node("c9", "clue", "A clue", sheet=sheet())}])
        assert I.dumps(a.document()) == before


# ---------------------------------------------------------------- checks --

def test_the_two_notes():
    with api.load_document(quay(), caller=MIRA) as a:
        issues = {i["kind"]: i for i in a.check()["issues_list"]}
        n = issues["npc_no_sheet"]
        assert n["severity"] == "info" and n["nodes"] == ["quay-goblin", "quay-brawl"]
        assert "Quay Goblin is in The brawl on the quay (a fight) and has no sheet" in n["detail"]
        o = issues["sheet_other_ruleset"]
        assert o["severity"] == "info" and o["nodes"] == ["tide-witch"] and "gmc:savage-worlds" in o["detail"] and "dnd-5.2" in o["detail"]
        # Captain Varn is in the fight too, with a sheet: no note for her
        assert all("captain-varn" not in i["nodes"] for i in a.check()["issues_list"] if i["kind"] == "npc_no_sheet")
        # being notes, they never refuse an edit, even without accept_warnings
        r = a.propose([{"op": "add_node", "node": node("mate", "npc", "The mate", vis="gm")},
                       {"op": "add_edge", "edge": edge("mate", "appears_in", "quay-brawl", "gm")}])
        assert r["accepted"] and [i["kind"] for i in r["new_issues"]] == ["npc_no_sheet"]
        # a sheet answers the note; an opposition counts like a fight; a tag marks a scene too
        r = a.propose([{"op": "update_node", "id": "mate", "set": {"sheet": sheet()}}])
        assert [i["kind"] for i in r["resolved_issues"]] == ["npc_no_sheet"]
        r = a.propose([{"op": "update_node", "id": "arrival", "set": {"tags": ["opposition"]}},
                       {"op": "update_node", "id": "tide-witch", "set": {"sheet": None}}], accept_warnings=True)
        assert any(i["kind"] == "npc_no_sheet" and "an opposition" in i["detail"] for i in r["new_issues"])
        assert any(i["kind"] == "sheet_other_ruleset" for i in r["resolved_issues"])


def test_no_ruleset_no_ruleset_note_and_a_scene_not_marked_is_no_fight():
    d = quay()
    del d["adventure"]["rulesets"]
    next(n for n in d["nodes"] if n["id"] == "quay-brawl")["data"].pop("conflict")
    d.pop("issues")
    with api.load_document(d, caller=MIRA) as a:
        assert not [i for i in a.check()["issues_list"] if i["kind"] in ("npc_no_sheet", "sheet_other_ruleset")]


# ---------------------------------------------------------------- who sees it --

def scan(blob, doc) -> list[str]:
    """GM-only strings of ``doc`` found in ``blob`` (anything JSON can hold)."""
    text = json.dumps(blob, ensure_ascii=False)
    players = set()
    for n in doc["nodes"]:
        if n.get("visibility") == "players":
            players.update(M.node_strings(n, audience="players"))
            if M.players_sheet(n):
                players.update(M.sheet_strings(n["sheet"]))
    return sorted(s for s in M.gm_only_strings(doc) if len(s) >= 6 and s not in players and s in text)


def test_gm_only_strings_include_gm_sheets_and_not_players_sheets():
    doc = quay()
    gm = M.gm_only_strings(doc)
    assert {SECRET, CUTLASS, "Will trade the ninth knot for a true name."} <= gm
    assert "Lamplighter's pole" not in gm        # the pregen's sheet is the players'
    hidden = copy.deepcopy(doc)                    # ... unless its node is the GM's
    next(n for n in hidden["nodes"] if n["id"] == "pregen-lamplighter")["visibility"] = "gm"
    assert "Lamplighter's pole" in M.gm_only_strings(hidden)


def test_the_players_export_and_view_hold_no_gm_only_sheet():
    doc = quay()
    fold = {"table": {n["id"]: {"state": "revealed", "seq": 1} for n in doc["nodes"]}, "seats": {}, "current": [], "through": 1}
    with api.load_document(doc, caller=MIRA) as a:
        for f in (None, fold):                    # nothing revealed; everything that can be, revealed
            share = a.render("json", audience="players", fold=f)
            view = a.render("players", fold=f, lang="en")
            vault = a.render("vault", audience="players", fold=f)
            canvas = a.render("canvas", audience="players", fold=f)
            foundry = a.render("foundry", audience="players")
            for name, blob in (("json", share), ("players", view), ("vault", vault), ("canvas", canvas), ("foundry", foundry)):
                assert scan(blob, doc) == [], name
                assert SECRET not in json.dumps(blob) and CUTLASS not in json.dumps(blob), name
            by = {n["id"]: n for n in share["nodes"]}
            assert "sheet" not in by.get("captain-varn", {})               # visible node, GM sheet: never
            assert "tide-witch" not in by and "quay-goblin" not in by
            assert by["pregen-lamplighter"]["sheet"]["data"]["name"] == "Oda"   # the pregen's sheet is theirs
            assert "public" not in by["pregen-lamplighter"]["sheet"]
            pv = {n["id"]: n for n in view["nodes"]}
            assert pv["pregen-lamplighter"]["sheet"]["template"] == "dnd5e" and "sheet" not in pv.get("captain-varn", {})
            assert "issues" not in share and "edits" not in share
        assert a.sheet("captain-varn")["data"]["name"] == "Captain Ilse Varn"
        assert a.sheet("captain-varn", audience="players") is None
        assert a.sheet("pregen-lamplighter", audience="players")["data"]["name"] == "Oda"
        assert a.describe("captain-varn", audience="players").get("node", {}).get("sheet") is None


def test_a_gm_who_says_players_shares_an_npcs_sheet_and_a_gm_pregen_stays_hidden():
    doc = quay()
    with api.load_document(doc, caller=MIRA) as a:
        a.propose([{"op": "update_node", "id": "captain-varn", "set": {"sheet": {"visibility": "players"}}},
                   {"op": "update_node", "id": "pregen-lamplighter", "set": {"sheet": {"visibility": "gm"}}}], accept_warnings=True)
        fold = {"table": {"captain-varn": {"state": "revealed", "seq": 1}}, "seats": {}, "current": [], "through": 1}
        share = {n["id"]: n for n in a.render("json", audience="players", fold=fold)["nodes"]}
        assert share["captain-varn"]["sheet"]["data"]["name"] == "Captain Ilse Varn"
        assert "sheet" not in share["pregen-lamplighter"]
        # not revealed yet: the node is not in their view at all, so neither is its sheet
        assert "captain-varn" not in {n["id"] for n in a.render("json", audience="players")["nodes"]}
        assert a.sheet("captain-varn", audience="players") is None


def test_the_edit_log_keeps_sheets_on_the_gms_side_only():
    with api.load_document(quay(), caller=MIRA) as a:
        a.propose([{"op": "update_node", "id": "captain-varn", "set": {"sheet": {"public": ["portrait"]}}}])
        gm = a.document()
        assert SECRET in json.dumps(gm["edits"])           # the log can put a sheet back: it holds it
        assert SECRET not in json.dumps(a.render("json", audience="players"))


def test_the_scan_would_catch_a_leaked_sheet():
    doc = quay()
    leaked = {"nodes": [{"id": "captain-varn", "sheet": next(n for n in doc["nodes"] if n["id"] == "captain-varn")["sheet"]}]}
    assert SECRET in scan(leaked, doc) and CUTLASS in scan(leaked, doc)


def test_another_user_never_opens_a_private_adventures_sheets():
    with pytest.raises(api.AccessDenied):
        api.load_document(quay(), caller=Caller.of(user="bo"))


# ---------------------------------------------------------------- Foundry --

def test_foundry_actors_for_the_sheeted_cast():
    with api.load_document(quay(), caller=MIRA) as a:
        f = a.render("foundry", lang="en")
        actors = {x["flags"]["adventure-graph"]["node"]: x for x in f["actors"]}
        assert sorted(actors) == ["captain-varn", "pregen-lamplighter", "tide-witch"]       # the goblin has no sheet
        varn = actors["captain-varn"]
        assert (varn["name"], varn["type"], varn["img"]) == ("Captain Ilse Varn", "npc", "https://example.test/portraits/varn.png")
        assert varn["system"] == {} and varn["items"] == []          # nothing system-specific is promised
        fl = varn["flags"]["adventure-graph"]
        assert fl["ref"] == "adv:quay-at-low-tide/captain-varn" and fl["sheet"]["template"] == "dnd5e"
        assert fl["sheet"]["data"]["system"]["details"]["biography"]["value"] == SECRET       # the raw sheet, kept
        assert fl["resources"] == [{"key": "attributes.hp", "label": "hp", "value": 27, "max": 27}]
        assert varn["ownership"] == {"default": 0}
        witch = actors["tide-witch"]["flags"]["adventure-graph"]
        assert witch["resources"] == [{"key": "tracks.wounds", "label": "Wounds", "value": 0, "max": 3}]
        assert "Knot-seller" in witch["notes"]
        oda = actors["pregen-lamplighter"]
        assert oda["type"] == "character" and oda["ownership"] == {"default": 2}              # open, players' sheet
        # ids are stable, the cast names the same actor, the journal link resolves
        cast = {c["node"]: c for c in f["flags"]["adventure-graph"]["cast"]}
        assert cast["captain-varn"]["_id"] == varn["_id"] and cast["captain-varn"]["sheet"] == "dnd5e"
        assert "sheet" not in cast["quay-goblin"]
        pages = {f"JournalEntry.{j['_id']}.JournalEntryPage.{p['_id']}" for j in f["journal"] for p in j["pages"]}
        assert all(x["flags"]["adventure-graph"]["journal"] in pages for x in f["actors"])
        folder = next(x for x in f["folders"] if x["type"] == "Actor")
        assert all(x["folder"] == folder["_id"] for x in f["actors"])
        assert a.render("foundry", lang="en") == f
        assert a.render("foundry", actor_types={"npc": "adversary"})["actors"][0]["type"] in ("adversary", "character")
        # the players' Adventure holds the pregen only
        assert [x["flags"]["adventure-graph"]["node"] for x in a.render("foundry", audience="players")["actors"]] == ["pregen-lamplighter"]


def test_resources_are_read_by_shape_only():
    assert sheet_resources({"system": {"attributes": {"hp": {"value": 3, "max": 5}, "ac": {"value": 12}, "x": "y"},
                                       "resources": {"ki": {"value": 1, "max": 2, "label": "Ki"}},
                                       "tracks": {"stress": {"label": "Stress", "value": 2}}}}) == [
        {"key": "tracks.stress", "label": "Stress", "value": 2},
        {"key": "attributes.hp", "label": "hp", "value": 3, "max": 5},
        {"key": "resources.ki", "label": "Ki", "value": 1, "max": 2}]
    assert sheet_resources({}) == [] and sheet_resources({"system": "text"}) == []


def test_gm_centrals_graph_export_is_unchanged_by_a_sheet():
    with api.load_document(quay(), caller=MIRA) as a:
        g = a.render("gm-central")
        assert "sheet" not in json.dumps(g) and SECRET not in json.dumps(g)
