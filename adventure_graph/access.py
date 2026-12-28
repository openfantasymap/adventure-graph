"""Who may open what: visibility tiers, sources, and the caller's entitlements.

An adventure has a **tier** (``adventure.tier``):

- ``public``: open content only (CC BY, CC0, an SRD). Anyone may read, render and publish it.
- ``private``: the owner's own work. Only its owner (``adventure.owner``) may open it.
- ``entitled``: derived from a commercial product (a bought adventure or rulebook). Only a caller
  whose entitlements include every commercial product the adventure is built on may open it.

Every published work an adventure draws on is a **source** (``adventure.sources``)::

    {"id": "lantern-heist", "platform": "drivethrurpg" | "itchio" | "open" | "own",
     "productId": "drivethrurpg:999001", "packId": "fictive-lantern-heist", "title": ..., "publisher": ...,
     "licence": "open" | "commercial", "url": ..., "use": "derived" | "reference"}

``productId`` is the marketplace's id, namespaced by platform; ``packId`` the OnToRag pack built
from it (one pack per source book), so the GM view can link a node to its passage. A node names
its source in ``provenance.source`` (and the passage in page/pageLabel/section/chunk).

``workId`` (optional) names the **work** the listing belongs to: the book itself, sold on one store or
several (the core on DriveThruRPG, the same PDF on itch.io). When a source names a work, holding the
work opens it (the application puts the works a caller holds among ``Caller.products``, next to the
productIds); a source with a productId only is checked against that productId, as before. Works are
never closed over relations (an expansion does not grant its core book).

``use`` says what the adventure takes from the source. ``derived`` (the default): it holds text
made from it, so a commercial one makes the adventure ``entitled``. ``reference``: it only **cites**
it (a book, a page, a section; "see p. 42"), with no text of it in its nodes. A reference copies
nothing, so it is allowed anywhere, a public adventure too, and opens for everyone: what a
reader without the book cannot see is the book itself (its passages), which is the application's
to withhold. A node citing a reference whose own provenance says ``licence: commercial`` is
derived text all the same (rule 5).

The rules, applied by :func:`authorise` before anything is read:

1. A graph with any commercial source it is **derived** from is never ``public``; its tier defaults
   to ``entitled``. A commercial **reference** changes nothing (it is not "commercial content").
2. ``entitled``: the caller must hold every commercial source's productId (all of them: holding a
   supplement does not grant its core book, as in OnToRag, and nothing is closed over ``requires``).
3. ``private``: the caller must be the owner. Nodes of a commercial source the owner does not
   hold are withheld (rule 4), the rest of the owner's own graph opens.
   ``entitled`` is **personal use**: marketplaces such as DriveThruRPG let a user's purchases be
   read through their API for that user's own use. A graph or index derived from a product serves
   the user who bought it (``adventure.owner``, ``sharing: personal``, the default). With
   ``sharing: verified-owners`` it may also be opened by other users whose own purchase of every
   commercial source is verified; never by anyone else.
4. Node level: a node whose ``provenance.source`` is a commercial source the caller does not hold
   is withheld from every read, render and export (:func:`visible_document`).
5. A public export refuses a graph that is not ``public``, or that holds commercial-sourced nodes.

The caller's entitlements always come from the application in front (gm-central, the
entitlement broker, which verified the purchase with the marketplace). An MCP client or a
browser never chooses them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

TIERS = ("public", "private", "entitled")
SHARING = ("personal", "verified-owners")
PLATFORMS = ("drivethrurpg", "itchio", "open", "own")
SOURCE_KEYS = ("id", "platform", "productId", "packId", "title", "publisher", "licence", "url", "dataset",
               "datasetVisibility", "use", "workId", "ruleset")
USES = ("derived", "reference")
DATASET_VISIBILITY = ("private", "public", "unknown")
# A directory tree holding this file is a public location: nothing private, entitled or
# commercial-sourced is ever written under it (this repository has one at its root).
PUBLIC_MARKER = ".adventure-graph-public"


class AccessDenied(PermissionError):
    """The caller may not open this adventure (or this node). ``missing`` lists what they lack."""

    def __init__(self, reason: str, *, missing: Iterable[str] = (), tier: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.missing = sorted(missing)
        self.tier = tier

    def as_dict(self) -> dict:
        return {"error": "access_denied", "reason": self.reason, "tier": self.tier, "missing": self.missing}


@dataclass(frozen=True)
class Caller:
    """Who is asking, as the application in front vouches for it.

    ``products``: marketplace productIds the caller holds, verified by the broker.
    ``user``: the caller's account id (for ``private`` adventures).
    """

    user: str | None = None
    products: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def of(cls, user: str | None = None, products: Iterable[str] = ()) -> "Caller":
        return cls(user=user, products=frozenset(p for p in products if p))

    @classmethod
    def anonymous(cls) -> "Caller":
        return cls()


PUBLIC = Caller.anonymous()


def tier_of(adv: dict) -> str:
    if adv.get("tier"):
        return adv["tier"]
    return "entitled" if commercial_sources(adv) else "public"


def use_of(source: dict) -> str:
    return source.get("use") or "derived"


def commercial_sources(adv: dict) -> dict[str, dict]:
    """The commercial sources the adventure holds text from (``use: derived``, the default): the
    ones that decide its tier, who opens it and which nodes are withheld."""
    return {s["id"]: s for s in adv.get("sources") or []
            if s.get("licence") == "commercial" and use_of(s) == "derived"}


def entitlement_key(source: dict) -> str:
    """What a caller must hold to open a commercial source: its work when it names one, else its
    productId."""
    return source.get("workId") or source["productId"]


def referenced_sources(adv: dict) -> dict[str, dict]:
    """The commercial sources the adventure only cites (``use: reference``): no text of theirs."""
    return {s["id"]: s for s in adv.get("sources") or []
            if s.get("licence") == "commercial" and use_of(s) == "reference"}


def validate_sources(adv: dict, nodes: list[dict], problems: list[str]) -> None:
    tier = adv.get("tier")
    if tier is not None and tier not in TIERS:
        problems.append(f"adventure.tier is one of {TIERS}")
    ids = set()
    for s in adv.get("sources") or []:
        where = f"source {s.get('id')!r}"
        for k in s:
            if k not in SOURCE_KEYS:
                problems.append(f"{where}: unknown field {k!r}")
        if not s.get("id") or s["id"] in ids:
            problems.append(f"{where}: every source needs a unique id")
        ids.add(s.get("id"))
        if s.get("platform") not in PLATFORMS:
            problems.append(f"{where}: platform is one of {PLATFORMS}")
        if s.get("licence") not in ("open", "commercial"):
            problems.append(f"{where}: licence is open or commercial")
        if s.get("licence") == "commercial" and not s.get("productId"):
            problems.append(f"{where}: a commercial source needs its marketplace productId")
        if s.get("workId") is not None and not (isinstance(s["workId"], str) and s["workId"].startswith("work:")):
            problems.append(f"{where}: workId is 'work:<slug>'")
        if s.get("use") is not None and s["use"] not in USES:
            problems.append(f"{where}: use is one of {USES}")
        if s.get("datasetVisibility") is not None and s["datasetVisibility"] not in DATASET_VISIBILITY:
            problems.append(f"{where}: datasetVisibility is one of {DATASET_VISIBILITY}")
    if commercial_sources(adv) and tier == "public":
        problems.append("adventure.tier is 'public' but the adventure is derived from a commercial source: "
                        "a graph derived from a commercial product is 'entitled' (or 'private'); "
                        "a source it only cites is `use: reference`")
    if adv.get("sharing") is not None and adv["sharing"] not in SHARING:
        problems.append(f"adventure.sharing is one of {SHARING}")
    if tier == "private" and not adv.get("owner"):
        problems.append("a private adventure needs adventure.owner")
    for n in nodes:
        src = (n.get("provenance") or {}).get("source")
        if src and src not in ids:
            problems.append(f"node {n.get('id')!r}: provenance.source {src!r} is not in adventure.sources")


def authorise(adv: dict, caller: Caller) -> None:
    """Raise :class:`AccessDenied` unless ``caller`` may open the adventure at all."""
    tier = tier_of(adv)
    title = (adv.get("title") or {}).get("en") or adv.get("id")
    if tier == "private" and caller.user != adv.get("owner"):
        raise AccessDenied(f"'{title}' is private to its owner.", tier=tier)
    if tier == "entitled" and adv.get("owner") and adv.get("sharing", "personal") == "personal" \
            and caller.user != adv["owner"]:
        raise AccessDenied(f"'{title}' is derived from a purchased product for its owner's personal use; it is "
                           f"not shared (sharing: personal).", tier=tier)
    need = {entitlement_key(s) for s in commercial_sources(adv).values()}
    if tier == "entitled" and need - caller.products:
        missing = need - caller.products
        names = ", ".join(sorted(f"{s.get('title') or s['id']} ({entitlement_key(s)})"
                                 for s in commercial_sources(adv).values() if entitlement_key(s) in missing))
        raise AccessDenied(f"'{title}' is derived from commercial content the caller is not entitled to: "
                           f"{names}. The purchase must be verified by the platform first.",
                           missing=missing, tier=tier)


def withheld_sources(adv: dict, caller: Caller) -> set[str]:
    """Source ids whose nodes the caller may not see."""
    return {sid for sid, s in commercial_sources(adv).items() if entitlement_key(s) not in caller.products}


def visible_document(doc: dict, caller: Caller) -> tuple[dict, list[str]]:
    """``doc`` as the caller may see it: (the document, ids of withheld nodes). Raises if the caller
    may not open it at all."""
    authorise(doc["adventure"], caller)
    hide = withheld_sources(doc["adventure"], caller)
    if not hide:
        return doc, []
    gone = {n["id"] for n in doc["nodes"] if (n.get("provenance") or {}).get("source") in hide}
    out = dict(doc)
    out["nodes"] = [n for n in doc["nodes"] if n["id"] not in gone]
    out["edges"] = [e for e in doc["edges"] if e["from"] not in gone and e["to"] not in gone]
    if doc.get("issues"):
        out["issues"] = [i for i in doc["issues"] if not set(i.get("nodes", [])) & gone]
    if doc.get("edits"):
        out["edits"] = [e for e in doc["edits"] if not set(e.get("nodes", [])) & gone]
    return out, sorted(gone)


def assert_public(doc: dict) -> None:
    """Refuse a public export (a file for a public repository, a public URL) of anything not open."""
    adv = doc["adventure"]
    if tier_of(adv) != "public":
        raise AccessDenied(f"'{adv['id']}' is {tier_of(adv)}: it can never be exported publicly.", tier=tier_of(adv))
    commercial = commercial_sources(adv)
    bad = [n["id"] for n in doc["nodes"] if (n.get("provenance") or {}).get("source") in commercial
           or (n.get("provenance") or {}).get("licence") == "commercial"]
    if commercial or bad:
        raise AccessDenied("A public export cannot hold commercial content: "
                           + ", ".join(sorted(commercial) + bad), tier="public")


def is_public_location(path) -> bool:
    """True if ``path`` lies in a tree marked public (a :data:`PUBLIC_MARKER` file in it or above it)."""
    from pathlib import Path
    p = Path(path).resolve()
    for d in [p, *p.parents]:
        if (d / PUBLIC_MARKER).exists():
            return True
    return False


def assert_writable(doc: dict, path) -> None:
    """Refuse to write anything that is not open content into a public location."""
    if is_public_location(path):
        try:
            assert_public(doc)
        except AccessDenied as e:
            raise AccessDenied(f"{path} is a public location ({PUBLIC_MARKER}): {e.reason}", tier=e.tier) from None


# ------------------------------------------------------ the broker's helper --


def entitlement_scope(products: Iterable[str], *, user: str | None = None, packs: dict[str, list[str]] | None = None,
                      adventures: Iterable[dict] = ()) -> dict[str, Any]:
    """What a user's verified purchases open: the OnToRag pack scope and the adventure graphs.

    ``packs``: productId -> OnToRag pack ids (the dataset's ``composition.registry``, by product).
    ``adventures``: adventure records (``{"id", "path"?, "adventure": meta}`` or bare meta dicts).
    Packs are never closed over ``requires``: holding a supplement does not grant its core book.
    """
    held = frozenset(products)
    scope = sorted({pid for p in held for pid in (packs or {}).get(p, [])})
    caller = Caller.of(user=user, products=held)
    can, cannot = [], []
    for rec in adventures:
        meta = rec.get("adventure", rec)
        entry = {"id": meta["id"], **({"path": rec["path"]} if rec.get("path") else {}), "tier": tier_of(meta)}
        try:
            authorise(meta, caller)
            can.append(entry)
        except AccessDenied as e:
            cannot.append({**entry, "missing": e.missing})
    return {"products": sorted(held), "scope": scope, "close_over_requires": False,
            "adventures": can, "locked": cannot}
