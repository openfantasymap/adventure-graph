"""Adventure checks, run as Cypher inside the store (as Strata's are).

``run_checks`` finds every problem and writes it back into the graph as
``(:Issue {kind, severity, detail})-[:INVOLVES]->(:Node)``, so the results travel with the file.
``evaluate`` finds them without writing (edits use it to compare before and after).

=========================  ========  ===========================================================
kind                       severity  what it means
=========================  ========  ===========================================================
three_clue_rule            warning   a discoverable secret has fewer than three clues leading to it
three_clue_rule_rules      info      it has three only if the table uses the optional rules checks
no_start                   warning   nothing is marked as where play starts (data.start)
unreachable_scene          warning   no path of play leads to this scene or act from a start
npc_nowhere                warning   an NPC appears in no scene or act
npc_offstage               info      an NPC marked offstage, reached only through what links to it
handout_no_recipient       warning   a handout nobody is given (no given_to, no hands_out)
clue_no_target             warning   a clue that points to no secret and leads to no scene
requirement_unrevealable   warning   a scene requires a clue that nothing reveals
dangling_ref               error     a [[link]], a *Ref field or visible_to names no node
gm_leak                    error     GM-only content reachable from a players-visible node
commercial_in_public       error     a public adventure holds commercial-sourced content (a derived source;
                                     a source it only cites, use: reference, is not content)
commercial_dataset_public  error     a commercial source names a dataset (repo or pack) not known private
missing_translation        info      a players-visible text lacks one of the adventure's languages
source_other_ruleset       info      a book from another ruleset: a source whose ruleset is neither one of the
                                     adventure's nor compatible with them (silent with multiRuleset, or no ruleset)
npc_no_sheet               info      an NPC in a scene marked as a fight or an opposition (data.conflict) has no sheet
sheet_other_ruleset        info      a sheet whose ruleset is not one of the adventure's (silent with no ruleset)
=========================  ========  ===========================================================

Every check is one or a few Cypher statements. Only two steps happen in Python: reachability
repeats one Cypher statement until nothing changes (Strata's layer peeling), and ``[[links]]`` in
text are parsed in Python and looked up in Cypher.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from . import model as M
from .store import Store

SEVERITY = {
    "three_clue_rule": "warning", "three_clue_rule_rules": "info", "no_start": "warning",
    "unreachable_scene": "warning", "npc_nowhere": "warning", "npc_offstage": "info",
    "handout_no_recipient": "warning", "clue_no_target": "warning", "requirement_unrevealable": "warning",
    "dangling_ref": "error", "gm_leak": "error", "commercial_in_public": "error", "commercial_dataset_public": "error", "missing_translation": "info",
    "source_other_ruleset": "info", "npc_no_sheet": "info", "sheet_other_ruleset": "info",
}
ABOUT = {
    "three_clue_rule": "A discoverable secret (visibility players or pcs, no parts of its own) has fewer than "
                       "three distinct clues leading to it (points_to, or reveals straight to it).",
    "three_clue_rule_rules": "The secret reaches three clues only by counting the optional rules checks.",
    "no_start": "No act or scene has data.start = true, so reachability starts from every top-level source.",
    "unreachable_scene": "No path of play (leads_to, reveals, offers, an act's entry scenes) leads here from a start.",
    "npc_nowhere": "The NPC appears in no scene or act.",
    "npc_offstage": "The NPC is offstage by design: it is only reached through what links to it.",
    "handout_no_recipient": "A handout with no given_to edge and no hands_out edge: nobody receives it.",
    "clue_no_target": "A clue with no points_to (to a secret) and no leads_to (to a scene).",
    "requirement_unrevealable": "A scene requires a clue that no scene, NPC, check or handout reveals.",
    "dangling_ref": "A [[link]] in text, a *Ref/*Refs field, or visible_to names a node that does not exist.",
    "gm_leak": "GM-only content is reachable from a players-visible node: a players-visible edge to a "
               "GM-only node, a [[link]] in players' text to a GM-only node, or GM-only text copied into it.",
    "commercial_in_public": "A public adventure holds commercial-sourced content.",
    "commercial_dataset_public": "A commercial source that names an OnToRag dataset (a repository or a pack) "
                                 "that is public, or not known to be private: commercial datasets live only in "
                                 "private repositories. A source with no dataset is not flagged.",
    "missing_translation": "A players-visible name or text lacks one of adventure.languages.",
    "source_other_ruleset": "A book from another ruleset: a source (cited or derived) whose ruleset is neither one "
                            "of adventure.rulesets nor compatible with them. A note, never an error: citing it "
                            "works. Silent when the adventure has no ruleset or is multiRuleset.",
    "npc_no_sheet": "An NPC appears in a scene marked as a fight or an opposition (data.conflict: fight | "
                    "opposition, or one of those as a tag) and has no sheet. A note: the GM may well improvise.",
    "sheet_other_ruleset": "An NPC's or a pregen's sheet names a ruleset that is not one of adventure.rulesets. "
                           "A note, never an error. Silent when the adventure has no ruleset.",
}
THREE = 3
CONFLICT = ("fight", "opposition")   # scene.data.conflict (or a tag): the scene pits someone against the party
LEAK_MIN = 24  # characters of GM-only text that, copied into players' text, count as a leak


def _issue_id(kind: str, nodes: list[str], extra: str = "") -> str:
    return f"{kind}:" + hashlib.sha1(("|".join(nodes) + "#" + extra).encode()).hexdigest()[:10]


def _name(p: dict, lang: str = "en") -> str:
    return p.get(f"name_{lang}") or next((v for k, v in sorted(p.items()) if k.startswith("name_")), None) or p["id"]


def _issue(kind: str, nodes: list[str], detail: str, extra: str = "") -> dict:
    return {"id": _issue_id(kind, nodes, extra), "kind": kind, "severity": SEVERITY[kind], "detail": detail,
            "nodes": nodes, "status": "open"}


# Single-statement checks (also run by the browser viewer: web/checks.json).
CYPHER: dict[str, str] = {
    "three_clue_rule": """
        MATCH (s:Secret) WHERE s.visibility <> 'gm' AND coalesce(s.d_clueRule, true) = true
          AND NOT EXISTS { MATCH (:Secret)-[:PART_OF]->(s) }
        OPTIONAL MATCH (c:Node)-[r:POINTS_TO|REVEALS]->(s) WHERE c.kind <> 'secret'
        WITH s, collect(DISTINCT c) AS cs
        RETURN s.id AS id, s.name_en AS name, [c IN cs | c.id] AS clues,
               [c IN cs WHERE c.system IS NULL | c.id] AS ruleFree,
               [c IN cs WHERE c.gm_truth = 'false' | c.id] AS falseOnes
        ORDER BY id""",
    "npc_nowhere": """
        MATCH (n:NPC) WHERE NOT EXISTS { MATCH (n)-[:APPEARS_IN]->(s:Node) WHERE s.kind IN ['scene', 'act'] }
        RETURN n.id AS id, n.name_en AS name, coalesce(n.d_offstage, false) AS offstage,
               [(n)-[r]-(m:Node) WHERE type(r) <> 'MEMBER_OF' | m.id] AS links
        ORDER BY id""",
    "handout_no_recipient": """
        MATCH (h:Handout) WHERE NOT EXISTS { MATCH (h)-[:GIVEN_TO]->(:Node) }
          AND NOT EXISTS { MATCH (:Node)-[:HANDS_OUT]->(h) }
        RETURN h.id AS id, h.name_en AS name ORDER BY id""",
    "clue_no_target": """
        MATCH (c:Clue) WHERE NOT EXISTS { MATCH (c)-[:POINTS_TO|LEADS_TO]->(:Node) }
        RETURN c.id AS id, c.name_en AS name ORDER BY id""",
    "requirement_unrevealable": """
        MATCH (s:Node)-[:REQUIRES]->(c:Node)
        WHERE NOT EXISTS { MATCH (x:Node)-[:REVEALS]->(c) } AND NOT EXISTS { MATCH (c)-[:GIVEN_TO]->(:Node) }
          AND coalesce(c.disclosure, '') <> 'open'
        RETURN s.id AS id, s.name_en AS name, c.id AS needs ORDER BY id, needs""",
    "gm_leak_edges": """
        MATCH (a:Node)-[r]->(b:Node)
        WHERE r.visibility = 'players' AND (a.visibility = 'gm' OR b.visibility = 'gm')
        RETURN a.id AS a, type(r) AS type, b.id AS b, a.visibility AS av, b.visibility AS bv ORDER BY a, type, b""",
    "dangling_props": """
        MATCH (n:Node) UNWIND keys(n) AS k
        WITH n, k WHERE (k STARTS WITH 'd_' OR k STARTS WITH 'gm_') AND (k ENDS WITH 'Ref' OR k ENDS WITH 'Refs')
        UNWIND (CASE WHEN k ENDS WITH 'Refs' THEN n[k] ELSE [n[k]] END) AS v
        WITH n, k, v WHERE NOT v STARTS WITH 'adv:' AND NOT EXISTS { MATCH (m:Node {id: v}) }
        RETURN n.id AS id, k AS field, v AS target ORDER BY id, field, target""",
    "dangling_visible_to": """
        MATCH (n:Node) WHERE n.visible_to IS NOT NULL UNWIND n.visible_to AS v
        WITH n, v WHERE NOT EXISTS { MATCH (m:Node {id: v}) }
        RETURN n.id AS id, v AS target ORDER BY id, target""",
}


def _three_clue(store: Store) -> list[dict]:
    out = []
    for r in store.run(CYPHER["three_clue_rule"]):
        n, free = len(r["clues"]), len(r["ruleFree"])
        lst = ", ".join(r["clues"]) or "none"
        nf = len(r["falseOnes"])
        false = (f" {nf} of them {'a false rumour' if nf == 1 else 'false rumours'} ({', '.join(r['falseOnes'])})."
                 if nf else "")
        if n < THREE:
            out.append(_issue("three_clue_rule", [r["id"], *r["clues"]],
                              f"Secret {r['name'] or r['id']} has {n} clue{'s' if n != 1 else ''} leading to it "
                              f"({lst}); the three clue rule asks for at least {THREE}.{false}"))
        elif free < THREE:
            out.append(_issue("three_clue_rule_rules", [r["id"], *r["clues"]],
                              f"Secret {r['name'] or r['id']} has {n} clues ({lst}), but only {free} without the "
                              f"optional rules checks: a table playing without rules has {free}.{false}"))
    return out


def _reachability(store: Store) -> list[dict]:
    issues = []
    roots = [r["id"] for r in store.run("MATCH (n:Node) WHERE n.kind IN ['act', 'scene'] AND n.d_start = true "
                                        "RETURN n.id AS id ORDER BY id")]
    if not roots:
        roots = [r["id"] for r in store.run("""
            MATCH (n:Node) WHERE n.kind IN ['act', 'scene']
              AND NOT EXISTS { MATCH (:Node)-[:LEADS_TO]->(n) } AND NOT EXISTS { MATCH (n)-[:PART_OF]->(:Node) }
            RETURN n.id AS id ORDER BY id""")]
        if store.value("MATCH (n:Node) WHERE n.kind IN ['act', 'scene'] RETURN count(n)"):
            issues.append(_issue("no_start", roots, "No act or scene is marked data.start = true; reachability "
                                 "was counted from every top-level act or scene nothing leads to: "
                                 + (", ".join(roots) or "none") + "."))
    store.run("MATCH (n:Node) WHERE n._reach IS NOT NULL REMOVE n._reach")
    store.run("MATCH (n:Node) WHERE n.id IN $roots SET n._reach = 0", roots=roots)
    step = 0
    while True:
        step += 1
        grown = 0
        # forward along play: a scene reveals a clue, a clue leads to a scene, a scene offers a hook...
        grown += store.value("""
            MATCH (a:Node)-[:LEADS_TO|REVEALS|OFFERS|HANDS_OUT]->(b:Node) WHERE a._reach IS NOT NULL AND b._reach IS NULL
            WITH collect(DISTINCT b) AS bs FOREACH (x IN bs | SET x._reach = $k) RETURN size(bs)""", k=step) or 0
        # being in a scene of an act is being in the act
        grown += store.value("""
            MATCH (a:Node)-[:PART_OF]->(b:Node) WHERE a._reach IS NOT NULL AND b._reach IS NULL
            WITH collect(DISTINCT b) AS bs FOREACH (x IN bs | SET x._reach = $k) RETURN size(bs)""", k=step) or 0
        # an act's entry scenes (those no scene or act leads to) open with the act
        grown += store.value("""
            MATCH (b:Node)-[:PART_OF]->(a:Node) WHERE a._reach IS NOT NULL AND b._reach IS NULL
              AND NOT EXISTS { MATCH (x:Node)-[:LEADS_TO]->(b) WHERE x.kind IN ['act', 'scene'] }
            WITH collect(DISTINCT b) AS bs FOREACH (x IN bs | SET x._reach = $k) RETURN size(bs)""", k=step) or 0
        if not grown:
            break
    for r in store.run("""
            MATCH (n:Node) WHERE n.kind IN ['act', 'scene'] AND n._reach IS NULL
            RETURN properties(n) AS p, [(x:Node)-[:LEADS_TO]->(n) | x.id] AS from ORDER BY n.id"""):
        p = r["p"]
        why = (f"only {', '.join(sorted(r['from']))} lead{'s' if len(r['from']) == 1 else ''} to it, and "
               f"{'it is' if len(r['from']) == 1 else 'they are'} unreachable too") if r["from"] else "nothing leads to it"
        issues.append(_issue("unreachable_scene", [p["id"]],
                             f"{p['kind'].capitalize()} {_name(p)} cannot be reached from a start "
                             f"({', '.join(roots) or 'none'}): {why}."))
    store.run("MATCH (n:Node) WHERE n._reach IS NOT NULL REMOVE n._reach")
    return issues


def _npcs(store: Store) -> list[dict]:
    out = []
    for r in store.run(CYPHER["npc_nowhere"]):
        links = sorted(set(r["links"]))
        if r["offstage"]:
            out.append(_issue("npc_offstage", [r["id"]],
                              f"{r['name'] or r['id']} is offstage (data.offstage): " + ("in no scene, reached only through "
                              f"{', '.join(links)}." if links else "in no scene, and nothing links to them.")))
        else:
            out.append(_issue("npc_nowhere", [r["id"]],
                              f"NPC {r['name'] or r['id']} appears in no scene or act"
                              + (f" (linked from {', '.join(links)})." if links else " and nothing links to them.")))
    return out


def _simple(store: Store) -> list[dict]:
    out = []
    for r in store.run(CYPHER["handout_no_recipient"]):
        out.append(_issue("handout_no_recipient", [r["id"]],
                          f"Handout {r['name'] or r['id']} is given to nobody: no given_to and no scene hands it out."))
    for r in store.run(CYPHER["clue_no_target"]):
        out.append(_issue("clue_no_target", [r["id"]],
                          f"Clue {r['name'] or r['id']} points to no secret and leads to no scene."))
    for r in store.run(CYPHER["requirement_unrevealable"]):
        out.append(_issue("requirement_unrevealable", [r["id"], r["needs"]],
                          f"{r['name'] or r['id']} requires {r['needs']}, which nothing reveals."))
    return out


def _texts(store: Store) -> list[dict]:
    return store.run("""MATCH (n:Node) RETURN n.id AS id, n.visibility AS vis, n.disclosure AS disclosure,
                        [k IN keys(n) WHERE k STARTS WITH 'name_' OR k STARTS WITH 'text_' OR k STARTS WITH 'd_' |
                         [k, n[k]]] AS shown,
                        [k IN keys(n) WHERE k STARTS WITH 'gm_' | [k, n[k]]] AS hidden""")


def _links_and_leaks(store: Store, langs: list[str]) -> list[dict]:
    out = []
    for r in store.run(CYPHER["dangling_props"]):
        out.append(_issue("dangling_ref", [r["id"]], f"{r['id']}.{r['field']} names {r['target']}, "
                          f"which is not a node.", extra=r["field"] + r["target"]))
    for r in store.run(CYPHER["dangling_visible_to"]):
        out.append(_issue("dangling_ref", [r["id"]], f"{r['id']} is visible_to {r['target']}, which is not a node.",
                          extra="visible_to" + r["target"]))
    for r in store.run(CYPHER["gm_leak_edges"]):
        gm_end = r["b"] if r["bv"] == "gm" else r["a"]
        out.append(_issue("gm_leak", [r["a"], r["b"]],
                          f"The {r['type'].lower()} edge {r['a']} -> {r['b']} is marked players, but {gm_end} is "
                          f"GM-only: rendering it for players would name a GM-only node.", extra=r["type"]))
    rows = _texts(store)
    vis = {r["id"]: r["vis"] for r in rows}
    disclosure = {r["id"]: r["disclosure"] for r in rows}
    gm_texts: list[tuple[str, str]] = []
    own_gm: set[tuple[str, str]] = set()
    for r in rows:
        for k, v in r["hidden"]:
            if isinstance(v, str) and len(v) >= LEAK_MIN:
                gm_texts.append((r["id"], v))
                own_gm.add((r["id"], v))
        if r["vis"] == "gm":
            for k, v in r["shown"]:
                if isinstance(v, str) and len(v) >= LEAK_MIN:
                    gm_texts.append((r["id"], v))
    def strs(pairs: list) -> list[tuple[str, str]]:
        out_ = []
        for k, v in pairs:
            for s in ([v] if isinstance(v, str) else v if isinstance(v, list) else []):
                if isinstance(s, str):
                    out_.append((k, s))
        return out_

    for r in rows:
        shown, hidden = strs(r["shown"]), strs(r["hidden"])
        for k, s in shown + hidden:
            for target in M.wikilinks(s):
                if target.startswith("adv:"):
                    continue
                if target not in vis:
                    out.append(_issue("dangling_ref", [r["id"]], f"{r['id']}.{k} links [[{target}]], which is not "
                                      f"a node.", extra=k + target))
                elif r["vis"] != "gm" and not k.startswith("gm_") and vis[target] == "gm":
                    out.append(_issue("gm_leak", [r["id"], target], f"Players' text {r['id']}.{k} links "
                                      f"[[{target}]], which is GM-only.", extra=k + target))
        if r["vis"] != "gm":
            # what players always see must hold no GM-only text at all; what they see once revealed
            # must not repeat its own GM notes (a revealed secret may restate the GM's summary)
            pool = gm_texts if disclosure.get(r["id"]) == "open" else [(src, g) for src, g in gm_texts if src == r["id"]
                                                                       and (r["id"], g) in own_gm]
            for k, s in shown:
                hit = next(((src, g) for src, g in pool if g in s), None)
                if hit:
                    out.append(_issue("gm_leak", [r["id"], hit[0]], f"Players' text {r['id']}.{k} repeats GM-only "
                                      f"text of {hit[0]}: “{hit[1][:60]}…”", extra=k + hit[1][:40]))
    if len(langs) > 1:
        for r in rows:
            if r["vis"] == "gm":
                continue
            have = {k for k, _ in r["shown"] if k.startswith(("name_", "text_"))}
            for base in sorted({k.rsplit("_", 1)[0] for k in have}):
                lacking = [l for l in langs if f"{base}_{l}" not in have]
                if lacking:
                    out.append(_issue("missing_translation", [r["id"]], f"{r['id']}.{base} has no "
                                      f"{', '.join(lacking)}.", extra=base))
    return out


def _commercial(store: Store, adv: dict) -> list[dict]:
    from .access import commercial_sources, tier_of
    commercial = commercial_sources(adv)
    out = [_issue("commercial_dataset_public", [], f"Commercial source {s.get('title') or sid} ({s.get('productId')}): "
                  f"its dataset repository {s.get('dataset') or '(none given)'} is "
                  f"{s.get('datasetVisibility') or 'unknown'}; commercial datasets live only in private repositories.",
                  extra=sid) for sid, s in sorted(commercial.items())
           # a source that names no dataset (no repo, no pack, no visibility) has nothing public
           if (s.get("dataset") or s.get("packId") or s.get("datasetVisibility"))
           and s.get("datasetVisibility") != "private"]
    if tier_of(adv) != "public":
        return out
    out += [_issue("commercial_in_public", [], f"Source {s.get('title') or sid} ({s.get('productId')}) is commercial, "
                  f"but the adventure is public.", extra=sid) for sid, s in sorted(commercial.items())]
    for r in store.run("""MATCH (n:Node) WHERE n.prov_source IN $ids OR n.prov_licence = 'commercial'
                          RETURN n.id AS id, n.prov_source AS src ORDER BY id""", ids=sorted(commercial)):
        out.append(_issue("commercial_in_public", [r["id"]], f"{r['id']} is commercial-sourced text "
                          f"({r['src'] or 'licence: commercial'}) in a public adventure."))
    return out


def _rulesets(store: Store, adv: dict) -> list[dict]:
    """A book from another ruleset (rulesets.py): a note per source, on the nodes that cite it."""
    from .rulesets import other_ruleset_sources, rulesets_of
    out = []
    mine = ", ".join(rulesets_of(adv))
    for sid, s in sorted(other_ruleset_sources(adv).items()):
        nodes = [r["id"] for r in store.run("MATCH (n:Node) WHERE n.prov_source = $sid RETURN n.id AS id ORDER BY id",
                                            sid=sid)]
        out.append(_issue("source_other_ruleset", nodes,
                          f"“{s.get('title') or sid}” is a book from another ruleset ({s['ruleset']}); this adventure "
                          f"is for {mine}. Citing it works: if the table mixes rulesets on purpose, say the adventure "
                          f"uses more than one (multiRuleset) and this note goes away.", extra=sid))
    return out


def _sheets(store: Store, adv: dict) -> list[dict]:
    """Two notes about sheets (MODEL.md §2.4): an NPC who is in a fight with none, and a sheet for a
    ruleset the adventure is not for."""
    out = []
    by_npc: dict[str, dict] = {}
    for r in store.run("""MATCH (n:NPC)-[:APPEARS_IN]->(s:Scene) WHERE n.sheet_template IS NULL
                          RETURN n.id AS id, n.name_en AS name, s.id AS scene, s.name_en AS sname,
                                 s.d_conflict AS conflict, s.tags AS tags ORDER BY id, scene"""):
        what = r["conflict"] if r["conflict"] in CONFLICT else next((t for t in CONFLICT if t in (r["tags"] or [])), None)
        if what:
            by_npc.setdefault(r["id"], {"name": r["name"] or r["id"], "scenes": []})["scenes"].append(
                (r["scene"], r["sname"] or r["scene"], what))
    for nid, x in sorted(by_npc.items()):
        scenes = sorted(x["scenes"])
        words = ", ".join(f"{name} ({'a fight' if what == 'fight' else 'an opposition'})" for _, name, what in scenes)
        out.append(_issue("npc_no_sheet", [nid, *[s for s, _, _ in scenes]],
                          f"{x['name']} is in {words} and has no sheet: give them one, or play them by ear."))
    from .rulesets import rulesets_of
    mine = rulesets_of(adv)
    if mine:
        for r in store.run("""MATCH (n:Node) WHERE n.sheet_ruleset IS NOT NULL
                              RETURN n.id AS id, n.name_en AS name, n.sheet_ruleset AS ruleset ORDER BY id"""):
            if r["ruleset"] not in mine:
                out.append(_issue("sheet_other_ruleset", [r["id"]],
                                  f"{r['name'] or r['id']}'s sheet is for {r['ruleset']}; this adventure is for "
                                  f"{', '.join(mine)}.", extra=r["ruleset"]))
    return out


def evaluate(store: Store) -> list[dict]:
    """Every issue, without writing them (reachability's scratch marks are removed again)."""
    adv = json.loads(store.value("MATCH (a:Adventure) RETURN a.meta") or "{}")
    issues = (_three_clue(store) + _reachability(store) + _npcs(store) + _simple(store)
              + _links_and_leaks(store, adv.get("languages") or ["en"]) + _commercial(store, adv)
              + _rulesets(store, adv) + _sheets(store, adv))
    return sorted({i["id"]: i for i in issues}.values(), key=lambda i: i["id"])


def run_checks(store: Store) -> dict[str, Any]:
    """Recompute every issue and store them in the graph. Returns counts by kind and severity."""
    from .interchange import write_issues
    with store.transaction():
        issues = evaluate(store)
        write_issues(store, issues)
    return summary(issues)


def summary(issues: list[dict]) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    by_sev: dict[str, int] = {}
    for i in issues:
        by_kind[i["kind"]] = by_kind.get(i["kind"], 0) + 1
        by_sev[i["severity"]] = by_sev.get(i["severity"], 0) + 1
    return {"issues": len(issues), "by_severity": by_sev, "by_kind": dict(sorted(by_kind.items()))}


BROWSER_KIND = {"gm_leak_edges": "gm_leak", "dangling_props": "dangling_ref", "dangling_visible_to": "dangling_ref"}


def browser_checks() -> list[dict]:
    """The single-statement checks, for the viewer to run in Relate's WASM build."""
    out = []
    for name, q in CYPHER.items():
        kind = BROWSER_KIND.get(name, name)
        out.append({"name": name, "kind": kind, "severity": SEVERITY[kind], "about": ABOUT[kind],
                    "cypher": " ".join(q.split())})
    return out
