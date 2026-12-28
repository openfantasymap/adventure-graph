"""Rulesets (revision 1.2): the fields, the note about a book from another ruleset, the round trip,
the templates and The Crooked Milestone. Every book and publisher below is invented."""

import copy
import json

import jsonschema
import pytest

from adventure_graph import api, interchange, templates
from adventure_graph import model as M
from adventure_graph import rulesets as R
from adventure_graph.checks import SEVERITY
from adventure_graph.edits import Rejected
from adventure_graph.store import Store
from helpers import FIX, MILESTONE, ROOT, clean

NOTE = "source_other_ruleset"
OWNER = api.Caller.of("local")


def fixture() -> dict:
    return json.loads((FIX / "rulesets-adventure.json").read_text(encoding="utf-8"))


def notes(doc, caller=OWNER) -> list[dict]:
    with api.load_document(doc, caller=caller) as a:
        return [i for i in a.check()["issues_list"] if i["kind"] == NOTE]


def cited(doc: dict, ruleset: str | None, *, use: str = "reference", nodes=("c1",)) -> dict:
    """``doc`` (private, the tests' owner) citing one invented book of ``ruleset`` on ``nodes``."""
    d = copy.deepcopy(doc)
    d["adventure"].update({"tier": "private", "owner": "local"})
    d["adventure"].pop("licence", None)
    src = {"id": "book-frontier", "platform": "drivethrurpg", "productId": "drivethrurpg:100401",
           "title": "Gloomharbor Frontier Core Rules", "licence": "commercial", "use": use}
    if ruleset:
        src["ruleset"] = ruleset
    d["adventure"]["sources"] = [src]
    for n in d["nodes"]:
        if n["id"] in nodes:
            n["provenance"] = {"source": "book-frontier", "pageLabel": "42"}
    return d


def with_rulesets(doc: dict, rulesets, *, multi=None, compatible=None) -> dict:
    d = copy.deepcopy(doc)
    d["adventure"]["rulesets"] = list(rulesets)
    if multi is not None:
        d["adventure"]["multiRuleset"] = multi
    if compatible is not None:
        d["adventure"]["compatibleRulesets"] = list(compatible)
    return d


# ------------------------------------------------------------------ the model


def test_the_first_ruleset_is_the_main_one_and_none_is_any():
    assert R.rulesets_of({}) == [] and R.main_ruleset({}) is None and R.accepted({}) is None
    adv = {"rulesets": ["dnd-5.2", "gmc:savage-worlds"], "compatibleRulesets": ["dnd-5e-2014"]}
    assert R.main_ruleset(adv) == "dnd-5.2"
    assert R.accepted(adv) == {"dnd-5.2", "gmc:savage-worlds", "dnd-5e-2014"}
    assert R.accepted({**adv, "multiRuleset": True}) is None and R.is_multi({**adv, "multiRuleset": True})
    assert not R.is_multi(adv)


@pytest.mark.parametrize("rid", ["dnd-5.2", "blades", "aotm:coc7", "aotm:cyberpunk_red", "gmc:savage-worlds", "ars-magica-5"])
def test_gm_centrals_three_shapes_of_id_are_ruleset_ids(rid):
    api.load_document(with_rulesets(clean(), [rid])).close()


@pytest.mark.parametrize("change, words", [
    ({"rulesets": "dnd-5.2"}, "adventure.rulesets lists ruleset ids"),
    ({"rulesets": ["D&D 5e"]}, "adventure.rulesets lists ruleset ids"),
    ({"rulesets": ["dnd-5.2", "dnd-5.2"]}, "names a ruleset twice"),
    ({"rulesets": [f"r{i}" for i in range(13)]}, "at most 12"),
    ({"rulesets": ["dnd-5.2"], "multiRuleset": "yes"}, "multiRuleset is true or false"),
    ({"rulesets": ["dnd-5.2"], "compatibleRulesets": [5]}, "adventure.compatibleRulesets lists ruleset ids"),
])
def test_what_is_not_a_ruleset_list_is_refused(change, words):
    d = clean()
    d["adventure"].update(change)
    with pytest.raises(M.ModelError) as e:
        api.load_document(d)
    assert words in str(e.value)


