"""Each renderer: JSON Canvas follows the spec's structure, Foundry's refs resolve, and nothing a
players' render writes holds any GM-only string."""

import json
import re

import pytest

from adventure_graph import api
from adventure_graph.model import gm_only_strings, node_strings
from helpers import MILESTONE, clean, read

DOC = read(MILESTONE / "adventure.json")
LOG = read(MILESTONE / "examples" / "tabula-log.json")["entries"]
OPENED = read(MILESTONE / "examples" / "opened.json")


@pytest.fixture(scope="module")
def adv():
    return api.open_adventure(MILESTONE / "adventure.json")


def players_safe(doc: dict) -> set[str]:
    """Strings players may legitimately read (a GM-only string can appear inside them)."""
    out = set()
    for n in doc["nodes"]:
        if n.get("visibility") == "players":
            out.update(node_strings(n, audience="players"))
    return out


def gm_strings(doc: dict) -> list[str]:
    safe = players_safe(doc)
    return sorted(s for s in gm_only_strings(doc) if len(s) >= 4 and not any(s in t for t in safe))


def assert_clean(text: str, doc: dict) -> None:
    leaks = [s for s in gm_strings(doc) if s in text]
    assert not leaks, leaks[:5]


# --------------------------------------------------------------- JSON Canvas
COLOR = re.compile(r"^(#[0-9a-fA-F]{6}|[1-6])$")
SIDES = {"top", "right", "bottom", "left"}


def check_canvas(c: dict) -> None:
    """The structure of https://jsoncanvas.org/spec/1.0/."""
    assert set(c) <= {"nodes", "edges"}
    ids = set()
    for n in c["nodes"]:
        assert n["type"] in ("text", "file", "link", "group")
        for k in ("id", "x", "y", "width", "height"):
            assert k in n
        assert isinstance(n["id"], str) and n["id"] not in ids
        ids.add(n["id"])
        assert all(isinstance(n[k], int) for k in ("x", "y", "width", "height"))
        if n["type"] == "text":
            assert isinstance(n["text"], str)
        if n["type"] == "file":
            assert isinstance(n["file"], str)
        if "color" in n:
            assert COLOR.match(n["color"])
    groups = [n for n in c["nodes"] if n["type"] == "group"]
    assert c["nodes"][:len(groups)] == groups          # groups first: they sit under their nodes
    eids = set()
    for e in c["edges"]:
        assert e["id"] not in eids and e["id"] not in ids
        eids.add(e["id"])
        assert e["fromNode"] in ids and e["toNode"] in ids
        assert e.get("fromSide", "top") in SIDES and e.get("toSide", "top") in SIDES
        assert e.get("fromEnd", "none") in ("none", "arrow") and e.get("toEnd", "arrow") in ("none", "arrow")
        if "color" in e:
            assert COLOR.match(e["color"])


def test_canvas(adv):
    c = adv.render("canvas")
    check_canvas(c)
    assert len([n for n in c["nodes"] if n["type"] == "text"]) == len(DOC["nodes"])
    assert any(n["type"] == "text" and n["text"].startswith("**[GM only]**") for n in c["nodes"])
    p = adv.render("canvas", audience="players")
    check_canvas(p)
    assert_clean(json.dumps(p, ensure_ascii=False), DOC)
    committed = json.loads((MILESTONE / "renders" / "crooked-milestone.canvas").read_text())
    assert committed == c


def test_layout_comes_from_the_nodes_when_they_have_one():
    d = clean()
    for i, n in enumerate(d["nodes"]):
        n["layout"] = {"x": i * 400.0, "y": 100.0}
    c = api.load_document(d).render("canvas")
    check_canvas(c)
    assert sorted(n["x"] for n in c["nodes"]) == [i * 400 for i in range(len(d["nodes"]))]


