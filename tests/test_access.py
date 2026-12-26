"""Purchased content: refused without the entitlement, open with it, never in a public export."""

import json
from pathlib import Path

import pytest

from adventure_graph import api, interchange as I
from adventure_graph.access import AccessDenied, Caller, entitlement_scope, is_public_location
from adventure_graph.marketplaces import (DriveThruRPGClient, ItchClient, StubTransport, caller_from, entitlements,
                                          ITCH_OWNED_KEYS, pkce_pair)
from helpers import FIX, MILESTONE, ROOT, read

HEIST = read(FIX / "commercial-adventure.json")
HEIST.pop("_about")
BUYER = Caller.of("u-buyer", ["drivethrurpg:999001"])
OTHER_OWNER = Caller.of("u-other", ["drivethrurpg:999001"])
STRANGER = Caller.of("u-stranger", ["itchio:5"])
FICTIVE = "Fictive"   # every commercial fixture string starts with it


@pytest.fixture
def heist_rl(tmp_path):
    a = api.load_document(HEIST, caller=BUYER, path=tmp_path / "heist.rl")
    a.close()
    return tmp_path / "heist.rl"


def test_refused_without_the_entitlement(heist_rl):
    for who in (api.Caller.anonymous(), STRANGER):
        with pytest.raises(AccessDenied) as e:
            api.open_adventure(heist_rl, caller=who)
        assert e.value.missing == ["drivethrurpg:999001"] and "verified" in e.value.reason


def test_open_with_it(heist_rl):
    with api.open_adventure(heist_rl, caller=BUYER) as a:
        assert a.tier == "entitled"
        assert "Fictive boxed text" in a.describe("lamp-room")["node"]["text"]["en"]
        assert a.render("players")["nodes"]


def test_personal_use_unless_shared_with_verified_owners(tmp_path):
    with api.open_adventure(tmp_path / "x.json" if False else FIX / "commercial-adventure.json", caller=OTHER_OWNER) as a:
        assert a.tier == "entitled"           # sharing: verified-owners, and they bought it too
    personal = dict(HEIST, adventure={**HEIST["adventure"], "sharing": "personal"})
    with pytest.raises(AccessDenied, match="personal use"):
        api.load_document(personal, caller=OTHER_OWNER)
    api.load_document(personal, caller=BUYER).close()


def test_never_in_a_public_export(heist_rl, tmp_path):
    with api.open_adventure(heist_rl, caller=BUYER) as a:
        with pytest.raises(AccessDenied, match="never be exported publicly"):
            a.export(public=True)
        with pytest.raises(AccessDenied, match="public location"):
            a.export(ROOT / "web" / "data" / "heist.json")          # this repository is a public location
        with pytest.raises(AccessDenied, match="public location"):
            from adventure_graph.cli import render_to
            render_to(a, "players", ROOT / "adventures" / "heist-players.json", lang="en", audience="players")
        private = tmp_path / "heist.private.json"                   # outside: allowed, for the buyer
        a.export(private)
        assert FICTIVE in private.read_text()
    assert not (ROOT / "web" / "data" / "heist.json").exists()
    for p in list(ROOT.glob("web/data/*.json")) + list(ROOT.glob("adventures/**/*.json")):
        assert FICTIVE not in p.read_text(encoding="utf-8"), p


def test_public_milestone_exports_publicly(tmp_path):
    a = api.open_adventure(MILESTONE / "adventure.json")
    assert a.export(public=True)["adventure"]["tier"] == "public"
    assert is_public_location(ROOT / "web" / "data") and not is_public_location(tmp_path)


def test_commercial_nodes_are_withheld_from_an_owner_without_them():
    mine = dict(HEIST, adventure={**HEIST["adventure"], "tier": "private", "owner": "u-me", "sharing": None})
    mine["adventure"] = {k: v for k, v in mine["adventure"].items() if v is not None}
    a = api.load_document(mine, caller=Caller.of("u-me"))
    ids = {n["id"] for n in a.document()["nodes"]}
    assert ids == {"my-npc"} and a.read_only and sorted(a.withheld) == ["clue-wax", "lamp-room", "vault-secret"]
    with pytest.raises(AccessDenied, match="not entitled"):
        a.describe("vault-secret")
    with pytest.raises(api.Rejected, match="withheld"):
        a.propose([{"op": "remove_node", "id": "my-npc"}])
    assert FICTIVE not in json.dumps(a.render("vault"))
    with pytest.raises(AccessDenied, match="private"):
        api.load_document(mine, caller=BUYER)