def test_a_sources_ruleset_is_an_id():
    d = cited(clean(), "gmc:savage-worlds")
    api.load_document(d, caller=OWNER).close()
    d["adventure"]["sources"][0]["ruleset"] = "Savage Worlds!"
    with pytest.raises(M.ModelError, match="ruleset is a ruleset id"):
        api.load_document(d, caller=OWNER)


def test_systems_and_rulesets_are_kept_side_by_side():
    d = with_rulesets(clean(), ["dnd-5.2"])
    d["adventure"]["systems"] = ["srd-5.2.1"]
    with api.load_document(d) as a:
        assert a.meta["systems"] == ["srd-5.2.1"] and a.meta["rulesets"] == ["dnd-5.2"]


def test_the_schema_knows_the_fields():
    schema = json.loads((ROOT / "schemas" / "adventure-graph-1.schema.json").read_text(encoding="utf-8"))
    doc = interchange.normalise_document(fixture())
    jsonschema.validate(doc, schema)
    bad = copy.deepcopy(doc)
    bad["adventure"]["rulesets"] = ["Not An Id"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)
    bad = copy.deepcopy(doc)
    bad["adventure"]["multiRuleset"] = "yes"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)


# ------------------------------------------------------------------ the round trip, and old files


def test_round_trip_keeps_the_fields_and_says_1_2(tmp_path):
    doc = fixture()
    s = Store(tmp_path / "a.rl")
    interchange.load(s, doc)
    first = interchange.dumps(interchange.dump(s))
    s.close()
    s2 = Store(tmp_path / "b.rl")
    interchange.load(s2, json.loads(first))
    second = interchange.dumps(interchange.dump(s2))
    s2.close()
    assert first == second
    out = json.loads(first)
    assert out["revision"] == "1.2"
    a = out["adventure"]
    assert a["rulesets"] == ["dnd-5.2"] and a["compatibleRulesets"] == ["dnd-5e-2014"] and "multiRuleset" not in a
    assert {s["id"]: s.get("ruleset") for s in a["sources"]} == {
        "book-frontier": "gmc:savage-worlds", "book-lanterns": "dnd-5e-2014", "book-almanac": None, "open-rules": "dnd-5.2"}


def test_a_file_without_rulesets_is_what_it_was():
    """No ruleset: revision 1.1 as before, no new key, and the committed Crooked Milestone unchanged
    byte for byte (tests/test_interchange.py compares it; this says why it still passes)."""
    out = interchange.normalise_document(clean())
    assert out["revision"] == M.BASE_REVISION == "1.1"
    assert not {"rulesets", "multiRuleset", "compatibleRulesets"} & set(out["adventure"])
    # the defaults are not written: an empty list is no ruleset, false is the default
    d = clean()
    d["adventure"].update({"rulesets": [], "multiRuleset": False, "compatibleRulesets": ["dnd-5e-2014"]})
    out = interchange.normalise_document(d)
    assert not {"rulesets", "multiRuleset", "compatibleRulesets"} & set(out["adventure"]) and out["revision"] == "1.1"
    # a 1.0 document stays 1.0; one that gains a ruleset says 1.2
    assert interchange.normalise_document({**clean(), "revision": "1.0"})["revision"] == "1.0"
    assert interchange.normalise_document({**with_rulesets(clean(), ["blades"]), "revision": "1.0"})["revision"] == "1.2"
    assert interchange.normalise_document(with_rulesets(clean(), ["blades"], multi=True))["adventure"]["multiRuleset"] is True


def test_the_crooked_milestone_is_system_neutral_with_optional_srd_hints():
    adv = json.loads((MILESTONE / "adventure.json").read_text(encoding="utf-8"))["adventure"]
    assert "rulesets" not in adv and adv["systems"] == ["srd-5.2.1"]
    assert R.accepted(adv) is None and R.other_ruleset_sources(adv) == {}


