"""Collections (revision 1.4, MODEL.md §10): one book, several adventures, in a small manifest."""

import copy
import json

import jsonschema
import pytest
from referencing import Registry, Resource

from adventure_graph import api
from adventure_graph import collections as COL
from adventure_graph import model as M
from adventure_graph.access import AccessDenied, Caller, PUBLIC_MARKER
from adventure_graph.cli import main
from helpers import FIX, ROOT, L, clean, read

SCHEMAS = {p.name: json.loads(p.read_text()) for p in (ROOT / "schemas").glob("*.json")}
REG = Registry().with_resources(
    [(s["$id"], Resource.from_contents(s)) for s in SCHEMAS.values()]
)
VALIDATOR = jsonschema.Draft202012Validator(SCHEMAS["adventure-collection-1.schema.json"], registry=REG)

BOOK = {"id": "book-ember", "platform": "drivethrurpg", "productId": "drivethrurpg:5001",
        "workId": "work:ember-fleet-briefings", "title": "Fictive Ember Fleet Briefings", "licence": "commercial"}
BUYER = Caller.of("u-buyer", ["work:ember-fleet-briefings", "drivethrurpg:5001"])
STRANGER = Caller.of("u-stranger", [])


def mission(aid: str, title: str, *, book=True, tier="entitled", rulesets=None, owner=None) -> dict:
    d = copy.deepcopy(clean())
    a = d["adventure"]
    a.update({"id": aid, "title": L(title)})
    a.pop("licence", None)
    if book:
        a["sources"] = [dict(BOOK)]
        a["tier"], a["sharing"], a["owner"] = tier, "verified-owners", owner or "gmc:platform"
    if rulesets:
        a["rulesets"] = rulesets
    return d


def manifest(**over) -> dict:
    doc = {
        "format": COL.FORMAT,
        "revision": COL.REVISION,
        "collection": {"id": "ember-briefings", "title": L("Fictive Ember Fleet Briefings", "Fictive Rapporti"),
                       "kind": "anthology", "languages": ["en", "it"], "version": "1", "tier": "entitled",
                       "owner": "gmc:platform", "sharing": "verified-owners", "sources": [dict(BOOK)],
                       "rulesets": ["gmc:2d20"]},
        "adventures": [
            {"id": "kestrel-deep", "position": 1, "title": L("Signal at Kestrel Deep"), "source": "book-ember",
             "page": 12, "pageLabel": "12", "section": "Missions > Signal at Kestrel Deep"},
            {"id": "glass-harbour", "position": 2, "title": L("The Glass Harbour"), "source": "book-ember",
             "page": 30},
        ],
    }
    for k, v in over.items():
        if k in doc["collection"] or k in ("kind", "tier", "multiRuleset", "origin", "rulesets"):
            doc["collection"][k] = v
        else:
            doc[k] = v
    return doc


@pytest.fixture
def library(tmp_path):
    lib = tmp_path / "lib"
    for aid, title in (("kestrel-deep", "Signal at Kestrel Deep"), ("glass-harbour", "The Glass Harbour")):
        api.load_document(mission(aid, title, rulesets=["gmc:2d20"]), caller=BUYER,
                          path=lib / aid / f"{aid}.rl").close()
    (lib / "open-toy").mkdir(parents=True)
    (lib / "open-toy" / "adventure.json").write_text(json.dumps(clean()))
    return lib


def test_a_manifest_validates_and_follows_the_schema():
    doc = manifest()
    COL.validate(doc)
    VALIDATOR.validate(COL.normalise(doc))
    assert [m["position"] for m in COL.normalise(doc)["adventures"]] == [1, 2]


@pytest.mark.parametrize("change, word", [
    (lambda d: d["collection"].update(kind="omnibus"), "kind"),
    (lambda d: d["adventures"].append(dict(d["adventures"][0], position=3)), "twice"),
    (lambda d: d["adventures"][1].update(position=1), "taken"),
    (lambda d: d["adventures"][0].update(source="book-other"), "not in collection.sources"),
    (lambda d: d["adventures"][0].update(page=-1), "page"),
    (lambda d: d["adventures"][0].update(released="soon"), "released"),
    (lambda d: d["collection"].update(tier="public"), "public"),
    (lambda d: d["collection"].update(colour="red"), "unknown field"),
    (lambda d: d["adventures"][0].update(cast=["x"]), "unknown field"),
])
def test_the_model_refuses(change, word):
    doc = manifest()
    change(doc)
    with pytest.raises(M.ModelError) as e:
        COL.validate(doc)
    assert any(word in p for p in e.value.problems), e.value.problems


def test_the_schema_refuses_what_the_model_refuses():
    for change in (lambda d: d["collection"].update(kind="omnibus"),
                   lambda d: d["adventures"][0].update(position=0),
                   lambda d: d["adventures"][0].update(cast=1)):
        doc = manifest()
        change(doc)
        with pytest.raises(jsonschema.ValidationError):
            VALIDATOR.validate(doc)


def test_who_opens_a_collection_follows_the_adventure_rules():
    doc = manifest()
    COL.authorise_collection(doc, BUYER)
    with pytest.raises(AccessDenied) as e:
        COL.authorise_collection(doc, STRANGER)
    assert e.value.missing == ["work:ember-fleet-briefings"]
    own = manifest(tier="private", owner="u-gm")
    own["collection"].pop("sources")
    for m in own["adventures"]:
        m.pop("source")
    own["collection"].pop("sharing")
    COL.authorise_collection(own, Caller.of("u-gm"))
    with pytest.raises(AccessDenied):
        COL.authorise_collection(own, BUYER)


