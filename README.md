# adventure-graph

**A tabletop adventure saved once, as one [Relate](https://github.com/relatedb/relate) graph file, and
rendered anywhere: Foundry, Obsidian, a Markdown vault, a players' view, AOTM's table, OpenIzakaya.**
VTTs are renderers: the adventure lives in the graph, play state lives in the party's
[Tabula](https://github.com/openfantasymap/table-protocol) log, which cites the graph's node ids.

![The viewer: The Crooked Milestone's graph in Relate's WASM build, GM view, with a secret selected](docs/screenshots/desktop-gm.png)

First prototype. The first adventure in it is **[The Crooked Milestone](adventures/crooked-milestone/)**
(CC BY 4.0, by Marco Montanari), converted from its OpenIzakaya module. Its check results are in
[CHECKS.md](adventures/crooked-milestone/CHECKS.md).

- **The model:** [docs/MODEL.md](docs/MODEL.md). Scenes, acts, locations, NPCs, factions, clues,
  secrets, items, handouts, maps, pregens, hooks, levers, clocks and trackers as nodes; "leads to",
  "reveals", "points to", "knows", "is in", "appears in" and the rest as edges. Every node and edge has
  a visibility (gm, players, or some characters); text is EN/IT; rules (SRD 5.2.1 checks, statblocks)
  are separate nodes named by system; every node keeps its provenance and source.
- **The interchange:** `ofm-adventure/1` JSON, [schemas/adventure-graph-1.schema.json](schemas/adventure-graph-1.schema.json).
  The `.rl` file is the working copy; JSON is what is published. `.rl → JSON → .rl` gives the same bytes.
- **Play state:** [docs/TABULA.md](docs/TABULA.md). Entries cite `adv:<adventure>/<node>`; a fold of
  the log gives what the table, and each seat, has seen, been given, or resolved.
- **gm-central:** [docs/GM-CENTRAL.md](docs/GM-CENTRAL.md). Its adventure graph imports without loss;
  the doc maps every gm-central resource to its owner (Relate, Tabula, AOTM, the scribe) and makes
  gm-central the entitlement broker for purchased content.

## How it uses Relate

As [Strata](https://github.com/openhistorymap/strata) does:

- **one `.rl` file per adventure**, opened in-process (Python package, `relate` CLI, MCP), and in the
  browser through Relate's WASM build (in memory, from the JSON export);
- **checks as Cypher** inside the store, their results kept in the file as `Issue` nodes;
- **edits as transactions**: checked before and after, refused with the evidence (the issues they would
  cause), logged as `Edit` nodes and revertible.

## Setup

Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run advgraph query adventures/crooked-milestone/crooked-milestone.rl \
  "MATCH (s:Secret) OPTIONAL MATCH (c:Node)-[:POINTS_TO|REVEALS]->(s) RETURN s.id, count(DISTINCT c) AS clues ORDER BY clues"
uv run advgraph check adventures/crooked-milestone/crooked-milestone.rl
uv run pytest
```

## The command line

```bash
advgraph import json adventure.json --store a.rl                 # ofm-adventure/1 -> a store (checked)
advgraph import openizakaya <module dir> --overlay overlay.json --out <dir> --store a.rl
advgraph import gm-central graph.json --store a.rl --owner u-1 --tabula-out marks.json
advgraph check a.rl                                              # every check, stored as Issue nodes
advgraph export a.rl -o a.json [--public]                         # the store as JSON
advgraph render foundry|canvas|vault|players|json|gm-central a.rl -o OUT \
         [--audience players] [--lang it] [--log party-log.json --seat s1 --opened opened.json]
advgraph query a.rl "MATCH ..."                                  # read-only Cypher
advgraph fold party-log.json --opened opened.json                # Tabula -> node states
advgraph build adventures/crooked-milestone [--module <dir>] [--check]   # JSON -> .rl -> checks -> renders
advgraph export-web a.rl                                         # web/data/ for the viewer
advgraph mcp --store a.rl                                        # the MCP server, stdio
```

`--user` and `--entitlements` (or `ADVGRAPH_USER`, `ADVGRAPH_ENTITLEMENTS`) say who is asking; the
application in front sets them (MODEL.md §6).

## Renderers

| renderer | gives | notes |
|---|---|---|
| `foundry` | a Foundry v13 **Adventure** document per language | the shape of openizakaya-foundry's `build-adventure.mjs`, built from the graph: a journal per kind with a page per node, `@UUID` links for edges, GM fields in `<section class="secret">`, the venue as a scene (walls, doors, lights, seats) from its `ofm-scene/1` map, the cast in flags |
| `canvas` | a [JSON Canvas 1.0](https://jsoncanvas.org/spec/1.0/) board | acts across the top with their scenes, one group per kind below, colours by kind, GM-only nodes marked; opens in Obsidian |
| `vault` | a Markdown folder (an Obsidian vault) | a note per node with frontmatter (id, ref, kind, visibility), `[[wiki-links]]`, links in and out, the GM's notes; `--audience players` drops everything GM-only; includes a canvas of file nodes |
| `players` | the players' view, JSON | from a Tabula fold: what the table, or one seat, knows |
| `json` | `ofm-adventure/1` | `--audience players` for the players' share |
| `gm-central` | gm-central's AdventureGraph JSON | so gm-central can sit on the graph unchanged |

The Crooked Milestone's renders are committed in [adventures/crooked-milestone/renders/](adventures/crooked-milestone/renders/)
and CI rebuilds and compares them (`advgraph build --check`).

Not yet: PDF (the vault through pandoc is the likely path), Universal VTT for maps (it needs a raster
image the module does not have), ink/Twee for scripted scenes, and OpenIzakaya modules generated back
from the graph.

Every players' render is tested by scanning it for every GM-only string of the adventure
(`tests/test_render.py`, and in the browser `tests/viewer.e2e.mjs`).

## Give it to an agent

`advgraph mcp` serves the adventure over MCP (fastmcp, like Strata's): `adventure_info`, `query`,
`describe` (gm or players), `issues`, `check`, `explain_issue`, `propose_edit`, `history`, `revert`,
`fold`, `players_view`, `render`. Results for the GM carry `"audience": "gm"` and a GM-ONLY note;
`players_view` and `audience=players` hold nothing GM-only. A refused edit returns the issues it
would cause. The caller's entitlements are the server's, never a tool argument.

```bash
claude mcp add adventure -- uv run --directory "$PWD" advgraph mcp --store adventures/crooked-milestone/crooked-milestone.rl
```

## In the browser

`web/` is a small viewer on Relate's WASM build (vendored, unmodified, from Strata): the graph drawn
on the canvas layout, a **GM / Players** toggle (players see the open nodes and what seat s1 learned in
the example evening), the stored checks and the same Cypher checks run in the browser, and a Cypher
console.

```bash
uv run advgraph export-web adventures/crooked-milestone/crooked-milestone.rl
python3 -m http.server 8843 --bind 127.0.0.1 -d web      # http://127.0.0.1:8843/
docker run --rm -v "$PWD":/app -w /app node:22-slim node tests/web_smoke.mjs    # the WASM build under Node
```

It is meant to be served locally; nothing is deployed.

![The viewer at 390 px, players' view](docs/screenshots/phone-players.png)

## Library

gm-central (and anything else) uses the package directly: `api.open_adventure(path, caller=...)`,
then `query`, `describe`, `check`, `propose`, `revert`, `render`, `fold`, `players_view`, `export`
([adventure_graph/api.py](adventure_graph/api.py)). Every call goes through the caller's entitlements.

## Purchased content

Graphs derived from a bought product (DriveThruRPG, itch.io) are `entitled`: personal use of the
buyer (or of other verified owners, if shared), refused without the entitlement, never exported or
rendered into a public place, never in this repository. Commercial OnToRag datasets live only in
private repositories. Details: MODEL.md §6 and GM-CENTRAL.md §5. The tests use an invented product.

## Licences

**Proposed, open for the user to decide:**

- **Code: Apache-2.0** ([LICENSE](LICENSE)), as Strata and Relate. The alternative is
  GPL-3.0-or-later, as Tabula and OpenIzakaya's engine: it would keep forks of the tooling open, at the
  price of making the library harder to embed in other people's tools (gm-central, a Foundry module).
- **The model, the schema and the docs: CC BY 4.0** ([LICENSES/CC-BY-4.0.txt](LICENSES/CC-BY-4.0.txt)),
  as Tabula's spec.
- **Adventures:** their own licence; The Crooked Milestone is CC BY 4.0 (its [CREDITS](adventures/crooked-milestone/CREDITS.md)).
- `web/vendor/relate-wasm`: Apache-2.0 (Relate). See [NOTICE](NOTICE).

The repository name is `openfantasymap/adventure-graph` (a possible alternative: `openfantasymap/trama`,
"plot" and "weft" in Italian: shorter, but it explains itself less).
