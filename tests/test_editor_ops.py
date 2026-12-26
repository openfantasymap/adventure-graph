"""The viewer's editor (web/editor.js, web/ops.js) speaks propose_edit's operations.

tests/fixtures/editor-ops.json is what tests/viewer.e2e.mjs recorded while building a short mystery
from a blank page in the browser (the GM's edits, in order), and editor-mystery.json the file the
page then offered for download. The library must accept every edit as the viewer sent it, end with
the same adventure, and find the same issues the page's own checks (web/checks.js) found.
"""

from adventure_graph import api
from adventure_graph import interchange as I
from adventure_graph.access import Caller
from helpers import FIX, read

BLANK = {"format": "ofm-adventure/1", "revision": "1.0",
         "adventure": {"id": "new-adventure", "title": {"en": "A new adventure"}, "version": "1",
                       "languages": ["en", "it"], "tier": "private", "owner": "local", "systems": ["srd-5.2.1"]},
         "nodes": [], "edges": []}


def test_the_library_accepts_every_edit_the_viewer_made():
    a = api.load_document(BLANK, caller=Caller(user="local"))
    for step in read(FIX / "editor-ops.json"):
        r = a.propose(step["ops"], accept_warnings=True, note=step["label"], author="gm")
        assert r["accepted"], step["label"]
    got, want = a.document(), I.normalise_document(read(FIX / "editor-mystery.json"))
    assert got["nodes"] == want["nodes"]
    assert got["edges"] == want["edges"]
    # the page's checks and the library's agree, issue ids included
    assert [i["id"] for i in got["issues"]] == [i["id"] for i in want["issues"]]
    assert not any(i["kind"] == "three_clue_rule" for i in got["issues"])


def test_every_edit_can_be_reverted_in_the_library():
    a = api.load_document(BLANK, caller=Caller(user="local"))
    edits = [a.propose(s["ops"], accept_warnings=True)["edit"] for s in read(FIX / "editor-ops.json")]
    for e in reversed(edits):
        a.revert(e)
    assert a.document()["nodes"] == []
