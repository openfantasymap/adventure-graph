"""advgraph: the command line.

    advgraph import json adventure.json --store a.rl          an ofm-adventure/1 file into a store
    advgraph import openizakaya <module dir> --overlay o.json --out <dir>
    advgraph import gm-central graph.json --store a.rl [--tabula-out marks.json]
    advgraph check a.rl                                        run the checks, store the issues
    advgraph export a.rl -o a.json [--public]                  the store as ofm-adventure/1
    advgraph render players|canvas|vault|foundry|json|gm-central a.rl -o OUT [--audience players]
                    [--lang it] [--log party-log.json --seat s1 [--opened opened.json]]
    advgraph query a.rl "MATCH (s:Secret) RETURN s.id"
    advgraph fold party-log.json [--opened opened.json]
    advgraph build adventures/crooked-milestone [--module <dir>] [--check]
    advgraph export-web a.rl                                   web/data/<id>.json for the viewer
    advgraph mcp [--store a.rl]                                the MCP server (stdio)

Who is asking: ``--user`` and ``--entitlements`` (comma-separated productIds), or the
environment's ADVGRAPH_USER and ADVGRAPH_ENTITLEMENTS. The application in front sets them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import api, checks as C, interchange as I, model as M
from .access import AccessDenied, Caller, assert_writable

ROOT = Path(__file__).resolve().parent.parent
WEB_DATA = ROOT / "web" / "data"


def caller_of(args: argparse.Namespace) -> Caller:
    user = getattr(args, "user", None) or os.environ.get("ADVGRAPH_USER") or None
    ent = getattr(args, "entitlements", None) or os.environ.get("ADVGRAPH_ENTITLEMENTS") or ""
    return Caller.of(user=user, products=[x.strip() for x in ent.split(",") if x.strip()])


def _print(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def _write_files(files: dict[str, str], out: Path, doc: dict) -> None:
    assert_writable(doc, out)
    out.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def _fold_from(args: argparse.Namespace, adventure: str | None) -> dict | None:
    if getattr(args, "fold", None):
        return I.read_json(args.fold)
    if getattr(args, "log", None):
        log = I.read_json(args.log)
        entries = log["entries"] if isinstance(log, dict) else log
        opened = I.read_json(args.opened) if getattr(args, "opened", None) else None
        return api.fold(entries, adventure=adventure, opened=opened)
    return None


def render_to(adv: api.Adventure, kind: str, out: Path, *, lang: str | None, audience: str,
              fold: dict | None = None, seat: str | None = None) -> list[str]:
    doc = adv.document()
    result = adv.render(kind, lang=lang, audience=audience, fold=fold, seat=seat)
    if kind == "vault":
        _write_files(result, out, doc)
        return [str(out / k) for k in result]
    assert_writable(doc, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [str(out)]


# ------------------------------------------------------------------ build --

RENDER_PLAN = [
    # (kind, audience, lang, output relative to renders/, uses the example fold)
    ("foundry", "gm", "en", "foundry/{id}-en.json", False),
    ("foundry", "gm", "it", "foundry/{id}-it.json", False),
    ("canvas", "gm", "en", "{id}.canvas", False),
    ("canvas", "players", "en", "{id}.players.canvas", False),
    ("vault", "gm", "en", "vault-gm-en", False),
    ("vault", "players", "en", "vault-players-en", False),
    ("players", "players", "en", "players-view-s1-en.json", True),
    ("players", "players", "it", "players-view-s1-it.json", True),
]


def build(adir: Path, *, module: Path | None = None, check_only: bool = False, caller: Caller | None = None) -> dict:
    """Rebuild an adventure folder: [module ->] adventure.json -> <id>.rl -> checks -> renders.
    With ``check_only``, fail if any committed file differs from a fresh build."""
    caller = caller or Caller.anonymous()
    produced: dict[str, str] = {}
    overlay = adir / "overlay.json"
    if module:
        from .importers.openizakaya import convert
        doc, side = convert(module, I.read_json(overlay) if overlay.exists() else None)
        for rel, text in side.items():
            produced[rel] = text
    else:
        doc = I.read_json(adir / "adventure.json")
        doc.pop("issues", None)
        doc.pop("edits", None)
        for p in sorted((adir / "maps").glob("*.json")) if (adir / "maps").exists() else []:
            produced[f"maps/{p.name}"] = p.read_text(encoding="utf-8")
    aid = doc["adventure"]["id"]
    rl = adir / f"{aid}.rl"
    tmp_rl = adir / f".{aid}.building.rl"
    for suffix in ("", "-wal", ".wal"):
        Path(str(tmp_rl) + suffix).unlink(missing_ok=True)
    adv = api.load_document(doc, caller=caller, path=tmp_rl, maps_dir=adir)
    summary = adv.check()
    full = adv.document()
    produced["adventure.json"] = I.dumps(full)
    produced["CHECKS.md"] = checks_report(full, summary)
    # renders, from a store holding the checked document, with the maps alongside
    for rel, text in produced.items():
        if rel.startswith("maps/") and not check_only:
            (adir / rel).parent.mkdir(parents=True, exist_ok=True)
            (adir / rel).write_text(text, encoding="utf-8")
    adv.maps_dir = adir
    fold = None
    log = adir / "examples" / "tabula-log.json"
    if log.exists():
        opened_p = adir / "examples" / "opened.json"
        fold = api.fold(I.read_json(log)["entries"], adventure=aid,
                        opened=I.read_json(opened_p) if opened_p.exists() else None)
        produced["examples/fold.json"] = json.dumps(fold, ensure_ascii=False, indent=1) + "\n"
    for kind, audience, lang, rel, uses_fold in RENDER_PLAN:
        rel = rel.format(id=aid)
        result = adv.render(kind, lang=lang, audience=audience, fold=fold if uses_fold else None,
                            seat="s1" if uses_fold else None)
        if kind == "vault":
            for k, v in result.items():
                produced[f"renders/{rel}/{k}"] = v
        else:
            produced[f"renders/{rel}"] = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    adv.close()
    stale = []
    for rel, text in sorted(produced.items()):
        p = adir / rel
        old = p.read_text(encoding="utf-8") if p.exists() else None
        if old == text:
            continue
        if check_only:
            stale.append(rel)
            continue
        assert_writable(full, p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    if check_only:
        for suffix in ("", "-wal", ".wal"):
            Path(str(tmp_rl) + suffix).unlink(missing_ok=True)
        # the committed store must hold the committed document
        if rl.exists():
            with api.open_adventure(rl, caller=caller, read_only=True) as committed:
                if I.dumps(committed.document()) != produced["adventure.json"]:
                    stale.append(rl.name)
        return {"stale": stale, "checks": {k: v for k, v in summary.items() if k != "issues_list"}}
    for suffix in ("", "-wal", ".wal"):
        Path(str(rl) + suffix).unlink(missing_ok=True)
    os.replace(tmp_rl, rl)
    for suffix in ("-wal", ".wal"):
        if Path(str(tmp_rl) + suffix).exists():
            os.replace(str(tmp_rl) + suffix, str(rl) + suffix)
    return {"written": sorted(produced), "store": str(rl), "checks": {k: v for k, v in summary.items()
                                                                       if k != "issues_list"}}


def checks_report(doc: dict, summary: dict) -> str:
    title = doc["adventure"]["title"].get("en", doc["adventure"]["id"])
    lines = [f"# Checks: {title}", "",
             "Written by `advgraph build`: every issue the checks find in the graph, as stored in the `.rl` file.",
             "Warnings here are design feedback for the writer, not errors to hide.", "",
             f"**{summary['issues']} issues**: " + ", ".join(f"{v} {k}" for k, v in sorted(summary["by_severity"].items())),
             "", "| kind | severity | count | what it means |", "|---|---|---:|---|"]
    for k, v in summary["by_kind"].items():
        lines.append(f"| `{k}` | {C.SEVERITY[k]} | {v} | {C.ABOUT[k]} |")
    order = {"error": 0, "warning": 1, "info": 2}
    for sev in ("error", "warning", "info"):
        items = [i for i in doc.get("issues", []) if i["severity"] == sev]
        if not items:
            continue
        lines += ["", f"## {sev.capitalize()}s", ""]
        for i in sorted(items, key=lambda i: (order[i["severity"]], i["kind"], i["id"])):
            lines.append(f"- **{i['kind']}**: {i['detail']}")
    return "\n".join(lines) + "\n"


def export_web(adv: api.Adventure, out_dir: Path = WEB_DATA) -> dict:
    doc = adv.document()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{doc['adventure']['id']}.json"
    adv.export(path)
    (out_dir / "checks.json").write_text(json.dumps(C.browser_checks(), ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")
    from .render.canvas import render_canvas
    _, layout = render_canvas(doc, with_layout=True)
    (out_dir / f"{doc['adventure']['id']}.layout.json").write_text(json.dumps(layout, ensure_ascii=False) + "\n",
                                                                  encoding="utf-8")
    if adv.path:
        example = Path(adv.path).parent / "examples" / "fold.json"
        if example.exists():
            (out_dir / f"{doc['adventure']['id']}.fold.json").write_text(example.read_text(encoding="utf-8"),
                                                                        encoding="utf-8")
    datasets = sorted({p.stem for p in out_dir.glob("*.json")
                       if "." not in p.stem and p.stem not in ("checks", "datasets")})
    (out_dir / "datasets.json").write_text(json.dumps({"datasets": datasets}, indent=1) + "\n", encoding="utf-8")
    return {"file": str(path), "bytes": path.stat().st_size}


# ------------------------------------------------------------------- main --


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="advgraph", description=__doc__.split("\n")[0])
    ap.add_argument("--user", help="the caller's account id (else ADVGRAPH_USER)")
    ap.add_argument("--entitlements", help="productIds the caller holds, comma-separated (else ADVGRAPH_ENTITLEMENTS)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    imp = sub.add_parser("import", help="bring an adventure into a store")
    imp.add_argument("source", choices=["json", "openizakaya", "gm-central"])
    imp.add_argument("path")
    imp.add_argument("--store", help="the .rl file to write")
    imp.add_argument("--overlay", help="openizakaya: the overlay JSON merged over the conversion")
    imp.add_argument("--out", help="openizakaya: a folder for adventure.json and the maps")
    imp.add_argument("--id", help="gm-central: the adventure id")
    imp.add_argument("--title", help="gm-central: the adventure's title")
    imp.add_argument("--lang", default="en")
    imp.add_argument("--owner", help="gm-central: the owner (the graph is private to them)")
    imp.add_argument("--tabula-out", help="gm-central: write node statuses as adventure.mark entries here")

    for name in ("check", "export", "query", "export-web"):
        p = sub.add_parser(name)
        p.add_argument("store")
        if name == "export":
            p.add_argument("-o", "--out")
            p.add_argument("--public", action="store_true", help="refuse anything that is not open content")
        if name == "query":
            p.add_argument("cypher")
            p.add_argument("--params", help="JSON object")
            p.add_argument("--limit", type=int, default=200)
        if name == "export-web":
            p.add_argument("--out", default=str(WEB_DATA))

    rp = sub.add_parser("render")
    rp.add_argument("kind", choices=list(api.RENDERERS))
    rp.add_argument("store")
    rp.add_argument("-o", "--out", required=True)
    rp.add_argument("--lang")
    rp.add_argument("--audience", choices=["gm", "players"], default="gm")
    rp.add_argument("--fold", help="a fold JSON (advgraph fold)")
    rp.add_argument("--log", help="a Tabula party log (JSON list of entries, or {entries})")
    rp.add_argument("--opened", help="sealed handouts' opened contents, {entry id: content}")
    rp.add_argument("--seat")

    fp = sub.add_parser("fold")
    fp.add_argument("log")
    fp.add_argument("--opened")
    fp.add_argument("--adventure")

    bp = sub.add_parser("build")
    bp.add_argument("dir")
    bp.add_argument("--module", help="convert this OpenIzakaya module first")
    bp.add_argument("--check", action="store_true", help="fail if any committed file is stale")

    mp = sub.add_parser("mcp")
    mp.add_argument("--store", default=os.environ.get("ADVGRAPH_STORE"))

    cp = sub.add_parser("collection", help="collections of adventures (ofm-collection/1, MODEL.md §10)")
    csub = cp.add_subparsers(dest="ccmd", required=True)
    cc = csub.add_parser("check", help="validate manifests and check them against a library folder")
    cc.add_argument("manifest", nargs="+", help="collection.json files, or folders holding them")
    cc.add_argument("--library", help="the folder holding the adventures (default: the manifest's parent's parent)")
    cb = csub.add_parser("bundle", help="the manifest with each adventure's document inline")
    cb.add_argument("manifest")
    cb.add_argument("--library", required=True)
    cb.add_argument("-o", "--out", required=True)
    cb.add_argument("--public", action="store_true", help="refuse anything that is not open content")

    args = ap.parse_args(argv)
    caller = caller_of(args)
    try:
        return _run(args, caller)
    except AccessDenied as e:
        _print(e.as_dict())
        return 3
    except api.Rejected as e:
        _print(e.as_dict())
        return 4


def _collection(args: argparse.Namespace, caller: Caller) -> int:
    from . import collections as COL

    if args.ccmd == "check":
        worst = 0
        files = [f for m in args.manifest for f in COL.find(m)]
        if not files:
            _print({"error": "no collection.json found"})
            return 2
        for f in files:
            try:
                doc = COL.read(f)
            except M.ModelError as e:
                _print({"collection": str(f), "valid": False, "problems": e.problems})
                worst = max(worst, 2)
                continue
            lib = Path(args.library) if args.library else f.parent.parent
            issues = COL.check(doc, COL.library_records(lib))
            _print({"collection": doc["collection"]["id"], "valid": True, **COL.summary(issues), "issues_list": issues})
            if COL.summary(issues)["errors"]:
                worst = max(worst, 1)
        return worst
    doc = COL.read(args.manifest)
    COL.authorise_collection(doc, caller)
    want, docs = set(COL.member_ids(doc)), {}
    for p in sorted(Path(args.library).rglob("*")):
        if not p.is_file() or ".building." in p.name or p.suffix not in (".rl", ".json"):
            continue
        if p.suffix == ".json":
            raw = I.read_json(p)
            if raw.get("format") != M.FORMAT or raw["adventure"]["id"] not in want - set(docs):
                continue
            a = api.load_document(raw, caller=caller)
        else:
            a = api.open_adventure(p, caller=caller, read_only=True)
        with a:
            if a.id in want and a.id not in docs:
                docs[a.id] = a.document()
    out = COL.bundle(doc, docs)
    if args.public:
        COL.assert_bundle_public(out)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _print({"bundle": args.out, "adventures": len(docs), "references": len(out["adventures"]) - len(docs)})
    return 0


def _run(args: argparse.Namespace, caller: Caller) -> int:
    if args.cmd == "collection":
        return _collection(args, caller)
    if args.cmd == "import":
        if args.source == "json":
            doc = I.read_json(args.path)
        elif args.source == "openizakaya":
            from .importers.openizakaya import convert
            doc, side = convert(args.path, I.read_json(args.overlay) if args.overlay else None)
            if args.out:
                out = Path(args.out)
                for rel, text in side.items():
                    (out / rel).parent.mkdir(parents=True, exist_ok=True)
                    (out / rel).write_text(text, encoding="utf-8")
                I.write_json(doc, out / "adventure.json")
        else:
            from .importers.gm_central import convert
            meta = {k: v for k, v in {"id": args.id, "title": {args.lang: args.title} if args.title else None,
                                      "owner": args.owner or caller.user}.items() if v}
            doc, entries = convert(I.read_json(args.path), adventure=meta, lang=args.lang, tabula=bool(args.tabula_out))
            if args.tabula_out:
                Path(args.tabula_out).write_text(json.dumps(entries, ensure_ascii=False, indent=1) + "\n")
        if not args.store and not getattr(args, "out", None):
            raise SystemExit("give --store (and, for openizakaya, --out)")
        if args.store:
            Path(args.store).unlink(missing_ok=True)
            adv = api.load_document(doc, caller=caller, path=args.store)
            res = adv.check()
            res.pop("issues_list", None)
            _print({"store": args.store, **res})
            adv.close()
        return 0
    if args.cmd == "fold":
        log = I.read_json(args.log)
        _print(api.fold(log["entries"] if isinstance(log, dict) else log, adventure=args.adventure,
                        opened=I.read_json(args.opened) if args.opened else None))
        return 0
    if args.cmd == "build":
        res = build(Path(args.dir), module=Path(args.module) if args.module else None, check_only=args.check,
                    caller=caller)
        _print(res)
        return 1 if res.get("stale") else 0
    if args.cmd == "mcp":
        from .mcp_server import serve
        serve(args.store, caller)
        return 0
    adv = api.open_adventure(args.store, caller=caller, read_only=args.cmd in ("export", "query", "export-web"))
    with adv:
        if args.cmd == "check":
            res = adv.check()
            res.pop("issues_list", None)
            _print(res)
        elif args.cmd == "export":
            doc = adv.export(args.out, public=args.public)
            if not args.out:
                sys.stdout.write(I.dumps(doc))
        elif args.cmd == "query":
            _print(adv.query(args.cypher, json.loads(args.params) if args.params else None, limit=args.limit))
        elif args.cmd == "export-web":
            _print(export_web(adv, Path(args.out)))
        elif args.cmd == "render":
            fold = _fold_from(args, adv.id)
            _print({"wrote": render_to(adv, args.kind, Path(args.out), lang=args.lang, audience=args.audience,
                                       fold=fold, seat=args.seat)[:5]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
