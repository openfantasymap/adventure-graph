from adventure_graph import api, interchange as I
from adventure_graph.store import Store
from helpers import MILESTONE, clean, read


def test_rl_json_rl_is_identical(tmp_path):
    a = api.load_document(clean(), path=tmp_path / "a.rl")
    a.check()
    j1 = I.dumps(a.document())
    a.close()
    with api.open_adventure(tmp_path / "a.rl") as again:         # reopened from the file
        assert I.dumps(again.document()) == j1
    b = api.load_document(read(MILESTONE / "adventure.json"), path=tmp_path / "b.rl")
    j2 = I.dumps(b.document())
    b.close()
    with api.open_adventure(tmp_path / "b.rl") as c:
        assert I.dumps(c.document()) == j2 == (MILESTONE / "adventure.json").read_text(encoding="utf-8")


def test_committed_store_holds_the_committed_json():
    with api.open_adventure(MILESTONE / "crooked-milestone.rl", read_only=True) as adv:
        assert I.dumps(adv.document()) == (MILESTONE / "adventure.json").read_text(encoding="utf-8")


def test_issues_and_edits_travel_with_the_file(tmp_path):
    a = api.load_document(clean(), path=tmp_path / "a.rl")
    a.propose([{"op": "update_node", "id": "host", "set": {"text": {"en": "Polite."}}}], note="flavour")
    doc = a.document()
    a.close()
    assert doc["edits"][0]["args"]["ops"][0]["id"] == "host"
    s = Store(":memory:")
    I.load(s, doc)
    assert I.dumps(I.dump(s)) == I.dumps(doc)


def test_read_only_queries_refuse_writes():
    a = api.load_document(clean())
    assert a.query("MATCH (n:Secret) RETURN n.id AS id ORDER BY id")["rows"] == [{"id": "bg"}, {"id": "sec"}]
    try:
        a.query("MATCH (n) DETACH DELETE n")
    except PermissionError as e:
        assert "propose_edit" in str(e)
    else:
        raise AssertionError("a write went through query()")
