"""The adventure over MCP: for an AI game master, or an AI helping a designer.

    advgraph mcp --store adventures/crooked-milestone/crooked-milestone.rl
    claude mcp add adventure -- uv run --directory /path/to/adventure-graph advgraph mcp --store <file.rl>

The caller's entitlements are the server's, set by whoever starts it (``--user``,
``--entitlements``, or ADVGRAPH_USER / ADVGRAPH_ENTITLEMENTS): the application in front
(gm-central) vouches for them. No tool takes entitlements from the client.

Relate connections belong to the thread that opened them, so the adventure is opened on one
worker thread and every call is handed to it (one writer; each edit its own transaction).
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Literal, Optional

from fastmcp import FastMCP

from . import api
from .access import AccessDenied, Caller

INSTRUCTIONS = """\
This server holds one tabletop adventure as a graph (an ofm-adventure/1 Relate file).

Nodes (:Node plus a label per kind): Act, Scene, Location, NPC, Faction, Clue, Secret, Item,
Handout, Map, Pregen, Hook, Lever, Clock, Tracker, Asset; system-specific Ruleset, Check,
Statblock (their `system` says which rules, e.g. srd-5.2.1). Properties are flat: name_en,
text_it, d_<field> (details), gm_<field> (GM-only), play_<field> (an imported play-state
snapshot), prov_<field> (provenance). Relationships: LEADS_TO, REVEALS, POINTS_TO (clue ->
secret), KNOWS, HIDES, IS_IN, APPEARS_IN, PART_OF, MEMBER_OF, OFFERS, HAS, GIVEN_TO, HANDS_OUT,
REQUIRES, DEPICTS, USES_STATS, AT, IN_RULES, ATTACHED_TO, RELATES_TO; each has `visibility`.

VISIBILITY. Every node and edge has visibility gm, players, or pcs (visible_to). Results marked
"audience": "gm" contain GM-ONLY content: never read them out to players or paste them into a
players' channel. For anything a player will see, use describe(audience="players"),
players_view, or render(audience="players"), which hold nothing GM-only.

PLAY STATE is not in this file: it is the party's Tabula log, whose entries cite nodes as
adv:<adventure>/<node>. fold() turns a log into node states (seen, revealed, resolved).

