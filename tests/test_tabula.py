from adventure_graph import api
from adventure_graph.tabula import fold, known_to
from helpers import MILESTONE, read

LOG = read(MILESTONE / "examples" / "tabula-log.json")["entries"]
OPENED = read(MILESTONE / "examples" / "opened.json")


def test_the_example_evening():
    f = fold(LOG, opened=OPENED)
    assert f["adventure"] == "crooked-milestone" and f["through"] == 14
    assert f["table"]["oduya-1"]["state"] == "resolved"               # seen at 9, resolved at 13
    assert f["table"]["handout-credits"]["state"] == "revealed"       # a handout's refs
    assert f["seats"]["s1"]["k_lease"]["state"] == "revealed"         # the tavern's sealed notebook
    assert "f_toll_up" in f["seats"]["s2"] and "f_toll_up" not in f["seats"]["s1"]
    assert f["seats"]["s2"]["item-lease-letter"]["state"] == "revealed"   # refs inside a sealed handout
    assert f["seats"]["s1"]["milestone"]["state"] == "seen"           # a player's proposal, at its accept
    assert f["gm"]["secret-chiselled"]["state"] == "seen"             # the master's own tracking
    assert "secret-chiselled" not in f["table"]
    assert f["current"] == []                                         # evening 1 closed


def test_without_the_opened_handouts_the_seats_learn_nothing_private():
    f = fold(LOG)
    assert "k_lease" not in known_to(f, "s1")


def test_proposals_count_only_when_accepted():
    log = [{"id": "p", "seq": 1, "mode": "propose", "type": "adventure.mark", "to": ["table"],
            "body": {"refs": ["adv:x/a"], "state": "resolved"}},
           {"id": "r", "seq": 2, "mode": "commit", "type": "reject", "to": ["table"], "body": {"ref": "p", "code": "denied"}}]
    assert fold(log)["table"] == {}


def test_other_adventures_refs_are_kept_apart():
    f = fold([{"id": "a", "seq": 1, "mode": "commit", "type": "chat.message", "to": ["table"],
               "refs": ["adv:x/a", "adv:y/b"], "body": {"text": "hi"}}], adventure="x")
    assert list(f["table"]) == ["a"] and f["foreign"] == ["adv:y/b"]


def test_players_view_follows_the_fold():
    adv = api.open_adventure(MILESTONE / "adventure.json")
    f = adv.fold(LOG, opened=OPENED)
    s1 = {n["id"]: n["state"] for n in adv.players_view(fold=f, seat="s1")["nodes"]}
    s2 = {n["id"] for n in adv.players_view(fold=f, seat="s2")["nodes"]}
    assert s1["k_lease"] == "revealed" and "k_lease" not in s2 and "f_toll_up" in s2
    assert "secret-chiselled" not in s1          # only the GM marked it
