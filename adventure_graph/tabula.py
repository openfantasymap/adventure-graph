"""Play state: a fold of a Tabula party log over an adventure's node ids.

The adventure file is the preparation; what happened at the table lives in the party's Tabula
log, whose entries cite nodes as ``adv:<adventure>/<node>`` (docs/TABULA.md). Folding the log
gives, for the table and for each seat, the state of every node cited:

    seen      the players met it (a scene played, an NPC met, a place visited)
    revealed  its content was given to them (a clue heard, a handout received, a secret learned)
    resolved  it is done (a scene finished, a secret brought to light, a hook taken)

States only go up (seen < revealed < resolved). What reaches the fold:

* ``refs`` on any entry (proposed envelope field): a ``handout.send`` with refs *reveals* them to
  its recipients; any other entry with refs makes them *seen* by its recipients;
* ``adventure.mark`` {refs, state, seats?, current?} (proposed message type): the master marks
  nodes; ``to`` says for whom (``table``, ``seat:<id>``; ``master`` only = the GM's own tracking);
* ``refs`` inside a sealed handout's content (for its readers only: the sequencer never sees
  which nodes a private handout is about);
* OpenIzakaya tavern outputs (``integrations/openizakaya.md``, no change to Tabula): a sealed
  ``handout.send`` caused by a tavern holding, once its reader has opened it, carries the
  seat's notebook; every note id in it is that seat's revealed clue of the adventure whose id is
  the tavern's module id.

A proposal takes effect at its ``accept``, as everywhere in Tabula.
"""

from __future__ import annotations

from typing import Any, Iterable

from .model import parse_ref, ref

RANK = {"seen": 1, "revealed": 2, "resolved": 3}
FOLD_FORMAT = "ofm-adventure-fold/1"


def _audience(to: Iterable[str]) -> tuple[bool, list[str], bool]:
    to = list(to or [])
    table = "*" in to or "table" in to
    seats = sorted({t.split(":", 1)[1] for t in to if t.startswith("seat:")})
    master_only = not table and not seats
    return table, seats, master_only


def fold(entries: Iterable[dict], *, adventure: str | None = None, opened: dict[str, Any] | None = None) -> dict:
    """Fold a party log (entries in ``seq`` order; stubs are skipped) into node states."""
    opened = opened or {}
    state: dict[str, Any] = {"format": FOLD_FORMAT, "adventure": adventure, "through": None,
                             "table": {}, "seats": {}, "gm": {}, "current": [], "foreign": []}
    taverns: dict[str, str] = {}      # holding id -> module id
    proposals: dict[str, dict] = {}
    current: dict[str, bool] = {}

    def mark(scope: dict, node: str, st: str, seq: Any) -> None:
        old = scope.get(node)
        if not old or RANK[st] > RANK[old["state"]]:
            scope[node] = {"state": st, "seq": seq}

    def apply_refs(refs: Iterable[str], st: str, to: Iterable[str], seq: Any, seats_override=None) -> None:
        table, seats, master_only = _audience(to)
        if seats_override:
            table, seats, master_only = False, sorted(seats_override), False
        for r in refs:
            p = parse_ref(r)
            if not p:
                continue
            if state["adventure"] is None:
                state["adventure"] = p["adventure"]
            if p["adventure"] != state["adventure"]:
                if r not in state["foreign"]:
                    state["foreign"].append(r)
                continue
            n = p["node"]
            if master_only:
                mark(state["gm"], n, st, seq)
            if table:
                mark(state["table"], n, st, seq)
            for s in seats:
                mark(state["seats"].setdefault(s, {}), n, st, seq)

    def effect(e: dict, seq: Any) -> None:
        body = e.get("body") or {}
        t = e.get("type")
        to = e.get("to") or []
        if t == "adventure.attach":
            a = (body.get("adventure") or {}).get("id")
            if a and state["adventure"] is None:
                state["adventure"] = a
        if t == "holding.attach":
            h = body.get("holding") or {}
            if h.get("engine") == "openizakaya/1":
                taverns[h["id"]] = ((h.get("init") or {}).get("params") or {}).get("module")
        if t == "adventure.mark":
            st = body.get("state", "seen")
            if st in RANK:
                apply_refs(body.get("refs", []), st, to, seq, seats_override=body.get("seats"))
            if "current" in body:
                for r in body.get("refs", []):
                    p = parse_ref(r)
                    if p:
                        current[p["node"]] = bool(body["current"])
        elif e.get("refs"):
            apply_refs(e["refs"], "revealed" if t == "handout.send" else "seen", to, seq)
        if t == "handout.send" and e.get("id") in opened:
            content = opened[e["id"]] or {}
            tav = content.get("tavern") if isinstance(content, dict) else None
            hid = (tav or {}).get("holding") or next(iter(e.get("causes") or []), None)
            module = taverns.get(hid)
            if isinstance(content, dict) and content.get("refs"):
                # refs inside a sealed handout: only its recipients (and the master) learn which nodes
                apply_refs(content["refs"], "revealed", to, seq)
            if tav and module:
                pc = tav.get("pc") or (tav.get("you") or {}).get("pc")
                notes = [n["id"] for n in (tav.get("you") or {}).get("notes", []) if n.get("id")]
                apply_refs([ref(module, n) for n in notes], "revealed", [f"seat:{pc}"], seq)

    for e in entries:
        seq = e.get("seq")
        state["through"] = seq if seq is not None else state["through"]
        if e.get("redacted"):
            continue
        if e.get("mode") == "propose":
            proposals[e["id"]] = e
            continue
        if e.get("type") == "accept":
            p = proposals.pop((e.get("body") or {}).get("ref"), None)
            if p:
                effect(p, seq)
            continue
        if e.get("type") == "reject":
            proposals.pop((e.get("body") or {}).get("ref"), None)
            continue
        effect(e, seq)
    state["current"] = sorted(n for n, on in current.items() if on)
    state["table"] = dict(sorted(state["table"].items()))
    state["gm"] = dict(sorted(state["gm"].items()))
    state["seats"] = {s: dict(sorted(v.items())) for s, v in sorted(state["seats"].items())}
    return state


def known_to(fold_state: dict | None, seat: str | None = None) -> dict[str, str]:
    """node id -> state, for the table and (if given) one seat: what players at that seat know."""
    if not fold_state:
        return {}
    out = {n: v["state"] for n, v in fold_state.get("table", {}).items()}
    for n, v in (fold_state.get("seats", {}).get(seat, {}) if seat else {}).items():
        if n not in out or RANK[v["state"]] > RANK[out[n]]:
            out[n] = v["state"]
    return out
