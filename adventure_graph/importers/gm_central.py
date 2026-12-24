"""gm-central's adventure graph (``GET /parties/{id}/adventure/graph``) in and out, without loss.

gm-central (openfantasymap/gm-central, "GM Copilot API") keeps one graph per party:

    nodes: {id, type: act|scene, label, subtitle, status: upcoming|active|completed, x, y,
            parentActId, location, notes (markdown, GM), npcs[{id,name,role,disposition,notes}],
            trackers[{id,name,current,max,icon}], clocks[{id,name,totalSegments,filledSegments,type,notes}],
            files[{id,name,type: map|image|handout|audio|other,url}]}
    edges: {id, from, to, label, type: linear|branch|optional, precondition}

The mapping (docs/GM-CENTRAL.md has the table):

* a node is an ``act`` or ``scene``; label -> name, subtitle -> data.subtitle, notes -> gm.notes,
  x/y -> layout, location -> data.location (and a ``location`` node it ``is_in``),
  parentActId -> ``part_of`` the act;
* status is play state: it is kept as ``play.status`` (a snapshot) and, with ``tabula=True``,
  also returned as ``adventure.mark`` entries, since play state belongs in the Tabula log;
* attached NPCs, clocks, trackers and files become nodes of their own (npc, clock, tracker,
  map/handout/asset) ``appears_in`` / ``attached_to`` / ``depicts`` the node, each keeping its
  place in the list (``data.order`` on the edge) so the export rebuilds the arrays;
* an edge is ``leads_to`` with data.flow = its type, data.label, gm.precondition, and its id.

Everything gm-central writes is the GM's: every node imports as visibility ``gm``.
``export_gm_central(doc)`` writes the same JSON back; importing then exporting gives the input.
"""

from __future__ import annotations

import re
from typing import Any

from .. import model as M

FILE_KIND = {"map": "map", "handout": "handout"}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "x"


def _id(s: Any, what: str) -> str:
    v = str(s or "").lower()
    if not M.ID_RE.match(v):
        raise ValueError(f"gm-central {what} id {s!r} is not usable as a node id")
    return v