def test_provenance_links_to_the_passage():
    a = api.load_document(HEIST, caller=BUYER)
    p = a.describe("lamp-room")["node"]["provenance"]
    assert p == {"source": "lantern", "page": 12, "pageLabel": "10", "section": "Part 1 > The Lamp Room"}
    note = a.render("vault")["Scenes/lamp-room.md"]
    assert "*Source: The Gilded Lantern Heist, p. 10, Part 1 > The Lamp Room*" in note


def test_the_brokers_helper():
    scope = entitlement_scope(["drivethrurpg:999001", "itchio:5"], user="u-buyer",
                              packs={"drivethrurpg:999001": ["fictive-lantern-heist"], "drivethrurpg:7": ["core"]},
                              adventures=[{"path": "heist.rl", "adventure": HEIST["adventure"]},
                                          {"adventure": read(MILESTONE / "adventure.json")["adventure"]}])
    assert scope["scope"] == ["fictive-lantern-heist"] and scope["close_over_requires"] is False
    assert {x["id"] for x in scope["adventures"]} == {"gilded-lantern-heist", "crooked-milestone"}
    none = entitlement_scope([], user="u-x", adventures=[HEIST["adventure"]])
    assert none["scope"] == [] and none["locked"][0]["missing"] == ["drivethrurpg:999001"]


def test_itch_io_owned_keys_become_entitlements():
    t = StubTransport({ITCH_OWNED_KEYS: [
        {"per_page": 2, "page": 1, "owned_keys": [
            {"id": 1, "game_id": 501, "purchase_id": 9, "game": {"id": 501, "title": "A bought zine", "url": "https://x.itch.io/a"}},
            {"id": 2, "game_id": 502, "purchase_id": None, "game": {"id": 502, "title": "A claimed freebie",
                                                                   "classification": "assets", "type": "default"}}]},
        {"per_page": 2, "page": 2, "owned_keys": [{"id": 3, "game_id": 503, "purchase_id": 10, "game": {"title": "Another"}}]},
    ]})
    products = ItchClient(t).products("token")
    assert [p.product_id for p in products] == ["itchio:501", "itchio:502", "itchio:503"]
    assert entitlements(products, purchased_only=True) == {"itchio:501", "itchio:503"}
    # what itch.io says each one is: the application may hide an asset pack (gm-central's editors)
    assert [(p.classification, p.kind) for p in products] == [("", ""), ("assets", "default"), ("", "")]
    assert [c[1]["page"] for c in t.calls] == [1, 2, 3]    # read until an empty page
    assert caller_from("u", products).products == {"itchio:501", "itchio:502", "itchio:503"}
    verifier, challenge = pkce_pair()
    url = ItchClient.authorize_url("cid", "http://127.0.0.1:5000/cb", "st", challenge)
    assert "scope=profile%3Aowned" in url and "code_challenge_method=S256" in url and verifier not in url


def test_itch_io_short_pages_are_not_the_end():
    # itch.io: "A page can contain fewer than per_page keys even when more pages follow."
    t = StubTransport({ITCH_OWNED_KEYS: [
        {"per_page": 50, "page": 1, "owned_keys": [{"game_id": 7, "purchase_id": None, "game": {"title": "Claimed"}}]},
        {"per_page": 50, "page": 2, "owned_keys": [{"game_id": 8, "purchase_id": 4, "game": {"title": "Bought"}},
                                                   {"game_id": 7, "purchase_id": 5, "game": {"title": "Claimed"}}]},
        {"per_page": 50, "page": 3, "owned_keys": []},
        {"per_page": 50, "page": 4, "owned_keys": [{"game_id": 9, "purchase_id": 6, "game": {"title": "Never read"}}]},
    ]})
    products = ItchClient(t).products("token")
    assert [(p.product_id, p.purchased) for p in products] == [("itchio:7", True), ("itchio:8", True)]
    assert [c[1]["page"] for c in t.calls] == [1, 2, 3]


def test_drivethrurpg_client_is_an_interface_over_a_stub():
    t = StubTransport({DriveThruRPGClient.library_url: [{"products": [{"id": 999001, "title": "The Gilded Lantern Heist"}]}]})
    assert [p.product_id for p in DriveThruRPGClient(t).products("tok")] == ["drivethrurpg:999001"]
    assert all(not url.startswith("http") for url, _ in t.calls)    # no real endpoint is ever called


# ------------------------------------------------------------------ references: citing a book


