"""Templates: ``ofm-adventure/1`` skeletons a GM copies into an adventure of their own.

Each template is a JSON file next to this module, original and dedicated to the public domain
(CC0 1.0), in English and Italian. Names in [brackets], on nodes tagged ``placeholder``, are what
the GM replaces; the checks pass on every template as it is (tests/test_templates.py).

=================  ================================================================================
id                 what it is
=================  ================================================================================
mystery            3 secrets x 3 clues across 3 scenes and 2 NPCs (the three clue rule)
heist              a target, crew roles (pregens), three obstacles, two complications, the getaway
tavern-evening     an evening at an inn: keeper, regulars, rumours as clues, the undercurrent
                   (shaped like an OpenIzakaya module: the evening is an act, beats are scenes)
dungeon-delve      five rooms as locations; two locks as scenes that ``require`` their keys
=================  ================================================================================

    from adventure_graph import templates
    templates.list_templates()                       # [{id, title, description, languages, ...}]
    doc = templates.instantiate("mystery", adventure_id="my-case", owner="u-42", title="The Drowned Bell")

A template's ``adventure["x-template"]`` says which template it is; :func:`instantiate` drops it
and records ``adventure.origin = {"template": id, "version": ...}`` instead.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import interchange as I
from .. import model as M

DIR = Path(__file__).parent
PLACEHOLDER = "placeholder"


@lru_cache(maxsize=None)
def _read(template_id: str) -> dict:
    p = DIR / f"{template_id}.json"
    if not M.ID_RE.match(template_id or "") or not p.is_file():
        raise KeyError(f"no template {template_id!r}; one of {ids()}")
    return json.loads(p.read_text(encoding="utf-8"))


def ids() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.json"))


def load(template_id: str) -> dict:
    """The template as a document (a copy: change it freely)."""
    return copy.deepcopy(_read(template_id))


def list_templates() -> list[dict[str, Any]]:
    out = []
    for tid in ids():
        a = _read(tid)["adventure"]
        t = a.get("x-template") or {}
        out.append({"id": tid, "adventureId": a["id"], "title": a["title"], "description": a.get("description") or {},
                    "languages": a.get("languages") or [], "licence": a.get("licence"), "version": t.get("version"),
                    "about": t.get("about") or {}, "nodes": len(_read(tid)["nodes"]), "edges": len(_read(tid)["edges"])})
    return out


def instantiate(template: str | dict, *, adventure_id: str, owner: str | None = None, title: str | None = None,
                lang: str | None = None, tier: str | None = None) -> dict:
    """A new adventure from a template (an id, or a template document): its own id, owner and title.

    ``tier`` defaults to ``private`` with an owner, ``public`` without. ``lang`` (one of the template's
    languages, or a new one) becomes the adventure's first language; ``title`` is set in that language.
    """
    doc = load(template) if isinstance(template, str) else copy.deepcopy(template)
    if not M.ID_RE.match(adventure_id or ""):
        raise ValueError(f"adventure id {adventure_id!r} must be a slug")
    a = doc["adventure"]
    t = a.pop("x-template", None) or {}
    langs = list(a.get("languages") or ["en"])
    if lang:
        if not M.LANG_RE.match(lang):
            raise ValueError(f"language {lang!r} must be a two-letter code")
        langs = [lang] + [x for x in langs if x != lang]
    a["languages"] = langs
    a["id"] = adventure_id
    if title:
        a["title"] = {**a.get("title", {}), langs[0]: title}
    a["tier"] = tier or ("private" if owner else "public")
    if owner:
        a["owner"] = owner
    else:
        a.pop("owner", None)
    a["version"] = "1"
    a["origin"] = {"template": t.get("id") or (template if isinstance(template, str) else None),
                   "version": t.get("version")}
    a["origin"] = {k: v for k, v in a["origin"].items() if v}
    doc.pop("issues", None)
    doc.pop("edits", None)
    doc = I.normalise_document(doc)
    M.validate_document(doc)
    return doc