def convert(graph: dict, *, adventure: dict | None = None, lang: str = "en", tabula: bool = False) -> tuple[dict, list]:
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    entries: list[dict] = []
    L = lambda s: {lang: s}  # noqa: E731

    def put(n: dict) -> None:
        if n["id"] in nodes:
            if nodes[n["id"]] != n:
                raise ValueError(f"gm-central id {n['id']!r} is used twice, for different things: rename one "
                                 f"(ids must be unique to import without loss)")
            return
        nodes[n["id"]] = n

    raw_nodes = graph.get("nodes") or []
    seen = set()
    for gn in raw_nodes:
        nid = _id(gn.get("id"), "node")
        if nid in seen:
            raise ValueError(f"gm-central node id {gn.get('id')!r} appears twice")
        seen.add(nid)
    for i, gn in enumerate(raw_nodes):
        nid = _id(gn.get("id"), "node")
        data: dict[str, Any] = {"gmcOrder": i}
        nulls = sorted(k for k in ("subtitle", "parentActId", "location", "notes", "x", "y", "status")
                       if k in gn and gn[k] is None)
        if nulls:
            data["gmcNulls"] = nulls    # gm-central wrote these as null: the export writes them back so
        if gn.get("subtitle") is not None:
            data["subtitle"] = gn["subtitle"]
        if gn.get("location") is not None:
            data["location"] = gn["location"]
        n: dict[str, Any] = {"id": nid, "kind": gn.get("type") or "scene", "name": L(gn.get("label") or ""),
                             "visibility": "gm", "data": data}
        if gn.get("x") is not None or gn.get("y") is not None:
            n["layout"] = {k: gn[k] for k in ("x", "y") if gn.get(k) is not None}
        if gn.get("notes") is not None:
            n["gm"] = {"notes": gn["notes"]}
        if gn.get("status"):
            n["play"] = {"status": gn["status"]}
        put(n)
        if gn.get("parentActId"):
            data["parentActRef"] = str(gn["parentActId"]).lower()
            if str(gn["parentActId"]).lower() in seen:
                edges.append({"from": nid, "type": "part_of", "to": str(gn["parentActId"]).lower(), "visibility": "gm"})
        if gn.get("location"):
            lid = "loc-" + _slug(gn["location"])
            put({"id": lid, "kind": "location", "name": L(gn["location"]), "visibility": "gm",
                 "data": {"fromGmCentral": True}})
            edges.append({"from": nid, "type": "is_in", "to": lid, "visibility": "gm", "data": {"gmcLocation": True}})
        for j, npc in enumerate(gn.get("npcs") or []):
            pid = _id(npc.get("id"), "npc")
            nd = {k: npc[k] for k in ("role", "disposition") if npc.get(k) is not None}
            put({"id": pid, "kind": "npc", "name": L(npc.get("name") or ""), "visibility": "gm",
                 **({"data": nd} if nd else {}), **({"gm": {"notes": npc["notes"]}} if npc.get("notes") is not None else {})})
            edges.append({"from": pid, "type": "appears_in", "to": nid, "visibility": "gm", "data": {"order": j}})
        for j, t in enumerate(gn.get("trackers") or []):
            tid = _id(t.get("id"), "tracker")
            put({"id": tid, "kind": "tracker", "name": L(t.get("name") or ""), "visibility": "gm",
                 "data": {k: t[k] for k in ("max", "icon") if t.get(k) is not None} or None,
                 **({"play": {"current": t["current"]}} if t.get("current") is not None else {})})
            edges.append({"from": tid, "type": "attached_to", "to": nid, "visibility": "gm", "data": {"order": j}})
        for j, c in enumerate(gn.get("clocks") or []):
            cid = _id(c.get("id"), "clock")
            cd = {k: c[k] for k in ("totalSegments",) if c.get(k) is not None}
            if c.get("type"):
                cd["clockType"] = c["type"]
            put({"id": cid, "kind": "clock", "name": L(c.get("name") or ""), "visibility": "gm", "data": cd or None,
                 **({"gm": {"notes": c["notes"]}} if c.get("notes") is not None else {}),
                 **({"play": {"filledSegments": c["filledSegments"]}} if c.get("filledSegments") is not None else {})})
            edges.append({"from": cid, "type": "attached_to", "to": nid, "visibility": "gm", "data": {"order": j}})
        for j, f in enumerate(gn.get("files") or []):
            fid = _id(f.get("id"), "file")
            kind = FILE_KIND.get(f.get("type"), "asset")
            fd = {k: v for k, v in {"url": f.get("url"), "fileType": f.get("type")}.items() if v is not None}
            put({"id": fid, "kind": kind, "name": L(f.get("name") or ""), "visibility": "gm", "data": fd or None})
            edges.append({"from": fid, "type": "depicts" if kind == "map" else "attached_to", "to": nid,
                          "visibility": "gm", "data": {"order": j}})
        if tabula and gn.get("status") in ("active", "completed"):
            entries.append({"type": "adventure.mark", "to": ["master"],
                            "body": {"refs": [M.ref((adventure or {}).get("id", "gm-central"), nid)],
                                     "state": "resolved" if gn["status"] == "completed" else "seen",
                                     **({"current": True} if gn["status"] == "active" else {})}})
    for i, ge in enumerate(graph.get("edges") or []):
        a, b = str(ge.get("from") or "").lower(), str(ge.get("to") or "").lower()
        e: dict[str, Any] = {"from": a, "type": "leads_to", "to": b, "visibility": "gm",
                             "data": {"gmcOrder": i, **({"flow": ge["type"]} if ge.get("type") else {}),
                                      **({"label": ge["label"]} if ge.get("label") is not None else {})}}
        if ge.get("id"):
            e["id"] = _id(ge["id"], "edge")
        if ge.get("precondition") is not None:
            e["gm"] = {"precondition": ge["precondition"]}
        edges.append(e)
    for n in nodes.values():
        if n.get("data") is None:
            n.pop("data", None)
    meta = {"id": "gm-central", "title": {lang: "Adventure"}, "languages": [lang], "tier": "private",
            "owner": "gm-central", "origin": {"format": "gm-central/AdventureGraph"}, **(adventure or {})}
    for n in nodes.values():
        if n["kind"] in ("act", "scene") and not any(e["to"] == n["id"] and e["type"] == "leads_to" for e in edges) \
                and not any(e["from"] == n["id"] and e["type"] == "part_of" for e in edges):
            n.setdefault("data", {})["start"] = True
            n["data"]["startInferred"] = True
            break
    return {"format": M.FORMAT, "adventure": meta, "nodes": list(nodes.values()), "edges": edges}, entries


