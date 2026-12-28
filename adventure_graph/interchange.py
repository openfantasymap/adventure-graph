"""``ofm-adventure/1``: the published JSON, and its round trip through a Relate store.

``load(store, doc)`` replaces the store's content with a document; ``dump(store)`` writes the
store back as a document. Both are deterministic: nodes sorted by id, edges by
(from, type, to, id), fields in a fixed order. So ``.rl -> JSON -> .rl -> JSON`` gives the same
bytes, and a diff of two JSON files is a diff of two adventures.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import model as M
from .store import Store

META_KEYS = ("id", "title", "version", "languages", "tier", "owner", "sharing", "licence", "credits", "sources", "description",
             "origin", "systems", "rulesets", "multiRuleset", "compatibleRulesets")


def _canon(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalise_meta(adv: dict) -> dict:
    out = {k: adv[k] for k in META_KEYS if adv.get(k) is not None}
    # rulesets (1.2): an empty list is no ruleset, false is the default, and what the rulesets are
    # compatible with means nothing without them
    if not out.get("rulesets"):
        out.pop("rulesets", None)
        out.pop("compatibleRulesets", None)
    if out.get("multiRuleset") is not True:
        out.pop("multiRuleset", None)
    if not out.get("compatibleRulesets"):
        out.pop("compatibleRulesets", None)
    for k in adv:
        if k not in META_KEYS and k.startswith("x-"):
            out[k] = adv[k]
    return out


def revision_of(adv: dict, nodes: list[dict] | tuple = ()) -> str:
    """The revision a document needs: 1.3 when a node has a sheet, 1.2 when the record uses what 1.2
    added (rulesets), else 1.1. So a file with neither is byte for byte what it was before them."""
    if any(n.get("sheet") for n in nodes):
        return M.FORMAT_REVISION
    uses = (adv.get("rulesets") or adv.get("multiRuleset") or adv.get("compatibleRulesets")
            or any(s.get("ruleset") for s in adv.get("sources") or []))
    return M.RULESETS_REVISION if uses else M.BASE_REVISION


def _later(a: str | None, b: str) -> str:
    """The later of two revisions (``1.<n>``); ``a`` when it is not one."""
    def n(r: str) -> int:
        return int(r.split(".", 1)[1])
    try:
        return a if a and n(a) >= n(b) else b
    except (ValueError, IndexError, AttributeError):
        return a or b


def normalise_document(doc: dict) -> dict:
    """The canonical form of a document: what ``dump`` would write for it."""
    adv = normalise_meta(doc["adventure"])
    need = revision_of(adv, doc.get("nodes") or [])  # it keeps the revision it states, unless it uses something newer
    out: dict[str, Any] = {"format": M.FORMAT,
                           "revision": _later(doc.get("revision"), need) if need != M.BASE_REVISION
                           else doc.get("revision") or need,
                           "adventure": adv,
                           "nodes": sorted((M.normalise_node(n) for n in doc.get("nodes", [])), key=lambda n: n["id"]),
                           "edges": sorted((M.normalise_edge(e) for e in doc.get("edges", [])), key=M.edge_sort_key)}
    if doc.get("issues"):
        out["issues"] = sorted((_issue(i) for i in doc["issues"]), key=lambda i: i["id"])
    if doc.get("edits"):
        out["edits"] = sorted((_edit(e) for e in doc["edits"]), key=lambda e: (e["ts"], e["id"]))
    return out


def _issue(i: dict) -> dict:
    return {"id": i["id"], "kind": i["kind"], "severity": i["severity"], "detail": i["detail"],
            "nodes": list(i.get("nodes", [])), "status": i.get("status", "open")}


def _edit(e: dict) -> dict:
    out = {"id": e["id"], "ts": e["ts"], "op": e["op"], "author": e.get("author", "agent"),
           "status": e.get("status", "applied"), "args": e.get("args", {}), "nodes": list(e.get("nodes", []))}
    if e.get("note"):
        out["note"] = e["note"]
    return out


def load(store: Store, doc: dict, *, validate: bool = True) -> dict[str, int]:
    """Replace everything in ``store`` with ``doc``. Returns counts."""
    if validate:
        M.validate_document(doc)
    doc = normalise_document(doc)
    with store.transaction():
        store.clear()
        adv = doc["adventure"]
        props = {"id": adv["id"], "version": adv.get("version"), "meta": _canon(adv),
                 **{f"title_{k}": v for k, v in adv["title"].items()}}
        store.run("CREATE (a:Adventure) SET a = $p", p={k: v for k, v in props.items() if v is not None})
        by_label: dict[str, list[dict]] = {}
        for n in doc["nodes"]:
            labels, p = M.flatten_node(n)
            by_label.setdefault(labels[1], []).append(p)
        for label, rows in sorted(by_label.items()):
            for i in range(0, len(rows), 500):
                store.run(f"UNWIND $rows AS r CREATE (n:Node:{label}) SET n = r", rows=rows[i:i + 500])
        by_type: dict[str, list[dict]] = {}
        for e in doc["edges"]:
            rtype, p = M.flatten_edge(e)
            by_type.setdefault(rtype, []).append({"a": e["from"], "b": e["to"], "p": p})
        for rtype, rows in sorted(by_type.items()):
            for i in range(0, len(rows), 500):
                store.run(f"""UNWIND $rows AS r MATCH (a:Node {{id: r.a}}) MATCH (b:Node {{id: r.b}})
                              CREATE (a)-[x:{rtype}]->(b) SET x = r.p""", rows=rows[i:i + 500])
        write_issues(store, doc.get("issues", []))
        for e in doc.get("edits", []):
            store.run("""CREATE (e:Edit {id: $id, ts: $ts, op: $op, author: $author, status: $status,
                                         args: $args, note: $note})
                         WITH e UNWIND $nodes AS nid MATCH (n:Node {id: nid}) CREATE (e)-[:TOUCHED]->(n)""",
                      id=e["id"], ts=e["ts"], op=e["op"], author=e["author"], status=e["status"],
                      args=_canon(e["args"]), note=e.get("note"), nodes=e["nodes"])
    return {"nodes": len(doc["nodes"]), "edges": len(doc["edges"]), "issues": len(doc.get("issues", [])),
            "edits": len(doc.get("edits", []))}


def write_issues(store: Store, issues: list[dict]) -> None:
    store.run("MATCH (i:Issue) DETACH DELETE i")
    rows = [_issue(i) for i in issues]
    if rows:
        store.run("""UNWIND $rows AS r
                     CREATE (i:Issue {id: r.id, kind: r.kind, severity: r.severity, detail: r.detail,
                                      status: r.status, nodes: r.nodes})""", rows=rows)
        store.run("""MATCH (i:Issue) UNWIND range(0, size(i.nodes) - 1) AS k
                     MATCH (n:Node {id: i.nodes[k]}) CREATE (i)-[:INVOLVES {position: k}]->(n)""")


def meta(store: Store) -> dict:
    m = store.value("MATCH (a:Adventure) RETURN a.meta")
    if not m:
        raise LookupError(f"{store.path} holds no adventure (load one with `advgraph import`)")
    return json.loads(m)


def dump(store: Store) -> dict:
    """The store as an ``ofm-adventure/1`` document."""
    nodes = [M.unflatten_node(r["p"]) for r in store.run("MATCH (n:Node) RETURN properties(n) AS p ORDER BY n.id")]
    edges = [M.unflatten_edge(r["a"], r["t"], r["b"], r["p"]) for r in store.run(
        "MATCH (a:Node)-[r]->(b:Node) RETURN a.id AS a, type(r) AS t, b.id AS b, properties(r) AS p")]
    issues = [{"id": r["id"], "kind": r["kind"], "severity": r["severity"], "detail": r["detail"],
               "nodes": r["nodes"] or [], "status": r["status"]}
              for r in store.run("MATCH (i:Issue) RETURN i.id AS id, i.kind AS kind, i.severity AS severity, "
                                 "i.detail AS detail, i.nodes AS nodes, i.status AS status ORDER BY i.id")]
    edits = [{"id": r["id"], "ts": r["ts"], "op": r["op"], "author": r["author"], "status": r["status"],
              "args": json.loads(r["args"] or "{}"), "note": r["note"], "nodes": sorted(r["nodes"])}
             for r in store.run("MATCH (e:Edit) OPTIONAL MATCH (e)-[:TOUCHED]->(n:Node) "
                                "RETURN e.id AS id, e.ts AS ts, e.op AS op, e.author AS author, e.status AS status, "
                                "e.args AS args, e.note AS note, collect(n.id) AS nodes")]
    return normalise_document({"adventure": meta(store), "nodes": nodes, "edges": edges,
                               "issues": issues, "edits": edits})


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(doc: dict, path: str | Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dumps(doc), encoding="utf-8")
    return p.stat().st_size
