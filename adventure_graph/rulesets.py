"""The rulesets an adventure is written for (revision 1.2; MODEL.md §5.1).

An adventure may name its **rulesets**: ``adventure.rulesets = ["dnd-5.2", ...]``. The first is its
main ruleset, the others are additional. An adventure without the field is for **any ruleset**
(system-neutral), which is what every adventure was before 1.2.

The ids are the application's: this library gives them no meaning. gm-central's are Tabula's system
model ids (``dnd-5.2``, ``blades``), ``aotm:<slug>`` and ``gmc:<slug>``.

``rulesets`` is not ``systems``. ``adventure.systems`` lists the **rules-content packs** the
adventure's own rules nodes use (``srd-5.2.1``: what a ``check`` or ``statblock`` node names in
``system``, MODEL.md §2.2); it says where optional rules text comes from. ``rulesets`` says which
game the adventure is prepared for, and so which books are offered while writing it. An adventure
may have either, both or neither: The Crooked Milestone has ``systems: ["srd-5.2.1"]`` (optional
checks) and no ``rulesets`` (it plays at any table).

A source may say which ruleset its book belongs to (``sources[].ruleset``), and the adventure which
rulesets its own may also use books of (``compatibleRulesets``: one step, directional). Both are
written by the application that knows the rulesets (gm-central keeps them current); the library
only compares them. That is enough for one check, :func:`other_ruleset_sources`: a book from
another ruleset. It is a note (severity ``info``), never an error: nothing here refuses a source
because of its ruleset, and ``multiRuleset: true`` (a table that mixes rulesets on purpose) turns
the note off.
"""

from __future__ import annotations

import re

# An application's ruleset id: a Tabula model id (dnd-5.2), or a namespaced one (aotm:coc7, gmc:savage-worlds).
RULESET_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}(?::[a-z0-9][a-z0-9_.-]{0,40})?$")
MAX_RULESETS = 12


def rulesets_of(adv: dict) -> list[str]:
    """The adventure's rulesets, the main one first; ``[]``: any ruleset."""
    return [r for r in adv.get("rulesets") or [] if isinstance(r, str)]


def main_ruleset(adv: dict) -> str | None:
    rs = rulesets_of(adv)
    return rs[0] if rs else None


def is_multi(adv: dict) -> bool:
    """The GM said this adventure mixes rulesets on purpose."""
    return adv.get("multiRuleset") is True


def accepted(adv: dict) -> frozenset[str] | None:
    """The rulesets whose books belong in this adventure: its own and the ones they are compatible
    with. ``None``: every ruleset (no ruleset set, or ``multiRuleset``)."""
    rs = rulesets_of(adv)
    if not rs or is_multi(adv):
        return None
    return frozenset(rs) | frozenset(r for r in adv.get("compatibleRulesets") or [] if isinstance(r, str))


def other_ruleset_sources(adv: dict) -> dict[str, dict]:
    """The sources (cited or derived) whose book belongs to a ruleset that is neither one of the
    adventure's nor compatible with them. Empty when the adventure has no ruleset, when it is
    ``multiRuleset``, and for every source that names no ruleset."""
    ok = accepted(adv)
    if ok is None:
        return {}
    return {s["id"]: s for s in adv.get("sources") or [] if s.get("ruleset") and s["ruleset"] not in ok}


def _ids(where: str, v, problems: list[str]) -> None:
    if not isinstance(v, list) or not all(isinstance(x, str) and RULESET_RE.match(x) for x in v):
        problems.append(f"{where} lists ruleset ids (e.g. 'dnd-5.2', 'aotm:coc7', 'gmc:savage-worlds')")
    elif len(set(v)) != len(v):
        problems.append(f"{where} names a ruleset twice")
    elif len(v) > MAX_RULESETS:
        problems.append(f"{where} lists at most {MAX_RULESETS} rulesets")


def validate_rulesets(adv: dict, problems: list[str]) -> None:
    for key in ("rulesets", "compatibleRulesets"):
        if adv.get(key) is not None:
            _ids(f"adventure.{key}", adv[key], problems)
    if adv.get("multiRuleset") is not None and not isinstance(adv["multiRuleset"], bool):
        problems.append("adventure.multiRuleset is true or false")
    for s in adv.get("sources") or []:
        r = s.get("ruleset")
        if r is not None and not (isinstance(r, str) and RULESET_RE.match(r)):
            problems.append(f"source {s.get('id')!r}: ruleset is a ruleset id")