EDITS go through propose_edit: they are checked in a transaction and refused, with the issues
they would cause, if they break a check (an error, or a warning unless accept_warnings). A refusal
is information for the designer, not an error to work around: report it; ask before passing
accept_warnings. Never invent canon the designer did not ask for.
"""

GM_NOTE = "GM-ONLY: holds the GM's layer; never show it to players."


def build_server(path: str, caller: Caller) -> FastMCP:
    mcp = FastMCP(name="Adventure graph", instructions=INSTRUCTIONS)
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
    state: dict[str, Any] = {"adv": None}

    def adv() -> api.Adventure:
        if state["adv"] is None:
            state["adv"] = api.open_adventure(path, caller=caller)
        return state["adv"]

    async def on_db(fn: Callable[[api.Adventure], Any], *, audience: str | None = None) -> Any:
        loop = asyncio.get_running_loop()

        def call() -> Any:
            try:
                out = fn(adv())
            except AccessDenied as e:
                return e.as_dict()
            except api.Rejected as e:
                return e.as_dict()
            except (KeyError, ValueError, PermissionError) as e:
                return {"error": str(e).strip("'\"")}
            if audience and isinstance(out, dict):
                out = {"audience": audience, **({"note": GM_NOTE} if audience == "gm" else {}), **out}
            return out

        return await loop.run_in_executor(pool, call)

    @mcp.tool
    async def adventure_info() -> dict:
        """Which adventure and file this is, its tier (public/private/entitled), its languages, counts by
        kind, how many nodes are withheld from this caller, and whether edits are possible."""
        def f(a: api.Adventure) -> dict:
            m = a.meta
            return {"id": m["id"], "title": m["title"], "version": m.get("version"), "tier": a.tier,
                    "languages": m.get("languages"), "file": a.path, "read_only": a.read_only,
                    "withheld_nodes": len(a.withheld), "counts": a.store.stats(),
                    "sources": [{k: s.get(k) for k in ("id", "platform", "title", "licence")} for s in m.get("sources") or []]}
        return await on_db(f)

    @mcp.tool
    async def query(cypher: str, params: Optional[dict] = None, limit: int = 100) -> dict:
        """Run a read-only Cypher query (always rolled back). GM-ONLY results: they can hold anything."""
        return await on_db(lambda a: a.query(cypher, params, limit=min(limit, 1000)), audience="gm")

    @mcp.tool
    async def describe(node: str, audience: Literal["gm", "players"] = "gm") -> dict:
        """One node with its edges and open issues. audience=players gives only what players may see
        of it (or hidden: true)."""
        return await on_db(lambda a: a.describe(node, audience=audience), audience=audience)

    @mcp.tool
    async def issues(kind: Optional[str] = None, severity: Optional[Literal["error", "warning", "info"]] = None) -> dict:
        """The problems the checks found (three clue rule, unreachable scenes, NPCs in no scene,
        handouts nobody gets, clues that point nowhere, dangling links, GM-only leaks...)."""
        return await on_db(lambda a: {"issues": a.issues(kind=kind, severity=severity)}, audience="gm")

    @mcp.tool
    async def check() -> dict:
        """Run every check again and store the issues in the file. Returns counts and the issues."""
        return await on_db(lambda a: a.check(), audience="gm")

    @mcp.tool
    async def explain_issue(issue_id: str) -> dict:
        """An issue and every node it involves, in full."""
        def f(a: api.Adventure) -> dict:
            i = next((x for x in a.issues() if x["id"] == issue_id), None)
            if not i:
                raise KeyError(f"no issue {issue_id}")
            return {"issue": i, "nodes": [a.describe(n)["node"] for n in i["nodes"]]}
        return await on_db(f, audience="gm")

    @mcp.tool
    async def propose_edit(ops: list[dict], note: str = "", author: str = "agent", accept_warnings: bool = False) -> dict:
        """Change the adventure. ops: [{op: add_node, node}, {op: update_node, id, set}, {op: remove_node, id},
        {op: add_edge, edge: {from, type, to, visibility}}, {op: remove_edge, from, type, to}]. Nodes use the
        interchange shape: {id, kind, name: {en, it}, text, visibility, disclosure, data, gm}. Checked in one
        transaction; refused (accepted: false, refused, new_issues) if it adds an error, or a warning unless
        accept_warnings. Put the reason in note."""
        return await on_db(lambda a: a.propose(ops, note=note or None, author=author, accept_warnings=accept_warnings),
                           audience="gm")

    @mcp.tool
    async def history(limit: int = 30) -> dict:
        """The edits made to the adventure, newest first."""
        return await on_db(lambda a: {"edits": a.history(limit)}, audience="gm")

    @mcp.tool
    async def revert(edit_id: str, note: str = "", author: str = "agent") -> dict:
        """Undo an applied edit (put back the nodes and edges it touched)."""
        return await on_db(lambda a: a.revert(edit_id, author=author, note=note or None), audience="gm")

    @mcp.tool
    async def fold(entries: list[dict], opened: Optional[dict] = None) -> dict:
        """Fold a Tabula party log (entries in seq order) into node states for the table and each seat.
        opened: {entry id: content} of sealed handouts the caller could decrypt."""
        return await on_db(lambda a: a.fold(entries, opened=opened), audience="gm")

    @mcp.tool
    async def players_view(entries: Optional[list[dict]] = None, seat: Optional[str] = None,
                           lang: Optional[str] = None, opened: Optional[dict] = None) -> dict:
        """What players see: open nodes, and with a Tabula log what the table (and `seat`) has been given.
        Holds nothing GM-only: safe to show to that seat."""
        def f(a: api.Adventure) -> dict:
            fs = a.fold(entries, opened=opened) if entries else None
            return a.players_view(fold=fs, seat=seat, lang=lang)
        return await on_db(f, audience="players")

    @mcp.tool
    async def render(kind: Literal["json", "players", "canvas", "vault", "foundry", "gm-central"],
                     audience: Literal["gm", "players"] = "gm", lang: Optional[str] = None,
                     entries: Optional[list[dict]] = None, seat: Optional[str] = None) -> dict:
        """Render the adventure: json (ofm-adventure/1), players (the players' view), canvas (JSON Canvas),
        vault (Markdown notes: {path: text}), foundry (an Adventure document), gm-central (its graph JSON).
        audience=gm output holds GM-ONLY content."""
        def f(a: api.Adventure) -> dict:
            fs = a.fold(entries) if entries else None
            out = a.render(kind, lang=lang, audience=audience, fold=fs, seat=seat)
            return {"kind": kind, "result": out}
        return await on_db(f, audience="players" if (audience == "players" or kind == "players") else "gm")

    return mcp


def serve(path: str | None, caller: Caller) -> None:
    if not path:
        raise SystemExit("advgraph mcp needs --store <file.rl> (or ADVGRAPH_STORE)")
    build_server(path, caller).run()
