import asyncio
import json
import shutil

import pytest
from fastmcp import Client

from adventure_graph.access import Caller
from adventure_graph.mcp_server import build_server
from helpers import FIX, MILESTONE, read

LOG = read(MILESTONE / "examples" / "tabula-log.json")["entries"]


def run(coro):
    return asyncio.run(coro)


def data(res):
    return res.data if getattr(res, "data", None) is not None else json.loads(res.content[0].text)


@pytest.fixture
def store(tmp_path):
    p = tmp_path / "cm.rl"
    shutil.copy(MILESTONE / "crooked-milestone.rl", p)
    return str(p)


def test_tools_over_a_client(store):
    async def go():
        async with Client(build_server(store, Caller.anonymous())) as c:
            names = {t.name for t in await c.list_tools()}
            assert {"query", "check", "propose_edit", "render", "players_view", "describe", "fold"} <= names
            info = data(await c.call_tool("adventure_info", {}))
            assert info["id"] == "crooked-milestone" and info["tier"] == "public"
            q = data(await c.call_tool("query", {"cypher": "MATCH (s:Secret) RETURN count(s) AS n"}))
            assert q["audience"] == "gm" and "GM-ONLY" in q["note"] and q["rows"] == [{"n": 16}]
            denied = data(await c.call_tool("query", {"cypher": "MATCH (n) DETACH DELETE n"}))
            assert "propose_edit" in denied["error"]
            gm = data(await c.call_tool("describe", {"node": "c_beast"}))
            assert gm["node"]["gm"]["truth"] == "false"
            pl = data(await c.call_tool("describe", {"node": "c_beast", "audience": "players"}))
            assert pl == {"audience": "players", "id": "c_beast", "hidden": True}       # not revealed yet
            refused = data(await c.call_tool("propose_edit", {"ops": [{"op": "remove_node", "id": "c_beast"}],
                                                               "note": "no beast rumour"}))
            assert refused["accepted"] is False and refused["new_issues"][0]["kind"] == "three_clue_rule"
            ok = data(await c.call_tool("propose_edit", {"ops": [{"op": "update_node", "id": "drover",
                                                                    "set": {"gm": {"idea": "Could carry a rumour."}}}]}))
            assert ok["accepted"] is True
            view = data(await c.call_tool("players_view", {"entries": LOG, "seat": "s1"}))
            assert view["audience"] == "players" and "note" not in view
            assert "truth" not in json.dumps(view)
            r = data(await c.call_tool("render", {"kind": "canvas", "audience": "players"}))
            assert r["audience"] == "players"
    run(go())


def test_the_server_holds_the_callers_entitlements(tmp_path):
    from adventure_graph import api
    heist = read(FIX / "commercial-adventure.json")
    heist.pop("_about")
    p = tmp_path / "heist.rl"
    api.load_document(heist, caller=Caller.of("u-buyer", ["drivethrurpg:999001"]), path=p).close()

    async def go(caller):
        async with Client(build_server(str(p), caller)) as c:
            return data(await c.call_tool("adventure_info", {}))
    assert run(go(Caller.of("u-x")))["error"] == "access_denied"
    assert run(go(Caller.of("u-buyer", ["drivethrurpg:999001"])))["tier"] == "entitled"
