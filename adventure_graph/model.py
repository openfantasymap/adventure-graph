"""The adventure graph model: kinds, relationship types, and the two shapes a node takes.

A node has two shapes:

- **the interchange shape** (``ofm-adventure/1`` JSON): nested and readable, with localised text
  as ``{"en": ..., "it": ...}`` and GM-only fields kept apart under ``gm``;
- **the store shape** (a Relate node): flat properties Cypher can read, ``name_en``,
  ``d_role_it``, ``gm_wants_en``.

:func:`flatten_node` and :func:`unflatten_node` turn one into the other without loss. The rule
that makes it unambiguous: field keys are ``[a-z][a-zA-Z0-9]*`` (no underscores), so in a store
property ``<ns>_<key>[_<lang>]`` the namespace, the key and the language never run together.

See docs/MODEL.md for what every kind and relationship means.
"""

from __future__ import annotations

import json
import re
from typing import Any

FORMAT = "ofm-adventure/1"
FORMAT_REVISION = "1.3"  # 1.1: the honour kind; 1.2: adventure.rulesets, multiRuleset (MODEL.md §5.1);
                         # 1.3: a sheet on npc and pregen nodes (MODEL.md §2.4)
RULESETS_REVISION = "1.2"  # what a document with rulesets and no sheet says
BASE_REVISION = "1.1"    # what a document that uses nothing newer says (interchange.revision_of)

# kind -> Relate label. Every adventure node also carries the label :Node.
KINDS: dict[str, str] = {
    "act": "Act",
    "scene": "Scene",
    "location": "Location",
    "npc": "NPC",
    "faction": "Faction",
    "clue": "Clue",
    "secret": "Secret",
    "item": "Item",
    "handout": "Handout",
    "map": "Map",
    "pregen": "Pregen",
    "hook": "Hook",
    "lever": "Lever",
    "clock": "Clock",
    "tracker": "Tracker",
    "asset": "Asset",
    "honour": "Honour",          # 1.1: an honour the GM may give the players at the end (MODEL.md §2.3)
    # system-specific: every one of these names its rules system in `system`
    "ruleset": "Ruleset",
    "check": "Check",
    "statblock": "Statblock",
}
SYSTEM_KINDS = frozenset({"ruleset", "check", "statblock"})
PLAYED_KINDS = frozenset({"act", "scene"})  # what "reachable" is about

# relationship types (interchange, lower case) -> Relate type (upper case)
RELS: dict[str, str] = {r: r.upper() for r in (
    "leads_to",     # flow: scene/act -> scene/act; clue/hook -> scene/location/item (what it opens)
    "reveals",      # scene/check/npc/handout/item -> clue/secret/handout/item: where players can learn it
    "points_to",    # clue/handout/item/check -> secret: the clue leads to that conclusion
    "knows",        # npc/faction -> clue/secret
    "hides",        # npc/faction -> secret: what they keep
    "is_in",        # anything placed -> location
    "appears_in",   # npc/faction/item -> scene/act
    "part_of",      # scene -> act, scene -> scene, secret -> secret, location -> location
    "member_of",    # npc -> faction
    "offers",       # npc/scene/location -> hook/lever
    "has",          # npc/faction/location -> item
    "given_to",     # handout/item -> pregen (one character), or the table
    "hands_out",    # scene/act -> handout: when it is given
    "requires",     # scene/hook -> clue/item: what must be found first
    "depicts",      # map/asset -> location/scene
    "uses_stats",   # npc -> statblock
    "at",           # check -> scene
    "in_rules",     # check/statblock -> ruleset
    "attached_to",  # clock/tracker/asset -> any node (gm-central's attached clocks, trackers, files)
    "relates_to",   # anything -> anything; `data.relation` says how (allies, rivals, kin...)
)}

VISIBILITY = ("gm", "players", "pcs")
DISCLOSURE = ("open", "revealed")
NAMESPACES = ("d", "gm", "play", "prov")  # data, GM-only, play-state snapshot, provenance
CORE = ("id", "kind", "visibility", "visible_to", "disclosure", "system", "tags")

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
KIND_RE = re.compile(r"^[a-z][a-z0-9]*$")
REL_RE = re.compile(r"^[a-z][a-z_]*[a-z]$")
KEY_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")
LANG_RE = re.compile(r"^[a-z]{2}$")
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
REF_RE = re.compile(r"^adv:([a-z0-9][a-z0-9._-]*)(?:@([A-Za-z0-9.+-]+))?/([a-z0-9][a-z0-9._-]*)$")


