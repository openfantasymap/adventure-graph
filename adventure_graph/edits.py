"""Proposed edits: how an agent (or a designer) changes the adventure.

An edit is a list of operations::

    {"op": "add_node", "node": {...}}                       a node in the interchange shape
    {"op": "update_node", "id": "x", "set": {...}}           merge fields; a null removes one
                                                             (in name, text, data, gm, play, layout:
                                                             a null removes that language or key;
                                                             in sheet: one of its fields, its
                                                             `data` being replaced whole)
    {"op": "remove_node", "id": "x"}                         and every edge it has
    {"op": "add_edge", "edge": {"from", "type", "to", ...}}
    {"op": "remove_edge", "from": "a", "type": "reveals", "to": "b"}

Every edit runs in one Relate transaction, as in Strata. The checks run before and after inside
it; if the edit brings a new error (or a new warning, unless ``accept_warnings``) the transaction
rolls back and the caller gets the new issues as evidence: "removing c_beast leaves 'There is no
beast' with two clues". An accepted edit commits together with an ``(:Edit)`` node that keeps the
operations and what the touched nodes and edges were before, so it can be reverted.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from . import checks as C
from . import model as M
from .interchange import write_issues
from .store import Store


class Rejected(Exception):
    """The edit would break the adventure; nothing was written."""

    def __init__(self, reason: str, **evidence: Any):
        super().__init__(reason)
        self.reason = reason
        self.evidence = evidence

    def as_dict(self) -> dict:
        return {"accepted": False, "refused": self.reason, **self.evidence}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_node(store: Store, node_id: str) -> dict | None:
    p = store.value("MATCH (n:Node {id: $id}) RETURN properties(n)", id=node_id)
    return M.unflatten_node(p) if p else None


def node_edges(store: Store, node_id: str) -> list[dict]:
    rows = store.run("""MATCH (a:Node)-[r]->(b:Node) WHERE a.id = $id OR b.id = $id
                        RETURN a.id AS a, type(r) AS t, b.id AS b, properties(r) AS p""", id=node_id)
    return sorted((M.unflatten_edge(r["a"], r["t"], r["b"], r["p"]) for r in rows), key=M.edge_sort_key)


def _edges_between(store: Store, a: str, rtype: str, b: str) -> list[dict]:
    rows = store.run(f"MATCH (x:Node {{id: $a}})-[r:{M.rel_of(rtype)}]->(y:Node {{id: $b}}) "
                     f"RETURN properties(r) AS p", a=a, b=b)
    return [M.unflatten_edge(a, M.rel_of(rtype), b, r["p"]) for r in rows]


def _create_node(store: Store, node: dict) -> None:
    labels, props = M.flatten_node(node)
    store.run(f"CREATE (n:{':'.join(labels)}) SET n = $p", p=props)


def _create_edge(store: Store, e: dict) -> None:
    rtype, props = M.flatten_edge(e)
    store.run(f"MATCH (a:Node {{id: $a}}) MATCH (b:Node {{id: $b}}) CREATE (a)-[r:{rtype}]->(b) SET r = $p",
              a=e["from"], b=e["to"], p=props)


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        if v is None:
            out.pop(k, None)
        elif k == "sheet" and isinstance(v, dict):
            # a sheet merges by its own fields: `data` is replaced whole (it is the application's
            # raw sheet, not a bag of fields), a null removes a field
            sheet = dict(out.get("sheet") or {})
            for sk, sv in v.items():
                if sv is None:
                    sheet.pop(sk, None)
                else:
                    sheet[sk] = sv
            out["sheet"] = sheet
        elif isinstance(v, dict) and isinstance(out.get(k), dict) and k in ("data", "gm", "play", "provenance", "layout"):
            out[k] = _merge(out[k], v)
        elif isinstance(v, dict) and k in ("name", "text"):
            # per language; a null removes that language (so an edit can be undone exactly)
            out[k] = {lang: s for lang, s in {**(out.get(k) or {}), **v}.items() if s is not None}
            if not out[k] and k == "text":
                out.pop(k)
        else:
            out[k] = v
    return out


def _apply(store: Store, ops: list[dict], ids: set[str], before_nodes: dict, before_edges: dict) -> list[str]:
    touched: list[str] = []
    meta = json.loads(store.value("MATCH (a:Adventure) RETURN a.meta") or "{}")
    source_ids = {x.get("id") for x in meta.get("sources") or []}

    def check_source(n: dict, problems: list[str]) -> None:
        src = (n.get("provenance") or {}).get("source")
        if src and src not in source_ids:
            problems.append(f"provenance.source {src!r} is not one of the adventure's sources")

    def snap_node(nid: str) -> None:
        if nid not in before_nodes:
            before_nodes[nid] = get_node(store, nid)

    def snap_edges(a: str, t: str, b: str) -> None:
        key = (a, t, b)
        if key not in before_edges:
            before_edges[key] = _edges_between(store, a, t, b)

    for i, op in enumerate(ops):
        kind = op.get("op")
        problems: list[str] = []
        if kind == "add_node":
            node = op.get("node") or {}
            M.validate_node(node, problems)
            check_source(node, problems)
            if node.get("id") in ids:
                problems.append(f"node {node.get('id')!r} already exists (use update_node)")
            if problems:
                raise Rejected(f"Operation {i} ({kind}) is not valid: " + "; ".join(problems), problems=problems)
            snap_node(node["id"])
            _create_node(store, node)
            ids.add(node["id"])
            touched.append(node["id"])
        elif kind == "update_node":
            cur = get_node(store, op.get("id", ""))
            if not cur:
                raise Rejected(f"Operation {i}: no node {op.get('id')!r}.")
            new = _merge(cur, op.get("set") or {})
            if new.get("kind") != cur["kind"] or new.get("id") != cur["id"]:
                raise Rejected(f"Operation {i}: a node's id and kind cannot change (remove it and add another).")
            M.validate_node(new, problems)
            if (new.get("provenance") or {}).get("source") != (cur.get("provenance") or {}).get("source"):
                check_source(new, problems)
            if problems:
                raise Rejected(f"Operation {i} (update_node {cur['id']}) is not valid: " + "; ".join(problems),
                               problems=problems)
            snap_node(cur["id"])
            labels, props = M.flatten_node(new)
            store.run("MATCH (n:Node {id: $id}) SET n = $p", id=cur["id"], p=props)
            touched.append(cur["id"])
        elif kind == "remove_node":
            nid = op.get("id", "")
            if nid not in ids:
                raise Rejected(f"Operation {i}: no node {nid!r}.")
            snap_node(nid)
            for e in node_edges(store, nid):
                snap_edges(e["from"], e["type"], e["to"])
            store.run("MATCH (n:Node {id: $id}) DETACH DELETE n", id=nid)
            ids.discard(nid)
            touched.append(nid)
        elif kind == "add_edge":
            e = op.get("edge") or {}
            M.validate_edge(e, ids, problems)
            if problems:
                raise Rejected(f"Operation {i} (add_edge) is not valid: " + "; ".join(problems), problems=problems)
            existing = _edges_between(store, e["from"], e["type"], e["to"])
            if any((x.get("id") or "") == (e.get("id") or "") for x in existing):
                raise Rejected(f"Operation {i}: {e['from']} -{e['type']}-> {e['to']} already exists.")
            snap_edges(e["from"], e["type"], e["to"])
            _create_edge(store, e)
            touched += [e["from"], e["to"]]
        elif kind == "remove_edge":
            a, t, b = op.get("from", ""), op.get("type", ""), op.get("to", "")
            existing = _edges_between(store, a, t, b) if a in ids and b in ids and M.REL_RE.match(t or "") else []
            if not existing:
                raise Rejected(f"Operation {i}: there is no edge {a} -{t}-> {b}.")
            snap_edges(a, t, b)
            where = "WHERE r.id = $eid" if op.get("id") else ""
            store.run(f"MATCH (:Node {{id: $a}})-[r:{M.rel_of(t)}]->(:Node {{id: $b}}) {where} DELETE r",
                      a=a, b=b, eid=op.get("id"))
            touched += [a, b]
        else:
            raise Rejected(f"Operation {i}: unknown op {kind!r} (add_node, update_node, remove_node, add_edge, "
                           f"remove_edge).")
    return sorted(set(touched))


def propose_edit(store: Store, ops: list[dict], *, note: str | None = None, author: str = "agent",
                 accept_warnings: bool = False) -> dict[str, Any]:
    """Apply ``ops`` in one transaction if they bring no new error (or warning). See module doc."""
    if not ops:
        raise Rejected("An edit needs at least one operation.")
    before_nodes: dict[str, dict | None] = {}
    before_edges: dict[tuple, list[dict]] = {}
    with store.transaction():
        before = {i["id"]: i for i in C.evaluate(store)}
        ids = {r["id"] for r in store.run("MATCH (n:Node) RETURN n.id AS id")}
        touched = _apply(store, ops, ids, before_nodes, before_edges)
        after = C.evaluate(store)
        new = [i for i in after if i["id"] not in before]
        gone = [i for i in before.values() if i["id"] not in {x["id"] for x in after}]
        blocking = [i for i in new if i["severity"] == "error" or (i["severity"] == "warning" and not accept_warnings)]
        if blocking:
            kinds = sorted({i["kind"] for i in blocking})
            raise Rejected(f"Refused: the edit would add {len(blocking)} issue(s) ({', '.join(kinds)}). "
                           + " ".join(i["detail"] for i in blocking[:3])
                           + ("" if any(i["severity"] == "error" for i in blocking) else
                              " Pass accept_warnings to make it anyway, if the designer agrees."),
                           new_issues=blocking)
        edit_id = uuid.uuid4().hex[:12]
        args = {"ops": ops,
                "before": {"nodes": {k: v for k, v in sorted(before_nodes.items())},
                           "edges": [{"key": list(k), "edges": v} for k, v in sorted(before_edges.items())]}}
        store.run("""CREATE (e:Edit {id: $id, ts: $ts, op: 'edit', author: $author, status: 'applied',
                                     args: $args, note: $note})
                     WITH e UNWIND $nodes AS nid MATCH (n:Node {id: nid}) CREATE (e)-[:TOUCHED]->(n)""",
                  id=edit_id, ts=_now(), author=author, args=json.dumps(args, ensure_ascii=False, sort_keys=True,
                                                                         separators=(",", ":")),
                  note=note, nodes=touched)
        write_issues(store, after)
    return {"accepted": True, "edit": edit_id, "touched": touched,
            "new_issues": new, "resolved_issues": gone, "checks": C.summary(after)}


def history(store: Store, limit: int = 50) -> list[dict]:
    rows = store.run("""MATCH (e:Edit) RETURN e.id AS id, e.ts AS ts, e.op AS op, e.author AS author,
                        e.status AS status, e.note AS note, e.args AS args,
                        [(e)-[:TOUCHED]->(n) | n.id] AS nodes ORDER BY e.ts DESC, e.id LIMIT $limit""", limit=limit)
    for r in rows:
        a = json.loads(r.pop("args") or "{}")
        r["ops"] = a.get("ops", [])
    return rows


def revert(store: Store, edit_id: str, *, author: str = "agent", note: str | None = None) -> dict[str, Any]:
    """Put back what an applied edit changed (its touched nodes and edges as they were)."""
    e = store.one("MATCH (e:Edit {id: $id}) RETURN e.args AS args, e.status AS status, e.op AS op", id=edit_id)
    if not e:
        raise Rejected(f"No edit {edit_id}.")
    if e["status"] != "applied" or e["op"] != "edit":
        raise Rejected(f"Edit {edit_id} is {e['status']}: only an applied edit can be reverted.")
    before = json.loads(e["args"])["before"]
    with store.transaction():
        for key in before["edges"]:
            a, t, b = key["key"]
            store.run(f"MATCH (:Node {{id: $a}})-[r:{M.rel_of(t)}]->(:Node {{id: $b}}) DELETE r", a=a, b=b)
        for nid, node in before["nodes"].items():
            if node is None:
                store.run("MATCH (n:Node {id: $id}) DETACH DELETE n", id=nid)
            elif get_node(store, nid) is None:
                _create_node(store, node)
            else:
                store.run("MATCH (n:Node {id: $id}) SET n = $p", id=nid, p=M.flatten_node(node)[1])
        for key in before["edges"]:
            for edge in key["edges"]:
                _create_edge(store, edge)
        store.run("MATCH (e:Edit {id: $id}) SET e.status = 'reverted'", id=edit_id)
        rid = uuid.uuid4().hex[:12]
        store.run("""CREATE (e:Edit {id: $id, ts: $ts, op: 'revert', author: $author, status: 'applied',
                                     args: $args, note: $note})""",
                  id=rid, ts=_now(), author=author, args=json.dumps({"edit": edit_id}), note=note)
        issues = C.evaluate(store)
        write_issues(store, issues)
    return {"reverted": edit_id, "edit": rid, "checks": C.summary(issues)}
