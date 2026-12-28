"""The library API: what gm-central, AOTM's backend or a script uses. Small and meant to stay.

    from adventure_graph import api
    from adventure_graph.access import Caller

    caller = Caller.of(user="u-42", products={"drivethrurpg:999001"})   # from the entitlement broker
    adv = api.open_adventure("my.rl", caller=caller)                    # AccessDenied if not allowed
    adv.query("MATCH (s:Secret) RETURN s.id")                           # read-only Cypher
    adv.check()                                                         # issues, stored in the file
    adv.propose([{"op": "remove_node", "id": "c_beast"}], note="...")   # Rejected with evidence
    adv.render("players", fold=api.fold(entries), seat="s1")            # any renderer
    adv.export()                                                        # ofm-adventure/1 JSON

Every call goes through the caller's entitlements: :func:`open_adventure` refuses an adventure the
caller may not open, and nodes from a commercial source the caller does not hold are withheld.
When some are withheld the adventure is opened on an in-memory copy without them, read-only
(an edit then could not see the whole graph, so it is refused).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from . import checks as C
from . import edits as E
from . import interchange as I
from . import model as M
from . import tabula as T
from .access import (PUBLIC, AccessDenied, Caller, assert_public, assert_writable, authorise, entitlement_scope,
                     tier_of, visible_document)
from .render.canvas import render_canvas
from .render.common import audience_view
from .render.foundry import render_foundry
from .render.players import players_view
from .render.vault import render_vault
from .store import Store

__all__ = ["Adventure", "open_adventure", "load_document", "fold", "Caller", "AccessDenied", "Rejected",
           "entitlement_scope", "RENDERERS"]

Rejected = E.Rejected
RENDERERS = ("json", "players", "canvas", "vault", "foundry", "gm-central")


class Adventure:
    """One adventure, opened for one caller."""

    def __init__(self, store: Store, *, caller: Caller, path: str | None = None, read_only: bool = False,
                 withheld: list[str] | None = None, maps_dir: Path | None = None):
        self.store, self.caller, self.path = store, caller, path
        self.read_only = read_only
        self.withheld = withheld or []
        self.maps_dir = maps_dir

    # -------------------------------------------------------------- reading
    @property
    def meta(self) -> dict:
        return I.meta(self.store)

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def tier(self) -> str:
        return tier_of(self.meta)

    def document(self) -> dict:
        """The adventure as ``ofm-adventure/1`` (as this caller may see it)."""
        return I.dump(self.store)

    def query(self, cypher: str, params: dict | None = None, *, limit: int = 200) -> dict:
        """Read-only Cypher: ``{columns, rows, truncated}``. Writes are refused (use :meth:`propose`)."""
        return self.store.read(cypher, params, limit=limit)

    def describe(self, node_id: str, *, audience: str = "gm") -> dict:
        n = E.get_node(self.store, node_id)
        if not n:
            if node_id in self.withheld:
                raise AccessDenied(f"{node_id} comes from a commercial source this caller is not entitled to.")
            raise KeyError(f"no node {node_id!r}")
        edges = E.node_edges(self.store, node_id)
        if audience == "players":
            doc = audience_view({"adventure": self.meta, "nodes": [n] + self._neighbours(edges, node_id),
                                 "edges": edges}, "players")
            mine = next((x for x in doc["nodes"] if x["id"] == node_id), None)
            if not mine:
                return {"id": node_id, "audience": "players", "hidden": True}
            return {"audience": "players", "node": mine, "edges": doc["edges"]}
        issues = self.store.run("MATCH (i:Issue)-[:INVOLVES]->(:Node {id: $id}) RETURN i.kind AS kind, "
                                "i.severity AS severity, i.detail AS detail ORDER BY i.kind", id=node_id)
        return {"audience": "gm", "ref": M.ref(self.id, node_id), "node": n, "edges": edges, "issues": issues}

    def sheet(self, node_id: str, *, audience: str = "gm") -> dict | None:
        """The node's sheet (MODEL.md §2.4): whole for the GM; for players only one that says
        ``visibility: players`` on a node they may see at all (open, without a fold); else None."""
        n = E.get_node(self.store, node_id)
        if not n:
            if node_id in self.withheld:
                raise AccessDenied(f"{node_id} comes from a commercial source this caller is not entitled to.")
            raise KeyError(f"no node {node_id!r}")
        if audience == "gm":
            return n.get("sheet")
        view = audience_view({"adventure": self.meta, "nodes": [n], "edges": []}, "players")
        return view["nodes"][0].get("sheet") if view["nodes"] else None

    def _neighbours(self, edges: list[dict], node_id: str) -> list[dict]:
        ids = {e["from"] for e in edges} | {e["to"] for e in edges}
        return [x for x in (E.get_node(self.store, i) for i in sorted(ids - {node_id})) if x]

    def issues(self, *, kind: str | None = None, severity: str | None = None) -> list[dict]:
        return [i for i in (self.document().get("issues") or [])
                if (not kind or i["kind"] == kind) and (not severity or i["severity"] == severity)]

    # -------------------------------------------------------------- checking
    def check(self) -> dict:
        """Run every check; the issues are stored in the file (unless opened read-only)."""
        if self.read_only:
            issues = C.evaluate(self.store)
            return {**C.summary(issues), "issues_list": issues, "stored": False}
        out = C.run_checks(self.store)
        return {**out, "issues_list": self.issues(), "stored": True}

    # -------------------------------------------------------------- editing
    def propose(self, ops: list[dict], *, note: str | None = None, author: str = "agent",
                accept_warnings: bool = False) -> dict:
        """A checked edit: committed whole, or refused with the issues it would bring (:class:`Rejected`)."""
        self._writable()
        return E.propose_edit(self.store, ops, note=note, author=author, accept_warnings=accept_warnings)

    def history(self, limit: int = 50) -> list[dict]:
        return E.history(self.store, limit)

    def revert(self, edit_id: str, *, author: str = "agent", note: str | None = None) -> dict:
        self._writable()
        return E.revert(self.store, edit_id, author=author, note=note)

    def _writable(self) -> None:
        if self.read_only:
            raise E.Rejected("This adventure is open read-only"
                             + (f": {len(self.withheld)} node(s) are withheld from this caller, so an edit could "
                                "not be checked against the whole graph." if self.withheld else "."))

    # -------------------------------------------------------------- rendering
    def render(self, kind: str, *, lang: str | None = None, audience: str = "gm", fold: dict | None = None,
               seat: str | None = None, pc: str | None = None, actor_types: dict[str, str] | None = None) -> Any:
        """``json`` (the document, or the players' share of it), ``players`` (the players' view),
        ``canvas`` (JSON Canvas), ``vault`` ({path: markdown}), ``foundry`` (Adventure document),
        ``gm-central`` (its AdventureGraph JSON). Results for audience ``gm`` hold GM-only content."""
        doc = self.document()
        if kind == "json":
            return doc if audience == "gm" else audience_view(doc, "players", fold=fold, seat=seat, pc=pc)
        if kind == "players":
            return players_view(doc, fold=fold, seat=seat, lang=lang, pc=pc)
        if kind == "canvas":
            return render_canvas(doc, lang=lang, audience=audience, fold=fold, seat=seat)
        if kind == "vault":
            return render_vault(doc, lang=lang, audience=audience, fold=fold, seat=seat)
        if kind == "foundry":
            return render_foundry(doc, lang=lang, maps=self._maps(doc), gm_view=audience == "gm",
                                  actor_types=actor_types)
        if kind == "gm-central":
            from .importers.gm_central import export_gm_central
            return export_gm_central(doc)
        raise ValueError(f"unknown renderer {kind!r}; one of {RENDERERS}")

    def _maps(self, doc: dict) -> dict[str, dict]:
        out = {}
        base = self.maps_dir or (Path(self.path).parent if self.path and self.path != ":memory:" else None)
        for n in doc["nodes"]:
            for f in (n.get("data") or {}).get("files", []) if n["kind"] == "map" else []:
                if base and (base / f).exists():
                    out[f] = json.loads((base / f).read_text(encoding="utf-8"))
        return out

    def export(self, path: str | Path | None = None, *, public: bool = False) -> dict:
        """The document; with ``path`` also written there. ``public=True`` (or a path in a public
        location) refuses anything that is not open content."""
        doc = self.document()
        if public:
            assert_public(doc)
        if path is not None:
            assert_writable(doc, path)
            I.write_json(doc, path)
        return doc

    def players_view(self, *, fold: dict | None = None, seat: str | None = None, lang: str | None = None) -> dict:
        return self.render("players", fold=fold, seat=seat, lang=lang)

    def fold(self, entries: Iterable[dict], *, opened: dict | None = None) -> dict:
        return T.fold(entries, adventure=self.id, opened=opened)

    def close(self) -> None:
        self.store.close()

    def __enter__(self) -> "Adventure":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def open_adventure(path: str | Path, *, caller: Caller = PUBLIC, read_only: bool = False) -> Adventure:
    """Open a ``.rl`` file (or an ``ofm-adventure/1`` ``.json`` file, in memory) for ``caller``."""
    p = Path(path)
    if p.suffix == ".json":
        return load_document(I.read_json(p), caller=caller, maps_dir=p.parent)
    if not p.exists():
        raise FileNotFoundError(f"{p} does not exist (create it with `advgraph import`)")
    probe = Store(p, read_only=True)
    try:
        doc = I.dump(probe)
    finally:
        probe.close()
    visible, withheld = visible_document(doc, caller)
    if withheld:
        mem = Store(":memory:")
        I.load(mem, visible, validate=False)
        return Adventure(mem, caller=caller, path=str(p), read_only=True, withheld=withheld, maps_dir=p.parent)
    return Adventure(Store(p, read_only=read_only), caller=caller, path=str(p), read_only=read_only,
                     maps_dir=p.parent)


def load_document(doc: dict, *, caller: Caller = PUBLIC, path: str | Path | None = None,
                  maps_dir: Path | None = None) -> Adventure:
    """A document opened in memory (or written to ``path`` as a new ``.rl``)."""
    M.validate_document(doc)
    authorise(doc["adventure"], caller)
    visible, withheld = visible_document(doc, caller)
    store = Store(path or ":memory:")
    I.load(store, visible)
    return Adventure(store, caller=caller, path=str(path) if path else None, withheld=withheld,
                     read_only=bool(withheld), maps_dir=maps_dir)


def fold(entries: Iterable[dict], *, adventure: str | None = None, opened: dict | None = None) -> dict:
    """Fold a Tabula party log into node states (see :mod:`.tabula`)."""
    return T.fold(entries, adventure=adventure, opened=opened)