def test_the_templates_have_no_ruleset():
    for t in templates.list_templates():
        adv = templates.load(t["id"])["adventure"]
        assert "rulesets" not in adv and "multiRuleset" not in adv, t["id"]
        made = templates.instantiate(t["id"], adventure_id="mine", owner="local")
        assert "rulesets" not in made["adventure"]
        made["adventure"]["rulesets"] = ["blades"]  # the GM picks one: still a valid document
        api.load_document(made, caller=OWNER).close()


# ------------------------------------------------------------------ a book from another ruleset


def test_the_note_is_info_never_an_error():
    assert SEVERITY[NOTE] == "info"
    got = notes(fixture())
    assert len(got) == 1 and got[0]["severity"] == "info"
    i = got[0]
    assert i["nodes"] == ["clue-ledger", "scene-quay"]  # the cards citing it
    assert "is a book from another ruleset (gmc:savage-worlds)" in i["detail"]
    assert "Gloomharbor Frontier Core Rules" in i["detail"] and "this adventure is for dnd-5.2" in i["detail"]


def test_own_compatible_and_unassigned_books_raise_nothing():
    d = cited(with_rulesets(clean(), ["dnd-5.2"], compatible=["dnd-5e-2014"]), "dnd-5.2")
    assert notes(d) == []
    assert notes(cited(with_rulesets(clean(), ["dnd-5.2"], compatible=["dnd-5e-2014"]), "dnd-5e-2014")) == []
    assert notes(cited(with_rulesets(clean(), ["dnd-5.2"]), None)) == []  # no ruleset assigned: not "another"
    # compatibility is what the record says: without it, the 2014 book is another ruleset's
    assert len(notes(cited(with_rulesets(clean(), ["dnd-5.2"]), "dnd-5e-2014"))) == 1
    # an additional ruleset of the adventure is one of its own
    assert notes(cited(with_rulesets(clean(), ["dnd-5.2", "gmc:savage-worlds"]), "gmc:savage-worlds")) == []


def test_silent_without_a_ruleset_and_with_multi_ruleset():
    assert notes(cited(clean(), "gmc:savage-worlds")) == []  # an old adventure: any ruleset
    d = cited(with_rulesets(clean(), ["dnd-5.2"]), "gmc:savage-worlds")
    assert len(notes(d)) == 1
    assert notes(cited(with_rulesets(clean(), ["dnd-5.2"], multi=True), "gmc:savage-worlds")) == []
    assert notes(cited(with_rulesets(clean(), ["dnd-5.2"], multi=False), "gmc:savage-worlds")) != []


def test_cited_and_derived_sources_alike_and_a_source_nobody_cites():
    d = cited(with_rulesets(clean(), ["blades"]), "gmc:savage-worlds", use="derived", nodes=())
    d["adventure"]["tier"] = "entitled"
    got = notes(d, api.Caller.of("local", ["drivethrurpg:100401"]))
    assert len(got) == 1 and got[0]["nodes"] == []


def test_an_edit_citing_such_a_book_is_never_refused():
    """The note is new after the edit, and the edit goes through all the same, without
    accept_warnings: info is not a reason to refuse."""
    d = cited(with_rulesets(clean(), ["dnd-5.2"]), "gmc:savage-worlds", nodes=())
    with api.load_document(d, caller=OWNER) as a:
        a.check()
        try:
            r = a.propose([{"op": "update_node", "id": "c2", "set": {"provenance": {"source": "book-frontier", "pageLabel": "7"}}}],
                          note="cite the frontier book")
        except Rejected as e:  # pragma: no cover - the point of the test
            raise AssertionError(f"refused: {e}") from None
        assert r["status"] == "applied" if "status" in r else True
        got = [i for i in a.check()["issues_list"] if i["kind"] == NOTE]
        assert len(got) == 1 and got[0]["nodes"] == ["c2"]
        assert a.check()["by_severity"].get("error", 0) == 0


def test_the_fixture_stores_the_issues_the_checks_find():
    """tests/web_smoke.mjs compares the browser's checks with the issues stored in this fixture."""
    doc = fixture()
    with api.load_document(doc, caller=OWNER) as a:
        a.check()
        assert a.document()["issues"] == doc["issues"]
