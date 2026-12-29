# The adventure graph model (`ofm-adventure/1`)

An adventure is saved **once**, as a graph: the preparation of a tabletop adventure, system-neutral, in
one [Relate](https://github.com/relatedb/relate) file (`.rl`). Foundry, Obsidian, a Markdown folder, a
PDF, AOTM's table and OpenIzakaya are ways of drawing it. What happens at the table is not in the
file: it is the party's [Tabula](https://github.com/openfantasymap/table-protocol) log, whose entries
cite the graph's node ids ([TABULA.md](TABULA.md)).

- **The working file** is the `.rl` store: Cypher, transactions, checks and edits, as in
  [Strata](https://github.com/openhistorymap/strata).
- **The published interchange** is JSON, `ofm-adventure/1`, with a schema:
  [`schemas/adventure-graph-1.schema.json`](../schemas/adventure-graph-1.schema.json). It round-trips
  with the store: `.rl → JSON → .rl → JSON` gives the same bytes (`tests/test_interchange.py`).

This document and the schema are CC BY 4.0. It is a first prototype: everything here is open for
the user to change.

## 1. A document

```json
{
 "format": "ofm-adventure/1",
 "revision": "1.0",
 "adventure": { "id": "crooked-milestone", "title": {"en": "The Crooked Milestone", "it": "Il Miliario Storto"},
                "version": "1", "languages": ["en", "it"], "tier": "public", "licence": "CC-BY-4.0",
                "credits": [...], "sources": [...], "systems": ["srd-5.2.1"],
                "rulesets": ["dnd-5.2"], "multiRuleset": false },
 "nodes": [ { "id": "c_beast", "kind": "clue", "name": {...}, "text": {...}, "visibility": "players",
              "disclosure": "revealed", "data": {"subject": "beast"},
              "gm": {"truth": "false", "behind": {"en": "There is no beast...", "it": "..."}},
              "provenance": {"origin": "openizakaya:crooked-milestone/data/notes.json#/notes/3",
                             "source": "crooked-milestone"} } ],
 "edges": [ { "from": "conv-courier-sefa", "type": "reveals", "to": "c_beast", "visibility": "players",
              "data": {"line": "cm-cs-03"} } ],
 "issues": [ ... ],   "edits": [ ... ]
}
```

**Versioning.** `format` names the major version; `revision` is `1.<n>`. Revisions only add: new
optional fields, new kinds, new relationship types. A reader of 1.x reads 1.y and treats an unknown
kind or relationship type as a generic node or link. A breaking change is `ofm-adventure/2`.
`adventure.version` is the adventure's own version (what a Tabula entry may pin, §6).
Revision **1.1** adds the `honour` kind (§2.3). Revision **1.2** adds the adventure's rulesets
(§5.1): `adventure.rulesets`, `multiRuleset`, `compatibleRulesets` and `sources[].ruleset`. A document
says `1.2` only when it uses one of them: a file with no ruleset is written exactly as before
(`interchange.revision_of`), so nothing that existed changes by a byte.

Revision **1.3** adds a character **sheet** on `npc` and `pregen` nodes (§2.4), and two notes
about it (§7). A document says `1.3` only when a node has a sheet: every other file is written
exactly as before.

Revision **1.4** adds a second document, the **collection** manifest (`ofm-collection/1`, §10):
one book, several adventures. Adventure documents do not change (they stay at 1.3 at most, and a
collection never adds a field to them).

## 2. Nodes

Every node has:

| Field | | |
|---|---|---|
| `id` | required | Stable, `[a-z0-9][a-z0-9._-]*`, unique in the adventure. Tabula entries cite it; never reuse one for something else. Imports keep the source's own ids (OpenIzakaya note ids, gm-central UUIDs). |
| `kind` | required | One of the kinds below (§2.1). In the store: the labels `:Node:<Label>`. |
| `name` | required | Localised text: `{"en": "...", "it": "..."}`. |
| `text` | | Localised: the node's main text, as visible as the node. |
| `visibility` | default `gm` | `gm` (only the GM), `players` (players may see it), `pcs` (only the characters in `visible_to`). |
| `visible_to` | with `pcs` | Pregen (or character) ids. |
| `disclosure` | default `revealed` | For players-visible nodes: `open` (players know it from the start: the inn, the menu, the credits) or `revealed` (they see it once the Tabula log says it reached them). |
| `system` | system nodes | The rules system a system-specific node belongs to (§2.2). |
| `tags` | | Free labels. |
| `layout` | | `{x, y, w, h}` on a canvas (gm-central's positions; JSON Canvas). |
| `data` | | Fields of the kind, **as visible as the node**. |
| `gm` | | Fields **only the GM** ever sees, whatever the node's visibility: a clue's truth, an NPC's wants, a scene's GM notes. |
| `play` | | A play-state snapshot imported from a tool that kept it with the prep (gm-central's status, clock and tracker values). It belongs in Tabula; renderers show it to the GM only. |
| `sheet` | `npc`, `pregen` | (1.3) A character sheet: `{ruleset, template, visibility, public, data}` (§2.4). GM-only unless it says otherwise. |
| `provenance` | | Where the node came from (§5). |

Field values (in `data`, `gm`, `play`) are text, numbers, booleans, lists of one of those, or
localised text. Keys are `[a-z][a-zA-Z0-9]*`: no underscores, which is what makes the store's flat
properties unambiguous (§4). A field ending in `Ref` (a string) or `Refs` (a list) names other nodes;
the `dangling_ref` check follows it. Text may link nodes as `[[node-id]]` or `[[node-id|shown words]]`.

### 2.1 Kinds

| kind | Relate label | what it is | its usual fields |
|---|---|---|---|
| `act` | Act | a part of the adventure: an evening, a session, a chapter (gm-central's act) | data.n, data.start |
| `scene` | Scene | a unit of play: a beat, an encounter, a conversation, an opening (gm-central's scene) | data.start, data.conflict (`fight`, `opposition`: §2.4), gm.notes |
| `location` | Location | a place, at any scale | data.seats |
| `npc` | NPC | a person (or creature) the GM plays | data.role, data.looks, data.offstage, gm.wants; `sheet` (§2.4) |
| `faction` | Faction | a group | |
| `clue` | Clue | something the players can learn | gm.truth (`true`, `half`, `false`), gm.behind |
| `secret` | Secret | a truth to be discovered (players, revealed), or background (gm) | data.clueRule |
| `item` | Item | a thing in the fiction | |
| `handout` | Handout | something given to players: a letter, a map, the menu | data.to |
| `map` | Map | a map or battle map | data.format (`ofm-scene/1`, `uvtt`), data.files, data.url |
| `pregen` | Pregen | a pregenerated character | `sheet` (§2.4); data.sheet (a reference to a sheet kept elsewhere) |
| `hook` | Hook | a lead out of the adventure, or into the next one | gm.text |
| `lever` | Lever | what the place gives the party: a room, a job, a contact, a favour | data.lever, data.price, gm.condition |
| `clock` | Clock | a progress clock (definition; its filled segments are play state) | data.totalSegments, data.clockType |
| `tracker` | Tracker | a tracked number (definition; its value is play state) | data.max, data.icon |
| `asset` | Asset | any other file attached to a node | data.url, data.fileType |
| `honour` | Honour | (1.1) an honour the GM may give players at the end of the adventure (§2.3) | data.criteria, data.icon |

### 2.2 System-specific content

The graph is system-neutral. Rules live in **their own nodes**, each naming its system in `system`,
so a table without rules (or with others) drops a subgraph and nothing else:

| kind | Relate label | |
|---|---|---|
| `ruleset` | Ruleset | the rules system: its attribution, how its hints are meant (gm) |
| `check` | Check | a suggested check: data.check (`Wisdom (Insight)`), data.dc; `at` a scene, `points_to` what it reveals, `in_rules` its ruleset |
| `statblock` | Statblock | statistics an NPC uses: data.srdName (`Tough`), or a sheet; `(:NPC)-[:USES_STATS]->(:Statblock)` |

The three clue rule counts checks, but says when a secret has three clues only with the optional
rules (`three_clue_rule_rules`).

### 2.3 Honours

*Added in revision 1.1.* An **honour** is something the GM may give a player at the end of the
adventure, for what their character did: "Witness at the bedside", "Walked the Low Road". The
adventure suggests them; the GM decides, at the table, who gets which (AOTM's "End the adventure:
honours"). Giving one is play, so it is not in the graph: it is in the party's Tabula log
([TABULA.md](TABULA.md) §5), and the credential the player keeps is issued by the platform.

| field | | |
|---|---|---|
| `name` | required | the honour's name, localised |
| `text` | | what it means, as the player reads it on their honour (localised) |
| `data.criteria` | | what earns it (localised): "Kept Oduya alive through the night" |
| `data.icon` | | one key of the honour icons: `laurel` (default), `star`, `shield`, `key`, `lantern`, `quill`, `boot`, `candle`, `compass`, `crown`, `heart`, `eye` |
| `gm.notes` | | for the GM: when it fits, what to look for |

* **Icons** are a fixed, original set dedicated to the public domain (CC0 1.0):
  [`adventure_graph/honour_icons.py`](../adventure_graph/honour_icons.py) draws them, and
  [`web/icons/honours/`](../web/icons/honours/) has them as SVG. An icon outside the set is a
  validation error; a missing one is `laurel`.
* **Visibility.** An honour is usually `players` with disclosure `revealed`: the players do not see
  it until it is given (the award cites it, which reveals it), and then it is theirs to read. One
  that would spoil the adventure if read early stays hidden the same way; a `gm` honour can still be
  given, but the award may not cite it (Tabula §21.3), so the players' view never shows it.
* **Links** are optional: `relates_to` from the honour to the scene, NPC or secret it is about
  (`data.relation`: `for`). No check asks for them.

### 2.4 Sheets

*Added in revision 1.3.* "NPCs, given a base ruleset, can have a real character sheet." An `npc` or a
`pregen` node may carry one (any other kind: a validation error):

```json
"sheet": {"ruleset": "dnd-5.2", "template": "dnd5e", "visibility": "gm", "public": ["attributes.hp", "portrait"],
          "data": {"name": "Captain Ilse Varn", "type": "npc", "system": {"attributes": {"hp": {"value": 27, "max": 27}}}, "items": []}}
```

| field | | |
|---|---|---|
| `template` | required | the sheet template the application's characters of that ruleset use: AOTM's template slug (`dnd5e`, `bitd`), or `essential` for a ruleset with no dedicated sheet. A slug: `[a-z0-9][a-z0-9_.-]*`. |
| `ruleset` | optional | one of the application's ruleset ids (§5.1). Absent: a sheet for any ruleset (the essential sheet of an adventure with none). |
| `visibility` | `gm` or `players` | who may have the sheet, **whatever the node's own visibility**. Default: `gm` on an `npc`, `players` on a `pregen`; the canonical form writes it out. |
| `public` | optional | up to 32 field names (the application's: AOTM uses its live-table slot ids, `tracks.hp`, and `portrait`): what a **card** the GM shows the players may hold of a GM-only sheet. The library gives them no meaning and never builds the card. |
| `data` | required | the raw sheet in that template's format, **kept as it is**: an object of plain JSON, at most 256 KiB as canonical JSON and 32 levels deep. Not the flat field values of `data`/`gm`: the library never looks inside. Keep pictures as links. |

* **Prep, not play.** The sheet is the character as prepared. What happens to them at the table (hit
  points lost, a condition) is play state: an application copies the sheet into an instance of its
  own when the GM brings the NPC in, and changes that. Nothing a table does writes `sheet`.
* **GM-only by default, with its own flag.** A `gm` sheet never leaves the GM's view, also on a node
  the players can see: Captain Varn's name and looks are theirs, her hit points are not. A `players`
  sheet is in the players' view **when its node is** (open, or revealed by the log): that is a
  pregen's, by default, so a player can read the character before choosing it; a GM may set an
  NPC's to `players` to hand the whole sheet over. `model.players_sheet`, `render.common.audience_view`
  and `Adventure.sheet(node, audience=)` are the three places that decide; the players' export, the
  players' view, the players' vault, canvas and Foundry Adventure take what `audience_view` leaves.
  (The reservation in 1.2 said "as visible as the node"; the flag replaces that: a visible NPC is the
  usual case, and their sheet is the usual secret.)
* **The library checks the shape and the bounds, nothing else.** It does not know sheet formats, nor
  which templates exist, nor whether a template fits a ruleset: the application does (gm-central
  checks the template against the ruleset before the edit; its ECOSYSTEM.md §7.16).
* **In the store** (§4): `sheet_ruleset`, `sheet_template`, `sheet_visibility`, `sheet_public` (a
  list) and `sheet_data` (the raw sheet as one JSON text), so Cypher can ask
  `MATCH (n:NPC) WHERE n.sheet_template IS NULL` without reading a sheet. The viewer's store keeps the
  first three only: the page never holds a sheet's data in a query's rows, and the players' rows carry
  nothing of a GM-only sheet (`web/queries.js`).
* **Edits** (§8): `update_node` with `set.sheet` merges the sheet's own fields one by one
  (`{"sheet": {"visibility": "players"}}` changes that alone; a `null` removes a field); `data` is
  replaced whole, never merged; `"sheet": null` removes the sheet. The edit log keeps what a sheet
  was (so a revert puts it back): it is the GM's, and is in no players' result.
* **Two notes** (§7, severity `info`, so they never refuse an edit): `npc_no_sheet`, an NPC who
  `appears_in` a **scene marked as a fight or an opposition** and has no sheet; `sheet_other_ruleset`,
  a sheet whose `ruleset` is not one of `adventure.rulesets` (silent when the adventure has none). A
  scene is marked with `data.conflict`: `fight` or `opposition` (or one of those two words among its
  `tags`); nothing else reads it.
* **Renders.** The Foundry Adventure gives each NPC or pregen with a sheet an **Actor** holding only
  what maps without knowing the system: the name, the portrait (when `data.img` is an http(s) link),
  and in `flags.adventure-graph`: the node and its `ref`, its notes, its tracks as `resources`
  (`{key, label, value, max}`, read by shape: AOTM's `system.tracks`, and `{value, max}` pairs under
  `system.attributes` / `system.resources`), the journal page, and the raw sheet
  (`sheet.data`). `system` and `items` stay empty and the type is `npc` (a pregen: `character`;
  `render("foundry", actor_types=…)` for a system that names them otherwise): filling a system's
  own data is done inside Foundry, where the system is known (AOTM's Character Vault maps a sheet
  onto an actor there). A players' Adventure holds only the actors of players' sheets. An adventure
  with no sheet renders exactly as before (`actors: []`, no Actor folder). The vault, the canvas and
  gm-central's graph do not show sheets.
* **As linked data.** The library has no JSON-LD export. An application that writes one has the
  terms already: the node is an `rpg:Character` (an `rpg:Actor`), `rpg:usesRuleSet` its sheet's
  ruleset, `rpg:hasAttributeValue` its values. None is invented here.

## 3. Relationships

Every edge has `from`, `type`, `to`, `visibility` (`gm` default, or `players`), and optionally `id`,
`data`, `gm`. Players see an edge only if it is `players` and both its ends are visible to them.

| type | from → to | means |
|---|---|---|
| `leads_to` | scene/act → scene/act; clue → scene; hook → anything | flow of play (data.flow: `linear`, `branch`, `optional`; gm.precondition); a clue opens a scene (data.join, data.ask) |
| `reveals` | scene/check/npc/handout/item → clue/secret/... | where the players can learn it (data.line: the line that says it) |
| `points_to` | clue/check/item/handout → secret | the clue leads to that conclusion (the three clue rule counts these) |
| `knows` | npc/faction → clue/secret | who can tell it |
| `hides` | npc/faction → secret | what they keep |
| `is_in` | anything → location | where it is |
| `appears_in` | npc/faction/item → scene/act | who is on stage |
| `part_of` | scene → act/scene; secret → secret; location → location | containment (gm-central's parentActId) |
| `member_of` | npc → faction | |
| `offers` | npc/scene/act/location → hook/lever | |
| `has` | npc/faction/location → item | |
| `given_to` | handout/item → pregen | a handout's recipient |
| `hands_out` | scene/act → handout | when it is given (data.to: `table`) |
| `requires` | scene/hook → clue/item | what must be found first |
| `depicts` | map/asset → location/scene | |
| `uses_stats` | npc → statblock | |
| `at` | check → scene | |
| `in_rules` | check/statblock → ruleset | |
| `attached_to` | clock/tracker/asset → node | gm-central's attached clocks, trackers, files |
| `relates_to` | anything → anything | data.relation says how (overhears, feeds, against...) |

## 4. In the store

One `.rl` file per adventure. The schema is [`schema.cypher`](../adventure_graph/schema.cypher):

```
(:Adventure {id, version, title_<lang>, meta})               meta: the adventure record, as JSON
(:Node:<Label> {id, kind, visibility, disclosure, ...})       every node (a sheet: sheet_template, sheet_data…, §2.4)
(a:Node)-[:<TYPE> {visibility, id?, d_*, gm_*}]->(b:Node)
(:Issue {id, kind, severity, detail, nodes})-[:INVOLVES {position}]->(:Node)
(:Edit {id, ts, op, author, status, args, note})-[:TOUCHED]->(:Node)
```

Properties are flat, so Cypher reads them directly: `name_en`, `text_it`, `d_<key>` and
`d_<key>_<lang>` (data), `gm_<key>[_<lang>]`, `play_<key>`, `prov_<key>`, `layout_x`. Because keys
have no underscores, `d_role_it` can only be `data.role.it`. `adventure_graph.model.flatten_node` /
`unflatten_node` are the two directions; `web/loader.js` repeats the first for the browser.

## 5. Provenance, licences and sources

**Per node**, `provenance` says where it came from:

| field | |
|---|---|
| `origin` | the input it was converted from: a file and a JSON path (`openizakaya:crooked-milestone/data/people/oduya.json#/notes/1`), or `overlay.json` for design work added in the conversion |
| `source` | the id of one of `adventure.sources`: the published work it derives from |
| `page`, `pageEnd`, `pageLabel`, `section`, `chunk` | the passage: physical page index, printed page label, heading path (`Part 1 > The Lamp Room`), the OnToRag chunk |
| `credit`, `licence`, `url`, `changes` | when they differ from the adventure's |

`source` with the passage fields is an [`orp:Mention`](https://ontorag.org/provenance/) of the node
in that source: `orp:attestedIn` the source, an `orp:PageSelector` (`orp:pageStart` = `page`,
`orp:pageLabel`), an `orp:SectionSelector` (`orp:headingPath` = `section` split on ` > `), and
`orp:inChunk`. The GM view links a node to its passage through the source's `packId`.

**Per adventure**, `licence` and `credits` (CC BY attribution lines, the SRD's), and `sources`:

```json
{"id": "lantern", "platform": "drivethrurpg", "productId": "drivethrurpg:999001",
 "packId": "fictive-lantern-heist", "title": "The Gilded Lantern Heist", "publisher": "Fictive Press",
 "licence": "commercial", "dataset": "github:example-org/fictive-lantern-private", "datasetVisibility": "private"}
```

`platform` is `drivethrurpg`, `itchio`, `open` (an open licence: CC BY, CC0, an SRD) or `own`;
`productId` is the marketplace's id, namespaced by platform; `packId` is the
[OnToRag](https://github.com/openfantasymap/ontorag-mcp) pack built from it (one pack per source
book); `dataset` and `datasetVisibility` say where that pack's dataset lives.

`workId` (optional, `work:<slug>`) names the **work**: the book itself, which may be sold on several
stores (the core book on DriveThruRPG and on itch.io). A source naming a work is opened by whoever
holds the work through any of its listings (the application vouches for it, putting the work among
the caller's products); a source with only a `productId` is checked against that productId, as
before. Relations between works (an expansion `requires` its core) are never access control.

`use` says what the adventure takes from the source:

- `derived` (the default): the adventure holds text made from it (a platform adventure written
  from a book, a clone of one). A commercial `derived` source makes the adventure `entitled`.
- `reference`: the adventure only **cites** it: a node names the book, its page and section ("see
  p. 42"), with no text of the book in it. A reference copies nothing, so it is allowed in any
  adventure, a public one too, and it opens for everyone. What a reader without the book does not
  get is the book itself (its passages, from its index): that is the application's to withhold.

```json
{"id": "book-lantern", "platform": "drivethrurpg", "productId": "drivethrurpg:999001",
 "title": "The Gilded Lantern Heist", "licence": "commercial", "use": "reference"}
```

### 5.1 Rulesets

*Added in revision 1.2.* An adventure may say which game it is written for:

```json
"rulesets": ["dnd-5.2", "gmc:savage-worlds"], "multiRuleset": false, "compatibleRulesets": ["dnd-5e-2014"]
```

| field | | |
|---|---|---|
| `rulesets` | optional | ruleset ids. The **first is the main ruleset**, the others are additional. Absent (or empty): the adventure is for **any ruleset**, which is what every adventure was before 1.2. At most 12, each once. |
| `multiRuleset` | default `false` | the GM mixes rulesets on purpose (a multi-ruleset table): books of every ruleset belong in it. Written only when `true`. |
| `compatibleRulesets` | optional | the rulesets whose books the adventure's rulesets may also use (one step, directional: a D&D 5.2 table may use the 2014 books). Not the GM's choice: the **application** that knows the rulesets writes it next to `rulesets` and keeps it current. Dropped when there is no ruleset. |
| `sources[].ruleset` | optional | the ruleset a source's book belongs to, as the application says. A source without it is a book nobody assigned yet: never "another ruleset". |

* **The ids are the application's.** This library gives them no meaning and keeps no list. gm-central's
  are Tabula's system model ids (`dnd-5.2`, `blades`), `aotm:<slug>` for a system AOTM has a sheet of
  and Tabula no model (`aotm:coc7`), and `gmc:<slug>` for a ruleset its editors made
  (`gmc:savage-worlds`). The shape is `[a-z0-9][a-z0-9_.-]*`, optionally `<namespace>:` before it.
* **`rulesets` is not `systems`.** `adventure.systems` lists the **rules-content packs** the
  adventure's own rules nodes use: what a `check`, `statblock` or `ruleset` node names in `system`
  (`srd-5.2.1`, §2.2), a subgraph a table may drop. `rulesets` says which game the adventure is
  prepared for, and so which books an application offers while it is written. Both are kept, and an
  adventure may have either, both or neither. A rules pack is one edition of one text (the SRD
  5.2.1); a ruleset is the game (D&D 5e, 2024 rules), with all its books.
* **A soft filter, never a rule.** The library refuses nothing because of a ruleset: any book may be
  a source of any adventure. An application uses `rulesets` to *offer* the right books first
  (gm-central's book picker, lookups and AI help; its ECOSYSTEM.md §7.15), and the GM opts out with
  `multiRuleset`.
* **One check, a note:** `source_other_ruleset` (§7), severity `info`. For each source (cited or
  derived, open or commercial) whose `ruleset` is neither one of `rulesets` nor one of
  `compatibleRulesets`: "a book from another ruleset", on the nodes that cite it. Silent when the
  adventure has no ruleset, when `multiRuleset` is true, and for sources with no `ruleset`. Being
  `info`, it never refuses an edit (§8).
* **The templates have no ruleset** (they are system-neutral; the GM picks one when making an
  adventure from one). **The Crooked Milestone has none either**: it plays at any table, and keeps
  `systems: ["srd-5.2.1"]` for its optional rules checks, which a table on another game drops.
  Giving it `rulesets: ["dnd-5.2"]` would narrow a GM's books to D&D for an adventure written for
  "a market town of any fantasy world".
* **As linked data.** The library has no JSON-LD export. An application that writes one uses
  rpg-schema's existing term: the adventure is an `rpg:World` (rpg-schema: "a
  world/setting/campaign universe", a `schema:CreativeWork`) and each of `rulesets` is
  `rpg:worldUsesRuleSet` ("declares which rulesets are used in a world/campaign"). Not
  `rpg:usesRuleSet` (its domain is `rpg:Actor`: a character's sheet) and not `rpg:definedInRuleSet`
  (a rule term's definition). rpg-schema has no term for "the first is the main one" or for
  `multiRuleset`; an application keeps those in its own namespace.

`adventure_graph/rulesets.py` has the few functions (`rulesets_of`, `main_ruleset`, `accepted`,
`other_ruleset_sources`); `web/checks.js` ports them for the viewer.

## 6. Visibility tiers and entitlements

| `adventure.tier` | who may open it |
|---|---|
| `public` | anyone. Open content only (The Crooked Milestone: CC BY 4.0). |
| `private` | its `owner` only: the owner's own work. Nodes from a commercial source the owner does not hold are withheld. |
| `entitled` | derived from a commercial product: only callers whose verified entitlements include **every** commercial source's `productId`. |

The rules (`adventure_graph/access.py`):

1. **A commercial-sourced graph is never public.** With a commercial source it is derived from
   (`use: derived`, the default) the tier defaults to `entitled`; `tier: public` with one is a
   validation error. A commercial `reference` (a citation) does not count: it holds no text.
2. **`entitled` is personal use.** Marketplaces such as DriveThruRPG let a user's purchases be read
   through their API for that user's own use, so a graph or an index derived from a purchased product
   serves the user who bought it (`owner`, `sharing: personal`, the default). With
   `sharing: verified-owners`, other users whose own purchase of every commercial source is verified
   may open it too. Nothing is ever shared beyond verified owners.
3. **Every read, render, export and MCP call takes the caller's entitlements** (`Caller(user,
   products)`), supplied by the application in front (gm-central, the entitlement broker). Without
   them the call is refused with `AccessDenied` (`missing`: the productIds lacking). A client never
   chooses its own entitlements, and nothing is closed over a pack's `requires`: holding a supplement
   does not grant its core book.
4. **Commercial-sourced nodes** the caller does not hold are withheld from every result; the
   adventure then opens read-only (an edit could not be checked against the whole graph).
5. **Commercial content never reaches a public location.** It is never in a public JSON
   interchange, never rendered or exported into a public place, never committed to a public repo.
   `export(public=True)` refuses any non-public graph, and every write refuses a path under a tree
   marked public (a `.adventure-graph-public` file, which this repository has at its root).
6. **Commercial OnToRag datasets live only in private repositories.** Any graph or dataset reference
   with `licence: commercial` points only to a private repo; the `commercial_dataset_public` check is
   an error when a commercial source names a dataset (`dataset`, `packId` or `datasetVisibility`)
   whose `datasetVisibility` is `public` or unknown. A commercial source with no dataset at all (a
   book the GM has not indexed) is not flagged: there is nothing that could be public.

Checks: `commercial_in_public` (a public graph with commercial-sourced text: a derived source, a
node citing one, or a node whose own `provenance.licence` is `commercial`, whatever it cites) and
`commercial_dataset_public` are errors. A node that only cites a reference source raises neither.

## 7. Checks

As Cypher, inside the store, results stored as `Issue` nodes (`adventure_graph/checks.py`):

| kind | severity | |
|---|---|---|
| `three_clue_rule` | warning | a discoverable secret (players or pcs, with no parts of its own) has fewer than three distinct clues leading to it |
| `three_clue_rule_rules` | info | it has three only by counting the optional rules checks |
| `no_start` | warning | no act or scene has `data.start` |
| `unreachable_scene` | warning | no path of play leads to it from a start (leads_to, reveals, offers, hands_out; a scene of an act is in the act; an act's entry scenes open with it) |
| `npc_nowhere` | warning | an NPC in no scene or act |
| `npc_offstage` | info | an NPC marked `data.offstage`, reached only through what links to it |
| `handout_no_recipient` | warning | a handout nobody is given |
| `clue_no_target` | warning | a clue with no `points_to` and no `leads_to` |
| `requirement_unrevealable` | warning | a scene requires a clue that nothing reveals |
| `dangling_ref` | error | a `[[link]]`, a `*Ref` field or `visible_to` names no node |
| `gm_leak` | error | GM-only content reachable from a players-visible node: a players edge to a GM-only node, a `[[link]]` in players' text to one, GM-only text copied into an open node (or a node's own GM notes into its players' text) |
| `commercial_in_public`, `commercial_dataset_public` | error | §6 |
| `missing_translation` | info | a players-visible name or text lacks one of `adventure.languages` |
| `source_other_ruleset` | info | a book from another ruleset (§5.1): a source whose `ruleset` is neither one of the adventure's nor compatible with them. Never an error; silent with `multiRuleset` or no ruleset |
| `npc_no_sheet` | info | (1.3, §2.4) an NPC in a scene marked as a fight or an opposition (`data.conflict`) has no sheet |
| `sheet_other_ruleset` | info | (1.3, §2.4) a sheet whose `ruleset` is not one of the adventure's. Silent when the adventure has no ruleset |

Edges to nodes that do not exist never get that far: the document is refused on import.

## 8. Edits

Changes go through `propose_edit` (library, CLI-less, MCP): a list of operations (`add_node`,
`update_node`, `remove_node`, `add_edge`, `remove_edge`) run in one transaction. The checks run before
and after inside it; a new error, or a new warning unless `accept_warnings`, rolls it back and
returns the new issues as evidence. An accepted edit commits with an `Edit` node holding the
operations and what the touched nodes and edges were before, so `revert` can put them back.
In `update_node`, a `null` removes a field, a language of `name` or `text`, or a key of `data`, `gm`
or `layout`; a `sheet` merges by its own fields, its `data` replaced whole (§2.4). The viewer's editing mode emits these operations ([EDITOR.md](EDITOR.md)).

## 9. Play state

Not in the file. See [TABULA.md](TABULA.md): Tabula entries cite `adv:<adventure>/<node>`, and a
fold of the log gives each node's state for the table and for each seat. The players' view and the
players' vault take that fold.

## 10. Collections

*Added in revision 1.4.* One published work may hold several adventures: a book of mission briefs,
an anthology of one-shots, a campaign in chapters. A **collection** names them, in order, with the
page or section of the book each one comes from. It is a small JSON manifest, `collection.json`
(or `<name>.collection.json`), next to the adventures; never a graph, never a store. Schema:
[`schemas/adventure-collection-1.schema.json`](../schemas/adventure-collection-1.schema.json);
code: `adventure_graph/collections.py`.

```json
{"format": "ofm-collection/1", "revision": "1.4",
 "collection": {"id": "ember-briefings", "title": {"en": "The Ember Fleet Briefings"},
                "kind": "anthology", "languages": ["en"], "version": "1",
                "tier": "entitled", "owner": "gmc:platform", "sharing": "verified-owners",
                "sources": [{"id": "book-ember", "platform": "drivethrurpg", "productId": "drivethrurpg:5001",
                             "workId": "work:ember-fleet-briefings", "title": "The Ember Fleet Briefings",
                             "licence": "commercial"}],
                "rulesets": ["gmc:2d20"]},
 "adventures": [{"id": "signal-at-kestrel-deep-a1b2c3", "position": 1,
                 "title": {"en": "Signal at Kestrel Deep"}, "source": "book-ember",
                 "page": 12, "pageLabel": "12", "section": "Missions > Signal at Kestrel Deep"}]}
```

| `collection.` | | |
|---|---|---|
| `id`, `title`, `description`, `languages`, `version` | | as an adventure's (§1) |
| `kind` | required | `anthology`: independent adventures, played in any order; `campaign`: in order (`position` is the order of play); `series`: released over time (each member has `released`) |
| `tier`, `owner`, `sharing`, `sources`, `licence`, `credits` | | who opens it, by **the same rules as an adventure** (§6, `access.authorise`): a collection whose book is commercial is `entitled`; `sources` are the work(s) it belongs to |
| `rulesets`, `multiRuleset` | | what it is for (§5.1): a soft filter, as an adventure's |
| `origin` | | where it came from: an application's own (`derivedFrom: {id, version, at}` for a copy, as an adventure's) |
| `x-*` | | an application's own fields |

| `adventures[].` | | |
|---|---|---|
| `id` | required | an adventure's `adventure.id`. Members are **referenced, never copied**: opening a collection opens none of its adventures, each is checked on its own |
| `position` | required | 1, 2, 3…, each once: the order of the book, and of play in a campaign |
| `title` | | a label for lists (what the book calls it), not the adventure's own title |
| `source`, `page`, `pageEnd`, `pageLabel`, `section` | | where in the book (one of `collection.sources`; the passage fields of §5's provenance) |
| `released` | | a series': `YYYY-MM` or `YYYY-MM-DD` |
| `optional` | | a side mission a table may skip |
| `document` | | a **bundle**: the member's `ofm-adventure/1` document inline (as the reader may see it) |

**Bundles travel.** `collections.bundle(manifest, documents)` puts each member's document inline:
one file for an export or an import, under the rules of every document in it.
`assert_bundle_public` refuses a public bundle of anything not open, and `collections.write`
refuses to write a collection that is not open content under a public location (§6, rule 5).

**Checks** (`collections.check(manifest, {adventure id: meta | None})`: only the application holding
the adventures can give their records):

| kind | severity | |
|---|---|---|
| `collection_missing_adventure` | error | a listed adventure is not in the library |
| `collection_commercial_in_public` | error | a public collection lists an adventure that is not public, or is derived from a commercial book |
| `collection_member_locked` | warning | an adventure needs a book the collection does not name: a reader who opens the collection may not open it |
| `collection_empty` | warning | no adventure yet |
| `collection_member_other_ruleset` | info | an adventure for another ruleset than the collection's (silent with `multiRuleset`, or when either has none) |
| `collection_order_gap` | info | a campaign's positions are not 1, 2, 3… |
| `collection_unreleased` | info | a series' adventure has no release date |

**From the command line**: `advgraph collection check <manifest or folder>… [--library DIR]` (exit 1
on an error, 2 on an invalid manifest; the library defaults to the manifest's folder's parent), and
`advgraph collection bundle <manifest> --library DIR -o bundle.json [--public]` with the caller's
`--user` and `--entitlements`.

**As linked data** (the library has no JSON-LD export): a collection is a `schema:Collection`; its
adventures are its `schema:hasPart` (each `schema:isPartOf` it, with `schema:position`), each an
`rpg:World` as in §5.1. rpg-schema has no term for a collection's kind: an application keeps it in
its own namespace.

**Play state is not here either**: which adventure of a collection a table is playing, and which
it has played, is the table's (an application's, or a later Tabula entry type: TABULA.md).
