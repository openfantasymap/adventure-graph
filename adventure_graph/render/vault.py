"""A Markdown folder that opens as an Obsidian vault: one note per node, linked with ``[[wiki-links]]``.

    <Kind>/<id>.md   frontmatter (id, ref, kind, visibility, disclosure, aliases, tags, source,
                     licence) and the node's text, details, links out and in, and (GM vault
                     only) its GM notes
    index.md         the adventure, its credits, and every note by kind
    adventure.canvas the graph as a JSON Canvas board of the notes (file nodes)

``audience="players"`` writes the players' vault: only what :func:`common.audience_view` lets
players see (open nodes, and with a Tabula fold what they have been given), with no GM field.
"""

from __future__ import annotations

import json

from .. import model as M
from .canvas import render_canvas
from .common import (KIND_TITLE, REL_WORDS, UI, audience_view, by_id, credits_lines, play_order, tx, words)


def _yaml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def note_path(n: dict, lang: str) -> str:
    return f"{words(KIND_TITLE, lang).get(n['kind'], n['kind'].capitalize())}/{n['id']}.md"


def _value(v, lang: str) -> str:
    if isinstance(v, dict):
        return tx(v, lang)
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def render_vault(doc: dict, *, lang: str | None = None, audience: str = "gm", fold: dict | None = None,
                 seat: str | None = None) -> dict[str, str]:
    lang = lang or doc["adventure"]["languages"][0]
    view = audience_view(doc, audience, fold=fold, seat=seat)
    W, R = words(UI, lang), words(REL_WORDS, lang)
    nodes = by_id(view)
    adv = view["adventure"]
    out_edges: dict[str, list[dict]] = {}
    in_edges: dict[str, list[dict]] = {}
    for e in view["edges"]:
        out_edges.setdefault(e["from"], []).append(e)
        in_edges.setdefault(e["to"], []).append(e)
    files: dict[str, str] = {}

    def link(nid: str) -> str:
        return f"[[{nid}|{tx(nodes[nid]['name'], lang, nid)}]]"

    for n in play_order(view):
        fm = ["---", f"id: {n['id']}", f"ref: {M.ref(adv['id'], n['id'])}", f"kind: {n['kind']}",
              f"visibility: {n.get('visibility', 'gm')}"]
        if n.get("disclosure"):
            fm.append(f"disclosure: {n['disclosure']}")
        if n.get("state"):
            fm.append(f"state: {n['state']}")
        if n.get("system"):
            fm.append(f"system: {n['system']}")
        fm.append(f"aliases: [{_yaml_str(tx(n['name'], lang, n['id']))}]")
        tags = [f"adventure/{n['kind']}"] + (["gm-only"] if n.get("visibility", "gm") == "gm" else []) + list(n.get("tags") or [])
        fm.append("tags: [" + ", ".join(_yaml_str(t) for t in tags) + "]")
        prov = n.get("provenance") or {}
        if prov.get("source"):
            fm.append(f"source: {prov['source']}")
        fm.append(f"licence: {prov.get('licence') or adv.get('licence', '')}")
        fm.append("---")
        body = [f"# {tx(n['name'], lang, n['id'])}", ""]
        if audience == "gm" and n.get("visibility", "gm") == "gm":
            body += [f"> [!warning] {W['gm']}", ""]
        if n.get("text"):
            body += [tx(n["text"], lang), ""]
        if n.get("data"):
            body += [f"## {W['data']}", ""]
            for k, v in n["data"].items():
                if k.endswith("Ref") and isinstance(v, str) and v in nodes:
                    body.append(f"- {k}: {link(v)}")
                else:
                    body.append(f"- {k}: {_value(v, lang)}")
            body.append("")
        if out_edges.get(n["id"]):
            body += [f"## {W['links']}", ""]
            for e in sorted(out_edges[n["id"]], key=M.edge_sort_key):
                extra = (e.get("data") or {}).get("ask") or (e.get("data") or {}).get("relation")
                gm = f" ({W['gm']})" if audience == "gm" and e.get("visibility", "gm") == "gm" else ""
                body.append(f"- {R.get(e['type'], e['type'])} {link(e['to'])}{gm}"
                            + (f": {_value(extra, lang)}" if extra else ""))
            body.append("")
        if in_edges.get(n["id"]):
            body += [f"## {W['linkedFrom']}", ""]
            for e in sorted(in_edges[n["id"]], key=lambda e: (e["type"], e["from"])):
                body.append(f"- {link(e['from'])} {R.get(e['type'], e['type'])}")
            body.append("")
        if audience == "gm" and (n.get("gm") or n.get("play")):
            body += [f"## {W['gmNotes']}", ""]
            for k, v in (n.get("gm") or {}).items():
                body.append(f"- **{k}**: {_value(v, lang)}")
            for k, v in (n.get("play") or {}).items():
                body.append(f"- {W['play']} **{k}**: {_value(v, lang)}")
            body.append("")
        if prov:
            src = next((s for s in adv.get("sources") or [] if s["id"] == prov.get("source")), None)
            where = ", ".join(x for x in (f"p. {prov['pageLabel']}" if prov.get("pageLabel") else "",
                                          prov.get("section", "")) if x)
            if src:
                body += [f"*{W['source']}: {src.get('title') or src['id']}{(', ' + where) if where else ''}*", ""]
        files[note_path(n, lang)] = "\n".join(fm) + "\n\n" + "\n".join(body).rstrip() + "\n"

    idx = [f"# {tx(adv['title'], lang)}", ""]
    if adv.get("description"):
        idx += [tx(adv["description"], lang), ""]
    if audience == "players":
        idx += [f"*{W['players']}*", ""]
    idx += [f"## {W['credits']}", ""] + [f"- {c}" for c in credits_lines(view)] + [""]
    kinds: dict[str, list[dict]] = {}
    for n in play_order(view):
        kinds.setdefault(n["kind"], []).append(n)
    for k, ns in kinds.items():
        idx += [f"## {words(KIND_TITLE, lang).get(k, k)}", ""] + [f"- {link(n['id'])}" for n in ns] + [""]
    files["index.md"] = "\n".join(idx).rstrip() + "\n"
    canvas = render_canvas(doc, lang=lang, audience=audience, fold=fold, seat=seat,
                           files={n["id"]: note_path(n, lang) for n in view["nodes"]})
    files["adventure.canvas"] = json.dumps(canvas, ensure_ascii=False, indent=1) + "\n"
    return files