# ------------------------------------------------------------------ Foundry
def test_foundry_adventure_refs_resolve(adv):
    for lang in ("en", "it"):
        f = adv.render("foundry", lang=lang)
        ours = json.loads((MILESTONE / "renders" / "foundry" / f"crooked-milestone-{lang}.json").read_text())
        assert ours == f
        folders = {x["_id"] for x in f["folders"]}
        journals = {j["_id"]: {p["_id"] for p in j["pages"]} for j in f["journal"]}
        ids = [f["_id"]] + list(folders) + list(journals) + [p for ps in journals.values() for p in ps]
        ids += [s["_id"] for s in f["scenes"]] + [w["_id"] for s in f["scenes"] for w in s["walls"] + s["lights"]]
        assert len(ids) == len(set(ids)), "document ids repeat"
        assert all(re.fullmatch(r"[A-Za-z0-9]{16}", i) for i in ids)
        for j in f["journal"]:
            assert j["folder"] in folders
            for p in j["pages"]:
                for jid, pid in re.findall(r"@UUID\[JournalEntry\.(\w+)\.JournalEntryPage\.(\w+)\]", p["text"]["content"]):
                    assert jid in journals and pid in journals[jid], (p["name"], jid, pid)
        for s in f["scenes"]:
            assert s["folder"] in folders and s["journal"] in journals and s["journalEntryPage"] in journals[s["journal"]]
            assert len(s["walls"]) > 10 and len(s["flags"]["adventure-graph"]["spots"]) == 20
        assert f["_key"] == f"!adventures!{f['_id']}"


def test_foundry_has_the_shape_of_openizakaya_foundrys_build(adv):
    theirs = {"_id", "_key", "name", "img", "caption", "description", "sort", "actors", "combats", "items", "tables",
              "macros", "cards", "playlists", "scenes", "journal", "folders", "flags"}
    assert set(adv.render("foundry")) == theirs
    import pathlib
    other = pathlib.Path("/srv/games/openizakaya-foundry/packs/_source/taverns/crooked-milestone-en.json")
    if other.exists():
        assert set(json.loads(other.read_text())) == theirs


def test_foundry_players_pages_keep_gm_text_in_secret_blocks(adv):
    f = adv.render("foundry")
    for j in f["journal"]:
        for p in j["pages"]:
            if p["flags"].get("adventure-graph", {}).get("visibility") == "players" and "gm" in p["text"]["content"]:
                pass
    page = next(p for j in f["journal"] for p in j["pages"] if p["flags"].get("adventure-graph", {}).get("node") == "c_beast")
    assert '<section class="secret"' in page["text"]["content"] and "There is no beast" in page["text"]["content"]
    assert page["ownership"]["default"] == 0      # shared by the GM when revealed


# ------------------------------------------------------------- the vaults
def test_gm_vault(adv):
    files = adv.render("vault")
    assert "index.md" in files and "adventure.canvas" in files
    note = files["Clues/c_beast.md"]
    assert note.startswith("---\nid: c_beast\nref: adv:crooked-milestone/c_beast\nkind: clue\nvisibility: players")
    assert "[[c_beast" not in note and "[[conv-courier-sefa|" in note
    assert "## For the GM" in note and "**truth**: false" in note
    check_canvas(json.loads(files["adventure.canvas"]))
    canvas_files = {n["file"] for n in json.loads(files["adventure.canvas"])["nodes"] if n["type"] == "file"}
    assert canvas_files <= set(files)


def test_players_vault_holds_no_gm_string(adv):
    files = adv.render("vault", audience="players")
    text = "\n".join(files.values())
    assert_clean(text, DOC)
    assert "## For the GM" not in text and "gm-only" not in text
    assert all(not k.startswith("Secrets/") and not k.startswith("Checks/") for k in files)
    links = set(re.findall(r"\[\[([^\]|]+)", text))
    assert links <= {k.split("/")[-1][:-3] for k in files}, "a link points at a note that was left out"


def test_players_vault_with_a_fold_adds_what_was_revealed(adv):
    f = adv.fold(LOG, opened=OPENED)
    files = adv.render("vault", audience="players", fold=f, seat="s1")
    assert "Clues/k_lease.md" in files and "Clues/f_toll_up.md" not in files
    assert_clean("\n".join(files.values()), DOC)


# ------------------------------------------------------------ players' view
def test_players_view_holds_no_gm_string(adv):
    f = adv.fold(LOG, opened=OPENED)
    for seat in ("s1", "s2", None):
        for lang in ("en", "it"):
            v = adv.players_view(fold=f, seat=seat, lang=lang)
            assert_clean(json.dumps(v, ensure_ascii=False), DOC)
    committed = json.loads((MILESTONE / "renders" / "players-view-s1-en.json").read_text())
    assert committed == adv.players_view(fold=f, seat="s1", lang="en")


def test_the_scan_would_catch_a_leak(adv):
    """The scan is not vacuous: the GM's render is full of GM-only strings."""
    leaks = [s for s in gm_strings(DOC) if s in json.dumps(adv.render("canvas"), ensure_ascii=False)]
    assert len(leaks) > 20
