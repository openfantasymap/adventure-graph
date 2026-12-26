from adventure_graph import api
from helpers import clean, node


def adv(tmp_path):
    return api.load_document(clean(), path=tmp_path / "t.rl")


def test_an_edit_that_breaks_a_check_is_refused_with_evidence(tmp_path):
    a = adv(tmp_path)
    before = a.document()
    try:
        a.propose([{"op": "remove_node", "id": "c3"}], note="cut the whisper")
    except api.Rejected as e:
        assert "three_clue_rule" in e.reason
        assert e.evidence["new_issues"][0]["nodes"][0] == "sec"
    else:
        raise AssertionError("accepted an edit that breaks the three clue rule")
    assert a.document() == before          # nothing written, no Edit node


def test_warnings_can_be_accepted_errors_cannot(tmp_path):
    a = adv(tmp_path)
    ok = a.propose([{"op": "remove_node", "id": "c3"}], accept_warnings=True, note="the designer agreed")
    assert ok["accepted"] and ok["new_issues"][0]["kind"] == "three_clue_rule"
    try:
        a.propose([{"op": "add_edge", "edge": {"from": "host", "type": "knows", "to": "bg", "visibility": "players"}}],
                  accept_warnings=True)
    except api.Rejected as e:
        assert "gm_leak" in e.reason
    else:
        raise AssertionError("accepted a GM leak")


def test_accepted_edits_are_logged_and_revertible(tmp_path):
    a = adv(tmp_path)
    r = a.propose([{"op": "add_node", "node": node("c4", "clue", "Fresh mud")},
                   {"op": "add_edge", "edge": {"from": "cellar", "type": "reveals", "to": "c4", "visibility": "players"}},
                   {"op": "add_edge", "edge": {"from": "c4", "type": "points_to", "to": "sec"}}], note="a fourth clue")
    assert r["accepted"] and r["new_issues"] == []
    assert a.history()[0]["note"] == "a fourth clue"
    a.propose([{"op": "update_node", "id": "host", "set": {"text": {"en": "Polite."}, "gm": {"mood": "wary"}}}])
    assert a.describe("host")["node"]["gm"] == {"mood": "wary"}
    a.revert(r["edit"])
    assert "c4" not in {n["id"] for n in a.document()["nodes"]}
    assert a.describe("host")["node"]["text"] == {"en": "Polite."}


def test_invalid_operations_are_refused():
    a = api.load_document(clean())
    for ops, why in [([{"op": "update_node", "id": "host", "set": {"kind": "clue"}}], "cannot change"),
                     ([{"op": "add_node", "node": node("host", "npc")}], "already exists"),
                     ([{"op": "remove_edge", "from": "host", "type": "knows", "to": "sec"}], "no edge"),
                     ([{"op": "teleport"}], "unknown op")]:
        try:
            a.propose(ops)
        except api.Rejected as e:
            assert why in e.reason, e.reason
        else:
            raise AssertionError(ops)


def test_a_null_removes_one_language_so_an_edit_can_be_undone(tmp_path):
    a = adv(tmp_path)
    a.propose([{"op": "update_node", "id": "host", "set": {"name": {"it": "L'oste"}, "text": {"it": "Gentile."}}}])
    assert a.describe("host")["node"]["name"] == {"en": "The host", "it": "L'oste"}
    # the inverse the viewer sends: each language as it was, null where there was none
    a.propose([{"op": "update_node", "id": "host", "set": {"name": {"it": None}, "text": {"it": None}}}])
    n = a.describe("host")["node"]
    assert n["name"] == {"en": "The host"} and "text" not in n


def test_a_node_source_must_be_one_of_the_adventures_sources(tmp_path):
    d = clean()
    d["adventure"]["sources"] = [{"id": "notes", "platform": "own", "title": "Invented notes", "licence": "open"}]
    a = api.load_document(d, path=tmp_path / "s.rl")
    nid = d["nodes"][0]["id"]
    try:
        a.propose([{"op": "update_node", "id": nid, "set": {"provenance": {"source": "nope"}}}], accept_warnings=True)
    except api.Rejected as e:
        assert "not one of the adventure's sources" in e.reason
    else:
        raise AssertionError("accepted a source the adventure does not have")
    r = a.propose([{"op": "update_node", "id": nid, "set": {"provenance": {"source": "notes", "pageLabel": "13",
                                                                             "section": "Part 1 > A room"}}}],
                  accept_warnings=True)
    assert r["accepted"]
    got = next(n for n in a.document()["nodes"] if n["id"] == nid)["provenance"]
    assert got == {"source": "notes", "pageLabel": "13", "section": "Part 1 > A room"}
    # none: all three go
    a.propose([{"op": "update_node", "id": nid, "set": {"provenance": {"source": None, "pageLabel": None,
                                                                         "section": None}}}], accept_warnings=True)
    assert not (next(n for n in a.document()["nodes"] if n["id"] == nid).get("provenance") or {}).get("source")
