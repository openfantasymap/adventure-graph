"""Collections of adventures (revision 1.4; MODEL.md §10): one book, several adventures.

A book of mission briefs, an anthology of one-shots, a campaign in chapters: one published work
holds several adventures. A **collection** names them, in order, with the page or section of the
book each comes from. It is a small manifest next to the adventures, not a graph:

    {"format": "ofm-collection/1", "revision": "1.4",
     "collection": {"id": "ember-briefings", "title": {"en": "The Ember Fleet Briefings"},
                    "kind": "anthology", "languages": ["en"], "version": "1", "tier": "entitled",
                    "sources": [{"id": "book-ember", "platform": "drivethrurpg", "productId": "drivethrurpg:5001",
                                 "workId": "work:ember-fleet-briefings", "licence": "commercial"}],
                    "rulesets": ["gmc:2d20"]},
     "adventures": [{"id": "signal-at-kestrel-deep-a1b2c3", "position": 1,
                     "title": {"en": "Signal at Kestrel Deep"},
                     "source": "book-ember", "page": 12, "pageLabel": "12", "section": "Missions > Signal at Kestrel Deep"}]}

``kind`` says how the adventures go together: ``anthology`` (independent, in any order),
``campaign`` (in order: the position is the order of play), ``series`` (released over time:
``released`` on each, a date). The collection's own record takes the adventure record's fields that
decide who opens it (``tier``, ``owner``, ``sharing``, ``sources``: :mod:`.access`'s rules, the
same function) and what it is for (``rulesets``, ``multiRuleset``: §5.1, a soft filter).

**Members are referenced, never copied**: ``adventures[].id`` is an adventure's ``adventure.id``. A
member's ``title`` is a label for lists (what the book calls it), not the adventure's own title. A
**bundle** (:func:`bundle`) is the same manifest with each member's ``ofm-adventure/1`` document
inline (``adventures[].document``): one file that travels (export, import), under the same rules
as each document in it (:func:`assert_bundle_public` refuses a public bundle of anything not open).

The checks (:func:`check`) need the members' records, which only the application that holds them
can give: ``{adventure id: adventure meta, or None when there is no such adventure}``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import model as M
from .access import (AccessDenied, Caller, authorise, commercial_sources, entitlement_key, is_public_location,
                     tier_of, validate_sources)
from .rulesets import rulesets_of, validate_rulesets

FORMAT = "ofm-collection/1"
REVISION = "1.4"
KINDS = ("anthology", "campaign", "series")
COLLECTION_KEYS = ("id", "title", "description", "kind", "version", "languages", "tier", "owner", "sharing",
                   "licence", "credits", "sources", "rulesets", "multiRuleset", "origin")
MEMBER_KEYS = ("id", "position", "title", "source", "page", "pageEnd", "pageLabel", "section", "released",
               "optional", "document")
MAX_MEMBERS = 200
DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
MANIFEST_NAME = "collection.json"

SEVERITY = {
    "collection_missing_adventure": "error",
    "collection_commercial_in_public": "error",
    "collection_member_locked": "warning",
    "collection_empty": "warning",
    "collection_member_other_ruleset": "info",
    "collection_order_gap": "info",
    "collection_unreleased": "info",
}
ABOUT = {
    "collection_missing_adventure": "an adventure the collection lists is not in the library",
    "collection_commercial_in_public": "a public collection lists an adventure that is not public, or is "
                                       "derived from a commercial book",
    "collection_member_locked": "an adventure needs a book the collection does not name: a reader who opens "
                                "the collection may not open it",
    "collection_empty": "the collection lists no adventure",
    "collection_member_other_ruleset": "an adventure for another ruleset than the collection's",
    "collection_order_gap": "a campaign's positions are not 1, 2, 3…: the order of play has a gap",
    "collection_unreleased": "a series' adventure has no release date",
}


# ------------------------------------------------------------------ shape


def _localised(v: Any) -> bool:
    return M._is_localised(v)


def validate(doc: dict) -> None:
    """Raise :class:`~.model.ModelError` listing every problem of an ``ofm-collection/1`` manifest
    (or bundle: inline documents are validated as ``ofm-adventure/1``)."""
    problems: list[str] = []
    if doc.get("format") != FORMAT:
        problems.append(f"format must be {FORMAT!r} (got {doc.get('format')!r})")
    c = doc.get("collection")
    if not isinstance(c, dict):
        raise M.ModelError(problems + ["collection is the collection's record"])
    for k in c:
        if k not in COLLECTION_KEYS and not k.startswith("x-"):
            problems.append(f"collection: unknown field {k!r}")
    if not isinstance(c.get("id"), str) or not M.ID_RE.match(c["id"]):
        problems.append("collection.id must be a slug")
    if not _localised(c.get("title")):
        problems.append("collection.title must be localised text")
    if c.get("description") is not None and not _localised(c["description"]):
        problems.append("collection.description must be localised text")
    if c.get("kind") not in KINDS:
        problems.append(f"collection.kind is one of {KINDS}")
    langs = c.get("languages") or []
    if not langs or not all(isinstance(x, str) and M.LANG_RE.match(x) for x in langs):
        problems.append("collection.languages lists two-letter language codes")
    validate_sources(c, [], problems)
    validate_rulesets(c, problems)
    if c.get("origin") is not None and not isinstance(c["origin"], dict):
        problems.append("collection.origin is an object")
    members = doc.get("adventures")
    if not isinstance(members, list):
        problems.append("adventures is a list")
        members = []
    if len(members) > MAX_MEMBERS:
        problems.append(f"a collection lists at most {MAX_MEMBERS} adventures")
    sources = {s.get("id") for s in c.get("sources") or []}
    seen: set[str] = set()
    positions: set[int] = set()
    for i, m in enumerate(members):
        where = f"adventures[{i}]"
        if not isinstance(m, dict):
            problems.append(f"{where} is an object")
            continue
        for k in m:
            if k not in MEMBER_KEYS:
                problems.append(f"{where}: unknown field {k!r}")
        aid = m.get("id")
        if not isinstance(aid, str) or not M.ID_RE.match(aid):
            problems.append(f"{where}: id is an adventure id (a slug)")
        elif aid in seen:
            problems.append(f"{where}: {aid!r} is listed twice")
        seen.add(aid)
        pos = m.get("position")
        if not isinstance(pos, int) or isinstance(pos, bool) or pos < 1:
            problems.append(f"{where}: position is a whole number from 1")
        elif pos in positions:
            problems.append(f"{where}: position {pos} is taken")
        else:
            positions.add(pos)
        if m.get("title") is not None and not _localised(m["title"]):
            problems.append(f"{where}: title must be localised text")
        if m.get("source") is not None and m["source"] not in sources:
            problems.append(f"{where}: source {m['source']!r} is not in collection.sources")
        for k in ("page", "pageEnd"):
            if m.get(k) is not None and (not isinstance(m[k], int) or isinstance(m[k], bool) or m[k] < 0):
                problems.append(f"{where}: {k} is a page index (a whole number)")
        for k in ("pageLabel", "section"):
            if m.get(k) is not None and (not isinstance(m[k], str) or len(m[k]) > 300):
                problems.append(f"{where}: {k} is text (300 characters at most)")
        if m.get("released") is not None and not (isinstance(m["released"], str) and DATE_RE.match(m["released"])):
            problems.append(f"{where}: released is a date (YYYY-MM or YYYY-MM-DD)")
        if m.get("optional") is not None and not isinstance(m["optional"], bool):
            problems.append(f"{where}: optional is true or false")
        d = m.get("document")
        if d is not None:
            try:
                M.validate_document(d)
            except M.ModelError as e:
                problems.extend(f"{where}.document: {p}" for p in e.problems)
            else:
                if (d.get("adventure") or {}).get("id") != aid:
                    problems.append(f"{where}.document is adventure {d['adventure'].get('id')!r}, not {aid!r}")
    if problems:
        raise M.ModelError(problems)


def normalise(doc: dict) -> dict:
    """The manifest as it is written: known fields only (and ``x-`` ones), members by position."""
    c = doc.get("collection") or {}
    out_c = {k: c[k] for k in COLLECTION_KEYS if c.get(k) is not None}
    if not out_c.get("rulesets"):
        out_c.pop("rulesets", None)
    if out_c.get("multiRuleset") is not True:
        out_c.pop("multiRuleset", None)
    for k in sorted(c):
        if k.startswith("x-"):
            out_c[k] = c[k]
    members = [{k: m[k] for k in MEMBER_KEYS if m.get(k) is not None} for m in doc.get("adventures") or []]
    members.sort(key=lambda m: (m.get("position") or 0, m.get("id") or ""))
    return {"format": FORMAT, "revision": REVISION, "collection": out_c, "adventures": members}


def dumps(doc: dict) -> str:
    return json.dumps(normalise(doc), ensure_ascii=False, indent=1) + "\n"


def member_ids(doc: dict) -> list[str]:
    return [m["id"] for m in normalise(doc)["adventures"]]


def renumber(members: Iterable[dict]) -> list[dict]:
    """``members`` in the order given, positions 1, 2, 3…"""
    return [{**m, "position": i} for i, m in enumerate(members, 1)]


# ------------------------------------------------------------------ who opens it


def authorise_collection(doc_or_meta: dict, caller: Caller) -> None:
    """:func:`~.access.authorise` on the collection's record: the same tiers, owner, sharing and
    sources as an adventure. Opening a collection does not open its adventures: each is checked on
    its own when it is opened."""
    meta = doc_or_meta.get("collection", doc_or_meta)
    authorise(meta, caller)


def assert_bundle_public(doc: dict) -> None:
    """Refuse a public bundle (a file for a public place) of anything not open: the collection and
    every inline document must be public and hold no commercial text."""
    from .access import assert_public

    c = doc["collection"]
    if tier_of(c) != "public" or commercial_sources(c):
        raise AccessDenied(f"collection '{c['id']}' is {tier_of(c)}: it can never be exported publicly.",
                           tier=tier_of(c))
    for m in doc.get("adventures") or []:
        if m.get("document"):
            assert_public(m["document"])


def assert_writable(doc: dict, path) -> None:
    """Refuse to write a collection that is not open content into a public location."""
    if is_public_location(path):
        try:
            assert_bundle_public(doc)
        except AccessDenied as e:
            raise AccessDenied(f"{path} is a public location: {e.reason}", tier=e.tier) from None


def write(doc: dict, path) -> str:
    """Validate and write the manifest (``assert_writable`` first). Returns the text written."""
    validate(doc)
    assert_writable(doc, path)
    text = dumps(doc)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)
    return text


def read(path) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(doc)
    return normalise(doc)


# ------------------------------------------------------------------ bundles


def bundle(doc: dict, documents: Mapping[str, dict]) -> dict:
    """The manifest with each member's document inline (``documents``: adventure id → its
    ``ofm-adventure/1`` document, as the caller may see it). A member without one stays a
    reference."""
    out = normalise(doc)
    for m in out["adventures"]:
        d = documents.get(m["id"])
        if d is not None:
            d = copy.deepcopy(d)
            d.pop("issues", None)
            d.pop("edits", None)
            m["document"] = d
    validate(out)
    return out


def unbundle(doc: dict) -> tuple[dict, dict[str, dict]]:
    """(the manifest without inline documents, {adventure id: document})."""
    validate(doc)
    out = normalise(doc)
    docs = {}
    for m in out["adventures"]:
        d = m.pop("document", None)
        if d is not None:
            docs[m["id"]] = d
    return out, docs


# ------------------------------------------------------------------ checks


def _issue_id(kind: str, ids: list[str]) -> str:
    return f"{kind}:" + hashlib.sha1("|".join(ids).encode()).hexdigest()[:10]


def _issue(kind: str, ids: list[str], detail: str) -> dict:
    return {"id": _issue_id(kind, ids), "kind": kind, "severity": SEVERITY[kind], "detail": detail,
            "adventures": ids, "status": "open"}


def _title(meta: dict | None, member: dict, lang: str) -> str:
    for t in ((member or {}).get("title"), (meta or {}).get("title")):
        if isinstance(t, dict) and t:
            return t.get(lang) or next(iter(t.values()))
    return member.get("id") or "?"


def check(doc: dict, adventures: Mapping[str, dict | None]) -> list[dict]:
    """The collection's issues, given its members' records (``{id: adventure meta | None}``; an id
    not in the mapping counts as missing). Never raises for a problem it finds: it lists it."""
    d = normalise(doc)
    c = d["collection"]
    lang = (c.get("languages") or ["en"])[0]
    out: list[dict] = []
    members = d["adventures"]
    if not members:
        out.append(_issue("collection_empty", [], "The collection lists no adventure yet."))
    public = tier_of(c) == "public"
    need = {entitlement_key(s) for s in commercial_sources(c).values()}
    rs = set(rulesets_of(c))
    for m in members:
        meta = adventures.get(m["id"])
        name = _title(meta, m, lang)
        if meta is None:
            out.append(_issue("collection_missing_adventure", [m["id"]],
                              f"“{name}” ({m['id']}) is not in the library."))
            continue
        if public and (tier_of(meta) != "public" or commercial_sources(meta)):
            out.append(_issue("collection_commercial_in_public", [m["id"]],
                              f"“{name}” is {tier_of(meta)}: a public collection lists only public adventures."))
        if tier_of(meta) == "entitled":
            more = {entitlement_key(s) for s in commercial_sources(meta).values()} - need
            if more:
                out.append(_issue("collection_member_locked", [m["id"]],
                                  f"“{name}” needs {', '.join(sorted(more))}, which the collection does not name."))
        mrs = set(rulesets_of(meta))
        if rs and mrs and not (rs & mrs) and c.get("multiRuleset") is not True \
                and not (rs & set(meta.get("compatibleRulesets") or [])):
            out.append(_issue("collection_member_other_ruleset", [m["id"]],
                              f"“{name}” is for {', '.join(sorted(mrs))}, the collection for {', '.join(sorted(rs))}."))
        if c.get("kind") == "series" and not m.get("released"):
            out.append(_issue("collection_unreleased", [m["id"]], f"“{name}” has no release date."))
    if c.get("kind") == "campaign" and members:
        got = [m["position"] for m in members]
        if got != list(range(1, len(got) + 1)):
            out.append(_issue("collection_order_gap", [m["id"] for m in members],
                              f"The campaign's positions are {got}: renumber them 1 to {len(got)}."))
    return out


def summary(issues: list[dict]) -> dict:
    by: dict[str, int] = {}
    for i in issues:
        by[i["severity"]] = by.get(i["severity"], 0) + 1
    return {"issues": len(issues), "by_severity": by, "errors": by.get("error", 0)}


def find(root, *, recursive: bool = True) -> list[Path]:
    """Manifest files under ``root``: ``collection.json`` and ``*.collection.json``."""
    root = Path(root)
    if root.is_file():
        return [root]
    pat = root.rglob if recursive else root.glob
    return sorted({*pat(MANIFEST_NAME), *pat(f"*.{MANIFEST_NAME}")})


def library_records(root) -> dict[str, dict]:
    """``{adventure id: meta}`` of the adventures under ``root`` (``adventure.json`` documents and
    ``.rl`` stores), for :func:`check` from the command line."""
    from . import interchange as I
    from .store import Store

    out: dict[str, dict] = {}
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or ".building." in p.name:
            continue
        try:
            if p.suffix == ".rl":
                st = Store(p, read_only=True)
                try:
                    meta = I.meta(st)
                finally:
                    st.close()
            elif p.suffix == ".json":
                doc = json.loads(p.read_text(encoding="utf-8"))
                if doc.get("format") != M.FORMAT:
                    continue
                meta = doc["adventure"]
            else:
                continue
        except Exception:  # noqa: BLE001 - not an adventure file
            continue
        if meta and meta.get("id"):
            out.setdefault(meta["id"], meta)
    return out