def test_checks_against_the_library(library):
    recs = COL.library_records(library)
    assert set(recs) == {"kestrel-deep", "glass-harbour", "toy"}
    assert COL.check(manifest(), recs) == []
    doc = manifest()
    doc["adventures"].append({"id": "lost-mission", "position": 5})
    kinds = {i["kind"]: i for i in COL.check(doc, recs)}
    assert kinds["collection_missing_adventure"]["severity"] == "error"
    assert kinds["collection_missing_adventure"]["adventures"] == ["lost-mission"]
    # a campaign's order of play: 1, 2, 5 has a gap (a note)
    doc["collection"]["kind"] = "campaign"
    assert "collection_order_gap" in {i["kind"] for i in COL.check(doc, recs)}
    assert COL.summary(COL.check(doc, recs))["errors"] == 1


def test_a_public_collection_lists_only_public_adventures(library):
    recs = COL.library_records(library)
    doc = manifest(tier="public")
    doc["collection"].pop("sources")
    doc["collection"].pop("owner")
    doc["collection"].pop("sharing")
    doc["adventures"] = [{"id": "toy", "position": 1}, {"id": "kestrel-deep", "position": 2}]
    COL.validate(doc)
    got = [i for i in COL.check(doc, recs) if i["kind"] == "collection_commercial_in_public"]
    assert [i["adventures"] for i in got] == [["kestrel-deep"]] and got[0]["severity"] == "error"


def test_a_member_needing_a_book_the_collection_does_not_name(library):
    recs = COL.library_records(library)
    other = dict(BOOK, id="book-other", productId="drivethrurpg:5002", workId="work:other-book")
    recs["glass-harbour"] = dict(recs["glass-harbour"], sources=[other])
    got = [i for i in COL.check(manifest(), recs) if i["kind"] == "collection_member_locked"]
    assert got and got[0]["severity"] == "warning" and "work:other-book" in got[0]["detail"]


def test_rulesets_are_a_note_never_an_error(library):
    recs = COL.library_records(library)
    recs["glass-harbour"] = dict(recs["glass-harbour"], rulesets=["dnd-5.2"])
    got = {i["kind"]: i for i in COL.check(manifest(), recs)}
    assert got["collection_member_other_ruleset"]["severity"] == "info"
    assert "collection_member_other_ruleset" not in {i["kind"] for i in COL.check(manifest(multiRuleset=True), recs)}
    # a member with no ruleset is for any ruleset: no note
    recs["glass-harbour"] = {k: v for k, v in recs["glass-harbour"].items() if k != "rulesets"}
    assert COL.check(manifest(), recs) == []


def test_a_series_wants_release_dates(library):
    recs = COL.library_records(library)
    doc = manifest(kind="series")
    doc["adventures"][0]["released"] = "2026-11"
    got = [i["adventures"] for i in COL.check(doc, recs) if i["kind"] == "collection_unreleased"]
    assert got == [["glass-harbour"]]


def test_bundle_round_trip_and_public_refusal(library):
    docs = {}
    for aid in ("kestrel-deep", "glass-harbour"):
        with api.open_adventure(library / aid / f"{aid}.rl", caller=BUYER) as a:
            docs[aid] = a.document()
    b = COL.bundle(manifest(), docs)
    VALIDATOR.validate(b)
    assert all(m["document"]["adventure"]["id"] == m["id"] for m in b["adventures"])
    man, got = COL.unbundle(b)
    assert set(got) == {"kestrel-deep", "glass-harbour"} and "document" not in man["adventures"][0]
    with pytest.raises(AccessDenied):
        COL.assert_bundle_public(b)
    # a document inline must be the member it says
    bad = copy.deepcopy(b)
    bad["adventures"][0]["document"]["adventure"]["id"] = "glass-harbour"
    with pytest.raises(M.ModelError):
        COL.validate(bad)


def test_never_written_into_a_public_location(tmp_path):
    (tmp_path / PUBLIC_MARKER).write_text("")
    with pytest.raises(AccessDenied):
        COL.write(manifest(), tmp_path / "c" / "collection.json")
    p = tmp_path.parent / "private-collections" / "collection.json"
    COL.write(manifest(), p)
    assert COL.read(p) == COL.normalise(manifest())


def test_cli_check_and_bundle(library, tmp_path, capsys):
    p = library / "collections" / "ember-briefings" / "collection.json"
    COL.write(manifest(), p)
    assert main(["collection", "check", str(p), "--library", str(library)]) == 0
    assert json.loads(capsys.readouterr().out)["issues"] == 0
    doc = manifest()
    doc["adventures"].append({"id": "lost-mission", "position": 3})
    COL.write(doc, p)
    assert main(["collection", "check", str(library / "collections")]) == 1   # the library: two folders up
    capsys.readouterr()
    out = tmp_path / "bundle.json"
    assert main(["--user", "u-stranger", "collection", "bundle", str(p), "--library", str(library),
                 "-o", str(out)]) == 3   # the stranger cannot open it
    capsys.readouterr()
    assert main(["--user", "u-buyer", "--entitlements", "work:ember-fleet-briefings,drivethrurpg:5001",
                 "collection", "bundle", str(p), "--library", str(library), "-o", str(out)]) == 0
    assert json.loads(capsys.readouterr().out) == {"bundle": str(out), "adventures": 2, "references": 1}


def test_adventure_documents_are_untouched():
    """1.4 adds a second document; an adventure is written exactly as before."""
    assert M.FORMAT_REVISION == "1.3"
    commercial = read(FIX / "commercial-adventure.json")
    assert commercial["format"] == M.FORMAT