class ModelError(ValueError):
    """The JSON does not follow the model; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems[:8]) + (f" (+{len(problems) - 8} more)" if len(problems) > 8 else ""))
        self.problems = problems


def label_of(kind: str) -> str:
    return KINDS.get(kind) or kind.capitalize()


def rel_of(rtype: str) -> str:
    return RELS.get(rtype) or rtype.upper()


def kind_of_label(label: str) -> str:
    for k, v in KINDS.items():
        if v == label:
            return k
    return label.lower()


# ------------------------------------------------------------------ refs ---


def ref(adventure: str, node: str, version: str | None = None) -> str:
    """The id a Tabula entry cites: ``adv:<adventure>/<node>`` (or ``adv:<adventure>@<version>/<node>``)."""
    return f"adv:{adventure}{'@' + version if version else ''}/{node}"


def parse_ref(s: str) -> dict | None:
    m = REF_RE.match(s or "")
    return {"adventure": m.group(1), "version": m.group(2), "node": m.group(3)} if m else None


def wikilinks(text: str) -> list[str]:
    """Node ids linked from text as ``[[id]]`` or ``[[id|shown]]``."""
    return [m.group(1).strip() for m in WIKILINK_RE.finditer(text or "")]


# ------------------------------------------------------------- values ------


def _is_scalar(v: Any) -> bool:
    return isinstance(v, (str, bool, int, float)) and not (isinstance(v, float) and v != v)


def _is_localised(v: Any, langs: set[str] | None = None) -> bool:
    return (isinstance(v, dict) and bool(v) and all(isinstance(k, str) and LANG_RE.match(k) for k in v)
            and all(isinstance(x, str) for x in v.values()))


def _check_value(where: str, v: Any, problems: list[str]) -> None:
    if _is_scalar(v) or _is_localised(v):
        return
    if isinstance(v, list) and all(_is_scalar(x) for x in v):
        if len({type(x) for x in v}) > 1:
            problems.append(f"{where}: a list must hold one type of value")
        return
    problems.append(f"{where}: values are text, numbers, booleans, lists of those, or localised text {{en, it}}")


def _flat_fields(ns: str, fields: dict, out: dict) -> None:
    for key, v in fields.items():
        if isinstance(v, dict):
            for lang, s in v.items():
                out[f"{ns}_{key}_{lang}"] = s
        else:
            out[f"{ns}_{key}"] = v


def _unflat_field(rest: str, value: Any, into: dict) -> None:
    key, _, lang = rest.partition("_")
    if lang:
        into.setdefault(key, {})[lang] = value
    else:
        into[key] = value


# --------------------------------------------------------------- nodes -----

NODE_FIELDS = ("id", "kind", "name", "text", "visibility", "visible_to", "disclosure", "system", "tags",
               "layout", "data", "gm", "play", "sheet", "provenance")
EDGE_FIELDS = ("id", "from", "type", "to", "visibility", "data", "gm", "play")
# provenance: `origin` is where in the input a node came from (a file and a JSON path); `source` names
# one of adventure.sources (the published work, orp:Source); page/pageEnd/pageLabel/section/chunk
# locate the passage (orp:Mention with orp:PageSelector / orp:SectionSelector, orp:inChunk).
PROVENANCE_KEYS = ("origin", "source", "credit", "licence", "url", "changes",
                   "page", "pageEnd", "pageLabel", "section", "chunk")
PROVENANCE_INTS = ("page", "pageEnd")

# -------------------------------------------------------------- sheets -----
# 1.3: a character sheet on an npc or a pregen node (MODEL.md §2.4). The library knows its shape
# and its bounds, never its format: `data` is the application's raw sheet JSON, kept as it is.

SHEET_KINDS = frozenset({"npc", "pregen"})
SHEET_FIELDS = ("ruleset", "template", "visibility", "public", "data")
SHEET_VISIBILITY = ("gm", "players")
SHEET_MAX_BYTES = 256 * 1024     # of `data`, as canonical JSON in UTF-8
SHEET_MAX_DEPTH = 32
SHEET_MAX_PUBLIC = 32
TEMPLATE_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
PUBLIC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
SHEET_RULESET_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}(?::[a-z0-9][a-z0-9_.-]{0,40})?$")  # rulesets.RULESET_RE


def sheet_default_visibility(kind: str) -> str:
    """An NPC's sheet is the GM's unless said otherwise; a pregen's is for the players."""
    return "players" if kind == "pregen" else "gm"


