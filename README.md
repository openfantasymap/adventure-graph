# adventure-graph

**A tabletop adventure saved once, as one [Relate](https://github.com/relatedb/relate) graph file, and
rendered anywhere: Foundry, Obsidian, a Markdown vault, a players' view, AOTM's table, OpenIzakaya.**
VTTs are renderers: the adventure lives in the graph, play state lives in the party's
[Tabula](https://github.com/openfantasymap/table-protocol) log, which cites the graph's node ids.

![The viewer, Story lens: The Crooked Milestone act by act, one row per regular, with a scene in focus](docs/screenshots/desktop-gm.png)

First prototype. The first adventure in it is **[The Crooked Milestone](adventures/crooked-milestone/)**
(CC BY 4.0, by Marco Montanari), converted from its OpenIzakaya module. Its check results are in
[CHECKS.md](adventures/crooked-milestone/CHECKS.md).

- **The model:** [docs/MODEL.md](docs/MODEL.md). Scenes, acts, locations, NPCs, factions, clues,
  secrets, items, handouts, maps, pregens, hooks, levers, clocks, trackers and honours as nodes; "leads to",
  "reveals", "points to", "knows", "is in", "appears in" and the rest as edges. Every node and edge has
  a visibility (gm, players, or some characters); text is EN/IT; rules (SRD 5.2.1 checks, statblocks)
  are separate nodes named by system; every node keeps its provenance and source. An NPC or a
  pregen may carry a real character sheet (revision 1.3, MODEL.md §2.4): the application's raw sheet,
  GM-only unless it says otherwise, never in a players' result while it is.
- **The interchange:** `ofm-adventure/1` JSON, [schemas/adventure-graph-1.schema.json](schemas/adventure-graph-1.schema.json).
  The `.rl` file is the working copy; JSON is what is published. `.rl → JSON → .rl` gives the same bytes.
- **Collections** (revision 1.4, MODEL.md §10): one book, several adventures. A small manifest,
  `ofm-collection/1` ([schema](schemas/adventure-collection-1.schema.json)), names them in order with
  the book's page or section (an anthology of missions, a campaign, a series), opens by the same
  tiers as an adventure, and has its own checks (`advgraph collection check`); a bundle carries the
  adventures inline (`advgraph collection bundle`).
- **Play state:** [docs/TABULA.md](docs/TABULA.md). Entries cite `adv:<adventure>/<node>`; a fold of
  the log gives what the table, and each seat, has seen, been given, or resolved.
- **gm-central:** its adventure graph (acts and scenes, positions, preconditions, attached NPCs, clocks,
  trackers and files) imports without loss: `adventure_graph/importers/gm_central.py`.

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

`web/` is a small viewer on Relate's WASM build (vendored, unmodified, from Strata). It reads the
adventure in four **lenses** instead of one picture of everything:

- **Story**: acts left to right, a row per thread of scenes (`data.thread` or `data.regular`, else a
  chain of `leads_to`, else a shared flag such as `opening`), only the flow of play: what comes next,
  which scenes open only once a clue is found (a lock), and dotted lines from the scene where that
  clue is found. A graph whose acts and scenes carry `layout` x/y (gm-central's) is drawn at those
  positions instead. On a phone it is a list.
- **Mystery**: each secret with the clues that point to it and where each one is found, and the three
  clue count (amber below three).
- **Cast**: who is in which scene, act by act, grouped by faction.
- **Places**: the places nested by `is_in`, with who and what is in each.

Picking anything focuses it: its neighbours light up, the rest fades, and the lines between them get
their labels. The layout is hand-rolled (layered, with orthogonal routing through the gaps between
rows and columns: `web/story.js`), deterministic and the same on every load. The check results are
marked on the nodes they concern, and the Checks tab jumps to them. **GM / Players**: the players'
view shows only what is open and what a seat and the table have found by the example evening's
Tabula log; its rows never carry a GM-only property, and the browser test scans the whole page for
every GM-only string. Light and dark themes; a Cypher console for the GM.

```bash
uv run advgraph export-web adventures/crooked-milestone/crooked-milestone.rl
python3 -m http.server 8843 --bind 127.0.0.1 -d web      # http://127.0.0.1:8843/
docker run --rm -v "$PWD":/app -w /app node:22-slim node tests/web_smoke.mjs    # the WASM build and the layout under Node
```

URL parameters: `?lens=story|mystery|cast|places`, `?players`, `?seat=s2`, `?lang=it`, `?node=<id>`,
`?theme=light|dark`, `?data=<an ofm-adventure/1 file>`; `?embed` drops the title, `?lock` the GM /
players switch. An embedding page (gm-central, AOTM) can drive it with `postMessage`
(`{advgraph: "select", id}`, `"lens"`, `"audience"`, `"theme"`, `"load"` with a document) and hears
`{advgraph: "ready"}` and `{advgraph: "selected", id}`; messages are taken from, and sent to, the parent
at `?origin` only. The page holds the whole document it is given: for a players' screen, give it the
players' export (`advgraph render json --audience players`), not the GM's file.

It is meant to be served locally; nothing is deployed.

![The Mystery lens: each secret, its clues and where they are found](docs/screenshots/desktop-mystery.png)

![The viewer at 390 px, players' view](docs/screenshots/phone-players.png)

## Library

gm-central (and anything else) uses the package directly: `api.open_adventure(path, caller=...)`,
then `query`, `describe`, `check`, `propose`, `revert`, `render`, `fold`, `players_view`, `export`
([adventure_graph/api.py](adventure_graph/api.py)). Every call goes through the caller's entitlements.

## Templates

Four starting points, `ofm-adventure/1` skeletons in [adventure_graph/templates/](adventure_graph/templates/),
original, in English and Italian, dedicated to the public domain (CC0 1.0): **mystery** (3 secrets x 3
clues across 3 scenes and 2 NPCs), **heist** (target, crew roles, obstacles, complications, the
getaway), **tavern-evening** (regulars, rumours as clues, the undercurrent; shaped like an OpenIzakaya
module) and **dungeon-delve** (rooms as locations, keys and locks as `requires`). Every check passes on
each as it is; the names in [brackets], on nodes tagged `placeholder`, are what the GM replaces.
`templates.instantiate("mystery", adventure_id=..., owner=..., title=...)` makes an adventure of
one's own from one (gm-central serves them as adventure presets).

## Purchased content

Graphs derived from a bought product (DriveThruRPG, itch.io) are `entitled`: personal use of the
buyer (or of other verified owners, if shared), refused without the entitlement, never exported or
rendered into a public place, never in this repository. Commercial OnToRag datasets live only in
private repositories. Details: MODEL.md §6. The tests use an invented product.

## Licences

- **Code: Apache-2.0** ([LICENSE](LICENSE)), as Strata and Relate, so other tools (gm-central, a Foundry
  module, a VTT) can embed the library and read the format.
- **The model, the schema and the docs: CC BY 4.0** ([LICENSES/CC-BY-4.0.txt](LICENSES/CC-BY-4.0.txt)),
  as Tabula's spec.
- **Adventures:** their own licence; The Crooked Milestone is CC BY 4.0 (its [CREDITS](adventures/crooked-milestone/CREDITS.md)).
- `web/vendor/relate-wasm`: Apache-2.0 (Relate). See [NOTICE](NOTICE).

The repository name is `openfantasymap/adventure-graph` (a possible alternative: `openfantasymap/trama`,
"plot" and "weft" in Italian: shorter, but it explains itself less).