def _citing(tier: str, *, node_licence: str | None = None, use: str = "reference") -> dict:
    prov = {"source": "book-lantern", "pageLabel": "42", "section": "The Vault"}
    if node_licence:
        prov["licence"] = node_licence
    return {
        "format": "ofm-adventure/1",
        "adventure": {"id": "cites", "title": {"en": "My own heist"}, "languages": ["en"], "tier": tier,
                      "owner": "u-writer", "licence": "CC0-1.0",
                      "sources": [{"id": "book-lantern", "platform": "drivethrurpg", "productId": "drivethrurpg:999001",
                                   "title": "The Gilded Lantern Heist", "licence": "commercial", "use": use}]},
        "nodes": [{"id": "vault", "kind": "scene", "name": {"en": "The vault"}, "visibility": "players",
                   "data": {"start": True}, "text": {"en": "My own words: see the book."}, "provenance": prov}],
        "edges": [],
    }


def test_a_reference_is_allowed_in_a_public_adventure_and_opens_for_everyone():
    from adventure_graph import checks as C
    from adventure_graph.access import commercial_sources, referenced_sources, tier_of
    doc = _citing("public")
    adv = doc["adventure"]
    assert commercial_sources(adv) == {} and list(referenced_sources(adv)) == ["book-lantern"]
    assert tier_of({k: v for k, v in adv.items() if k != "tier"}) == "public"
    for who in (Caller.anonymous(), STRANGER, BUYER):
        with api.load_document(doc, caller=who) as a:
            assert a.withheld == [] and a.describe("vault")["node"]["provenance"]["pageLabel"] == "42"
            kinds = {i["kind"] for i in C.evaluate(a.store)}
            assert "commercial_in_public" not in kinds and "commercial_dataset_public" not in kinds
    with api.load_document(doc, caller=STRANGER) as a:
        a.export(public=True)          # nothing commercial in it: a citation is not content


def test_derived_text_is_caught_whatever_it_cites():
    from adventure_graph import checks as C
    # a node whose own provenance says commercial text, under a reference: still commercial
    with api.load_document(_citing("public", node_licence="commercial"), caller=BUYER) as a:
        bad = [i for i in C.evaluate(a.store) if i["kind"] == "commercial_in_public"]
        assert [i["nodes"] for i in bad] == [["vault"]]
        with pytest.raises(AccessDenied):
            a.export(public=True)
    # the same source as derived (the default): never public, and entitled by default
    from adventure_graph.model import ModelError, validate_document
    with pytest.raises(ModelError, match="derived from a commercial source"):
        validate_document(_citing("public", use="derived"))
    d = _citing("public", use="derived")
    d["adventure"].pop("tier")
    from adventure_graph.access import tier_of
    assert tier_of(d["adventure"]) == "entitled"


def test_use_is_checked():
    from adventure_graph.model import ModelError, validate_document
    with pytest.raises(ModelError, match="use is one of"):
        validate_document(_citing("private", use="quoted"))


# ------------------------------------------------------------------ works: one book, several listings


def test_a_source_naming_a_work_opens_for_whoever_holds_the_work():
    doc = json.loads(json.dumps(HEIST))
    [src] = [s for s in doc["adventure"]["sources"] if s.get("licence") == "commercial"]
    src["workId"] = "work:gilded-lantern-heist"
    doc["adventure"]["sharing"] = "verified-owners"
    # the work, held through another store's listing (the application adds the work it vouches for)
    itch_buyer = Caller.of("u-itch", ["itchio:77", "work:gilded-lantern-heist"])
    with api.load_document(doc, caller=itch_buyer) as a:
        assert a.withheld == []
    # the listing alone is not the work any more: the source asks for the work
    with pytest.raises(AccessDenied) as e:
        api.load_document(doc, caller=Caller.of("u-dt", ["drivethrurpg:999001"]))
    assert e.value.missing == ["work:gilded-lantern-heist"]
    from adventure_graph.model import ModelError, validate_document
    bad = json.loads(json.dumps(doc))
    [s] = [s for s in bad["adventure"]["sources"] if s.get("licence") == "commercial"]
    s["workId"] = "gilded"
    with pytest.raises(ModelError, match="workId"):
        validate_document(bad)


def test_marketplaces_keep_the_publisher():
    t = StubTransport({ITCH_OWNED_KEYS: [{"owned_keys": [
        {"game_id": 5, "purchase_id": 1, "game": {"title": "Zine", "user": {"username": "maker", "display_name": "Maker Press"}}}]},
        {"owned_keys": []}]})
    assert [p.publisher for p in ItchClient(t).products("t")] == ["Maker Press"]
    d = StubTransport({DriveThruRPGClient.library_url: [{"products": [{"id": 1, "title": "T", "publisher": "Fictive Press"}]}]})
    assert [p.publisher for p in DriveThruRPGClient(d).products("t")] == ["Fictive Press"]