def export_gm_central(doc: dict) -> dict:
    """The graph as gm-central's AdventureGraph JSON (acts and scenes, with what is attached to them)."""
    nodes = {n["id"]: n for n in doc["nodes"]}
    lang = doc["adventure"]["languages"][0]
    by_to: dict[str, list[dict]] = {}
    for e in doc["edges"]:
        by_to.setdefault(e["to"], []).append(e)
    played = sorted((n for n in doc["nodes"] if n["kind"] in ("act", "scene")),
                    key=lambda n: ((n.get("data") or {}).get("gmcOrder", 10 ** 6), n["id"]))
    out_nodes = []
    for n in played:
        d, g, p = n.get("data") or {}, n.get("gm") or {}, n.get("play") or {}
        o: dict[str, Any] = {"id": n["id"], "type": n["kind"], "label": n["name"].get(lang, "")}
        if "subtitle" in d:
            o["subtitle"] = d["subtitle"]
        if "status" in p:
            o["status"] = p["status"]
        for k in ("x", "y"):
            if k in (n.get("layout") or {}):
                o[k] = n["layout"][k]
        if d.get("parentActRef"):
            o["parentActId"] = d["parentActRef"]
        if "location" in d:
            o["location"] = d["location"]
        if "notes" in g:
            o["notes"] = g["notes"]

        def attached(types: tuple, kinds: tuple) -> list[dict]:
            es = [e for e in by_to.get(n["id"], []) if e["type"] in types and nodes[e["from"]]["kind"] in kinds]
            return [nodes[e["from"]] for e in sorted(es, key=lambda e: (e.get("data") or {}).get("order", 0))]

        npcs = []
        for x in attached(("appears_in",), ("npc",)):
            v = {"id": x["id"], "name": x["name"].get(lang, "")}
            v.update({k: (x.get("data") or {})[k] for k in ("role", "disposition") if k in (x.get("data") or {})})
            if "notes" in (x.get("gm") or {}):
                v["notes"] = x["gm"]["notes"]
            npcs.append(v)
        trackers = []
        for x in attached(("attached_to",), ("tracker",)):
            v = {"id": x["id"], "name": x["name"].get(lang, "")}
            if "current" in (x.get("play") or {}):
                v["current"] = x["play"]["current"]
            v.update({k: (x.get("data") or {})[k] for k in ("max", "icon") if k in (x.get("data") or {})})
            trackers.append(v)
        clocks = []
        for x in attached(("attached_to",), ("clock",)):
            xd = x.get("data") or {}
            v = {"id": x["id"], "name": x["name"].get(lang, "")}
            if "totalSegments" in xd:
                v["totalSegments"] = xd["totalSegments"]
            if "filledSegments" in (x.get("play") or {}):
                v["filledSegments"] = x["play"]["filledSegments"]
            if "clockType" in xd:
                v["type"] = xd["clockType"]
            if "notes" in (x.get("gm") or {}):
                v["notes"] = x["gm"]["notes"]
            clocks.append(v)
        files = []
        for x in attached(("attached_to", "depicts"), ("map", "handout", "asset")):
            xd = x.get("data") or {}
            v = {"id": x["id"], "name": x["name"].get(lang, "")}
            if "fileType" in xd:
                v["type"] = xd["fileType"]
            if "url" in xd:
                v["url"] = xd["url"]
            files.append(v)
        o.update({"npcs": npcs, "trackers": trackers, "clocks": clocks, "files": files})
        for k in d.get("gmcNulls", []):
            o[k] = None
        o = {k: o[k] for k in ("id", "type", "label", "subtitle", "status", "x", "y", "parentActId", "location",
                               "notes", "npcs", "trackers", "clocks", "files") if k in o}
        out_nodes.append(o)
    ids = {n["id"] for n in played}
    out_edges = []
    for e in sorted((e for e in doc["edges"] if e["type"] == "leads_to" and e["from"] in ids and e["to"] in ids),
                    key=lambda e: ((e.get("data") or {}).get("gmcOrder", 10 ** 6), M.edge_sort_key(e))):
        d = e.get("data") or {}
        o = {}
        if e.get("id"):
            o["id"] = e["id"]
        o.update({"from": e["from"], "to": e["to"]})
        if "label" in d:
            o["label"] = d["label"] if isinstance(d["label"], str) else d["label"].get(lang, "")
        if "flow" in d:
            o["type"] = d["flow"]
        if "precondition" in (e.get("gm") or {}):
            o["precondition"] = e["gm"]["precondition"]
        out_edges.append(o)
    return {"nodes": out_nodes, "edges": out_edges}