def sheet_visibility(n: dict) -> str | None:
    """``gm`` or ``players`` for a node with a sheet, None without one."""
    s = n.get("sheet")
    if not isinstance(s, dict):
        return None
    return s.get("visibility") or sheet_default_visibility(n.get("kind", ""))


def players_sheet(n: dict) -> dict | None:
    """The node's sheet as players may have it (when ``sheet.visibility`` is ``players``), without
    the card's ``public`` list; None for a GM-only sheet. The node itself must be visible to them:
    that is the caller's to check (``render.common.audience_view`` does)."""
    if sheet_visibility(n) != "players":
        return None
    s = n["sheet"]
    return {k: s[k] for k in ("ruleset", "template", "visibility", "data") if k in s}


def _canon_json(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _json_depth(v: Any, limit: int, d: int = 1) -> bool:
    """True when ``v`` nests no deeper than ``limit`` and holds only JSON values with string keys."""
    if d > limit:
        return False
    if isinstance(v, dict):
        return all(isinstance(k, str) and _json_depth(x, limit, d + 1) for k, x in v.items())
    if isinstance(v, list):
        return all(_json_depth(x, limit, d + 1) for x in v)
    return v is None or isinstance(v, (str, bool, int, float))


def normalise_sheet(s: dict, kind: str) -> dict:
    """A sheet in canonical order, its visibility written out, ``data`` with sorted keys."""
    out: dict[str, Any] = {}
    if s.get("ruleset"):
        out["ruleset"] = s["ruleset"]
    out["template"] = s.get("template")
    out["visibility"] = s.get("visibility") or sheet_default_visibility(kind)
    if s.get("public"):
        out["public"] = sorted(set(s["public"]))
    out["data"] = json.loads(_canon_json(s.get("data") or {}))
    return out


def validate_sheet(where: str, kind: Any, s: Any, problems: list[str]) -> None:
    """The shape and the bounds only: an object ``{ruleset?, template, visibility?, public?, data}``
    on an npc or a pregen. Which templates exist, and whether one fits a ruleset, is the
    application's to say."""
    if kind not in SHEET_KINDS:
        problems.append(f"{where}: only an npc or a pregen has a sheet")
        return
    if not isinstance(s, dict):
        problems.append(f"{where}: sheet is an object {{ruleset, template, data}}")
        return
    for k in s:
        if k not in SHEET_FIELDS:
            problems.append(f"{where}: sheet has no field {k!r} (ruleset, template, visibility, public, data)")
    if not isinstance(s.get("template"), str) or not TEMPLATE_RE.match(s["template"]):
        problems.append(f"{where}: sheet.template names the application's sheet template (a slug, or 'essential')")
    if s.get("ruleset") is not None and not (isinstance(s["ruleset"], str) and SHEET_RULESET_RE.match(s["ruleset"])):
        problems.append(f"{where}: sheet.ruleset is a ruleset id")
    if s.get("visibility") is not None and s["visibility"] not in SHEET_VISIBILITY:
        problems.append(f"{where}: sheet.visibility is one of {SHEET_VISIBILITY}")
    pub = s.get("public")
    if pub is not None:
        if (not isinstance(pub, list) or len(pub) > SHEET_MAX_PUBLIC or len(set(map(str, pub))) != len(pub)
                or not all(isinstance(x, str) and PUBLIC_RE.match(x) for x in pub)):
            problems.append(f"{where}: sheet.public lists at most {SHEET_MAX_PUBLIC} field names, each once")
    data = s.get("data")
    if not isinstance(data, dict):
        problems.append(f"{where}: sheet.data is an object (the raw sheet, in its template's format)")
        return
    if not _json_depth(data, SHEET_MAX_DEPTH):
        problems.append(f"{where}: sheet.data is plain JSON, nested at most {SHEET_MAX_DEPTH} deep")
        return
    try:
        size = len(_canon_json(data).encode("utf-8"))
    except ValueError:
        problems.append(f"{where}: sheet.data is plain JSON (no NaN or Infinity)")
        return
    if size > SHEET_MAX_BYTES:
        problems.append(f"{where}: sheet.data is {size} bytes; a sheet holds at most {SHEET_MAX_BYTES} "
                        f"(keep pictures as links)")


def sheet_strings(s: dict | None) -> list[str]:
    """Every string in a sheet's data (values and keys are not told apart: values only)."""
    out: list[str] = []

    def walk(v: Any) -> None:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk((s or {}).get("data"))
    return out


def normalise_node(n: dict) -> dict:
    """A node in canonical interchange order, with defaults written out and empty parts dropped."""
    out: dict[str, Any] = {"id": n["id"], "kind": n["kind"], "name": dict(sorted(n.get("name", {}).items()))}
    if n.get("text"):
        out["text"] = dict(sorted(n["text"].items()))
    out["visibility"] = n.get("visibility", "gm")
    if n.get("visible_to"):
        out["visible_to"] = sorted(n["visible_to"])
    if out["visibility"] != "gm":
        out["disclosure"] = n.get("disclosure", "revealed")
    for k in ("system",):
        if n.get(k):
            out[k] = n[k]
    if n.get("tags"):
        out["tags"] = sorted(n["tags"])
    if n.get("layout"):
        out["layout"] = {k: n["layout"][k] for k in ("x", "y", "w", "h") if n["layout"].get(k) is not None}
    for ns in ("data", "gm", "play"):
        if n.get(ns):
            out[ns] = {k: (dict(sorted(v.items())) if isinstance(v, dict) else v) for k, v in sorted(n[ns].items())}
    if isinstance(n.get("sheet"), dict):
        out["sheet"] = normalise_sheet(n["sheet"], n["kind"])
    if n.get("provenance"):
        out["provenance"] = {k: n["provenance"][k] for k in PROVENANCE_KEYS if n["provenance"].get(k)}
    return out


def validate_node(n: dict, problems: list[str]) -> None:
    where = f"node {n.get('id', '?')!r}"
    if not isinstance(n.get("id"), str) or not ID_RE.match(n["id"]):
        problems.append(f"{where}: id must be lower-case letters, digits, '.', '_' or '-' (at most 128)")
    if not isinstance(n.get("kind"), str) or not KIND_RE.match(n["kind"]):
        problems.append(f"{where}: kind must be a lower-case word")
    for k in n:
        if k not in NODE_FIELDS:
            problems.append(f"{where}: unknown field {k!r}")
    if not _is_localised(n.get("name")):
        problems.append(f"{where}: name must be localised text, e.g. {{\"en\": \"...\"}}")
    if "text" in n and n["text"] and not _is_localised(n["text"]):
        problems.append(f"{where}: text must be localised text")
    vis = n.get("visibility", "gm")
    if vis not in VISIBILITY:
        problems.append(f"{where}: visibility is one of {VISIBILITY}")
    if vis == "pcs" and not n.get("visible_to"):
        problems.append(f"{where}: visibility 'pcs' needs visible_to (the pregen or character ids)")
    if n.get("disclosure") and n["disclosure"] not in DISCLOSURE:
        problems.append(f"{where}: disclosure is one of {DISCLOSURE}")
    if n.get("kind") == "honour":
        from .honour_icons import ICONS
        icon = (n.get("data") or {}).get("icon")
        if icon is not None and icon not in ICONS:
            problems.append(f"{where}: an honour's data.icon is one of {', '.join(ICONS)}")
    if n.get("kind") in SYSTEM_KINDS and not n.get("system"):
        problems.append(f"{where}: a {n['kind']} belongs to a rules system: set system (e.g. 'srd-5.2.1')")
    for ns in ("data", "gm", "play"):
        for key, v in (n.get(ns) or {}).items():
            if not KEY_RE.match(key):
                problems.append(f"{where}: {ns} key {key!r} must be [a-z][a-zA-Z0-9]* (no underscores)")
            _check_value(f"{where}: {ns}.{key}", v, problems)
    if n.get("sheet") is not None:
        validate_sheet(where, n.get("kind"), n["sheet"], problems)
    lay = n.get("layout") or {}
    for k, v in lay.items():
        if k not in ("x", "y", "w", "h") or not isinstance(v, (int, float)) or isinstance(v, bool):
            problems.append(f"{where}: layout has numbers x, y, w, h")
    for k, v in (n.get("provenance") or {}).items():
        ok = isinstance(v, int) and not isinstance(v, bool) if k in PROVENANCE_INTS else isinstance(v, str)
        if k not in PROVENANCE_KEYS or not ok:
            problems.append(f"{where}: provenance has fields {PROVENANCE_KEYS} (page numbers are integers)")


def flatten_node(n: dict) -> tuple[list[str], dict[str, Any]]:
    """(labels, properties) of the Relate node for an interchange node."""
    n = normalise_node(n)
    props: dict[str, Any] = {k: n[k] for k in CORE if k in n}
    for lang, s in n["name"].items():
        props[f"name_{lang}"] = s
    for lang, s in (n.get("text") or {}).items():
        props[f"text_{lang}"] = s
    for k, v in (n.get("layout") or {}).items():
        props[f"layout_{k}"] = v
    _flat_fields("d", n.get("data") or {}, props)
    _flat_fields("gm", n.get("gm") or {}, props)
    _flat_fields("play", n.get("play") or {}, props)
    if n.get("sheet"):
        # flat like the rest, so Cypher reads `n.sheet_template`; the raw sheet is one JSON text
        sh = n["sheet"]
        for k in ("ruleset", "template", "visibility", "public"):
            if sh.get(k):
                props[f"sheet_{k}"] = sh[k]
        props["sheet_data"] = _canon_json(sh["data"])
    for k, v in (n.get("provenance") or {}).items():
        props[f"prov_{k}"] = v
    return ["Node", label_of(n["kind"])], props


def unflatten_node(props: dict[str, Any]) -> dict:
    n: dict[str, Any] = {}
    parts: dict[str, dict] = {"name": {}, "text": {}, "layout": {}, "d": {}, "gm": {}, "play": {}, "prov": {},
                              "sheet": {}}
    for k, v in props.items():
        if v is None or k.startswith("_"):
            continue
        if k in CORE:
            n[k] = v
            continue
        ns, _, rest = k.partition("_")
        if ns == "sheet":
            parts[ns][rest] = json.loads(v) if rest == "data" else v
        elif ns in ("name", "text", "layout", "prov"):
            parts[ns][rest] = v
        elif ns in ("d", "gm", "play"):
            _unflat_field(rest, v, parts[ns])
    n["name"] = parts["name"]
    if parts["text"]:
        n["text"] = parts["text"]
    if parts["layout"]:
        n["layout"] = parts["layout"]
    for ns, field in (("d", "data"), ("gm", "gm"), ("play", "play")):
        if parts[ns]:
            n[field] = parts[ns]
    if "data" in parts["sheet"]:
        n["sheet"] = parts["sheet"]
    if parts["prov"]:
        n["provenance"] = parts["prov"]
    return normalise_node(n)


# --------------------------------------------------------------- edges -----


def normalise_edge(e: dict) -> dict:
    out: dict[str, Any] = {}
    if e.get("id"):
        out["id"] = e["id"]
    out.update({"from": e["from"], "type": e["type"], "to": e["to"], "visibility": e.get("visibility", "gm")})
    for ns in ("data", "gm", "play"):
        if e.get(ns):
            out[ns] = {k: (dict(sorted(v.items())) if isinstance(v, dict) else v) for k, v in sorted(e[ns].items())}
    return out


def edge_sort_key(e: dict) -> tuple:
    return (e["from"], e["type"], e["to"], e.get("id") or "")


def validate_edge(e: dict, ids: set[str], problems: list[str]) -> None:
    where = f"edge {e.get('from')}-{e.get('type')}->{e.get('to')}"
    for k in e:
        if k not in EDGE_FIELDS:
            problems.append(f"{where}: unknown field {k!r}")
    if not isinstance(e.get("type"), str) or not REL_RE.match(e["type"]):
        problems.append(f"{where}: type must be lower_snake_case")
    for end in ("from", "to"):
        if e.get(end) not in ids:
            problems.append(f"{where}: {end} {e.get(end)!r} is not a node of this adventure")
    if e.get("visibility", "gm") not in ("gm", "players"):
        problems.append(f"{where}: an edge's visibility is gm or players")
    if e.get("id") is not None and (not isinstance(e["id"], str) or not ID_RE.match(e["id"])):
        problems.append(f"{where}: id must be like a node id")
    for ns in ("data", "gm", "play"):
        for key, v in (e.get(ns) or {}).items():
            if not KEY_RE.match(key):
                problems.append(f"{where}: {ns} key {key!r} must be [a-z][a-zA-Z0-9]*")
            _check_value(f"{where}: {ns}.{key}", v, problems)


def flatten_edge(e: dict) -> tuple[str, dict[str, Any]]:
    e = normalise_edge(e)
    props: dict[str, Any] = {"visibility": e["visibility"]}
    if e.get("id"):
        props["id"] = e["id"]
    for ns, short in (("data", "d"), ("gm", "gm"), ("play", "play")):
        _flat_fields(short, e.get(ns) or {}, props)
    return rel_of(e["type"]), props


def unflatten_edge(a: str, rtype: str, b: str, props: dict[str, Any]) -> dict:
    e: dict[str, Any] = {"from": a, "type": rtype.lower(), "to": b, "visibility": props.get("visibility", "gm")}
    if props.get("id"):
        e["id"] = props["id"]
    parts: dict[str, dict] = {"d": {}, "gm": {}, "play": {}}
    for k, v in props.items():
        ns, _, rest = k.partition("_")
        if ns in parts and rest and v is not None:
            _unflat_field(rest, v, parts[ns])
    for ns, field in (("d", "data"), ("gm", "gm"), ("play", "play")):
        if parts[ns]:
            e[field] = parts[ns]
    return normalise_edge(e)


# ------------------------------------------------------------- document ----


def validate_document(doc: dict) -> None:
    """Raise :class:`ModelError` listing every problem in an ``ofm-adventure/1`` document."""
    problems: list[str] = []
    if doc.get("format") != FORMAT:
        problems.append(f"format must be {FORMAT!r} (got {doc.get('format')!r})")
    adv = doc.get("adventure") or {}
    if not isinstance(adv.get("id"), str) or not ID_RE.match(adv["id"]):
        problems.append("adventure.id must be a slug")
    if not _is_localised(adv.get("title")):
        problems.append("adventure.title must be localised text")
    langs = adv.get("languages") or []
    if not langs or not all(isinstance(x, str) and LANG_RE.match(x) for x in langs):
        problems.append("adventure.languages lists two-letter language codes")
    from .access import validate_sources
    from .rulesets import validate_rulesets
    validate_sources(adv, doc.get("nodes", []), problems)
    validate_rulesets(adv, problems)
    seen: set[str] = set()
    for n in doc.get("nodes", []):
        validate_node(n, problems)
        if n.get("id") in seen:
            problems.append(f"node {n.get('id')!r} appears twice")
        seen.add(n.get("id"))
    keys = set()
    for e in doc.get("edges", []):
        validate_edge(e, seen, problems)
        k = edge_sort_key(e) if all(isinstance(e.get(x), str) for x in ("from", "type", "to")) else None
        if k and k in keys:
            problems.append(f"edge {k[0]}-{k[1]}->{k[2]} appears twice (give each an id)")
        keys.add(k)
    if problems:
        raise ModelError(problems)


def node_strings(n: dict, *, audience: str) -> list[str]:
    """Every text of a node that the audience ('gm' or 'players') may read, in every language."""
    out: list[str] = []

    def add(v: Any) -> None:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            out.extend(x for x in v.values() if isinstance(x, str))
        elif isinstance(v, list):
            out.extend(x for x in v if isinstance(x, str))

    add(n.get("name"))
    add(n.get("text"))
    for v in (n.get("data") or {}).values():
        add(v)
    if audience == "gm":
        for ns in ("gm", "play"):
            for v in (n.get(ns) or {}).values():
                add(v)
    return out


def gm_only_strings(doc: dict) -> set[str]:
    """Every string in the document that only the GM may read: GM-only nodes and edges in full,
    and the ``gm`` and ``play`` fields of everything else. Used to prove a players' render clean."""
    out: set[str] = set()
    for n in doc["nodes"]:
        # a sheet is the GM's unless it says players, and then only as far as its node is theirs
        if n.get("sheet") and (n.get("visibility", "gm") == "gm" or sheet_visibility(n) != "players"):
            out.update(sheet_strings(n["sheet"]))
        if n.get("visibility", "gm") == "gm":
            out.update(node_strings(n, audience="gm"))
        else:
            for ns in ("gm", "play"):
                for v in (n.get(ns) or {}).values():
                    out.update(node_strings({"name": {}, "data": {"x": v}}, audience="players"))
    for e in doc["edges"]:
        fields = ("data", "gm", "play") if e.get("visibility", "gm") == "gm" else ("gm", "play")
        for ns in fields:
            for v in (e.get(ns) or {}).values():
                out.update(node_strings({"name": {}, "data": {"x": v}}, audience="players"))
    return out
