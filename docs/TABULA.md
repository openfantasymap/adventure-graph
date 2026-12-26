# Tabula and AOTM: citing adventure nodes, and the fold that gives play state

The adventure file is the preparation, reusable by another group. What happened at **this** table
lives in the party's Tabula log (the table protocol, `openfantasymap/table-protocol`, SPEC.md). This
page says how log entries cite adventure nodes and how the log folds into play state, from this
repository's side.

**The normative text is Tabula 0.2, SPEC.md §21 "Adventures"** (table-protocol; the integration,
with AOTM's panel, the players' view and Foundry, is its `integrations/adventure-graph.md`). This
page started as the proposal that became §21; where the two differ, SPEC §21 is right. An entry
that uses a reference, `adventure.attach` or `adventure.mark` is a `tabula/0.2` entry; a
sequencer that knows only 0.1 refuses it.

## 1. The reference

```
adv:<adventure-id>/<node-id>                e.g. adv:crooked-milestone/k_lease
adv:<adventure-id>@<version>/<node-id>      pinned to adventure.version, when it matters
```

- `<adventure-id>` is `adventure.id`; `<node-id>` a node's stable `id` (MODEL.md §2).
- Both are `[a-z0-9][a-z0-9._-]*` (table-protocol `common.schema.json#/$defs/advRef`).
- Ids never change meaning. A node that is removed leaves its id unused; a reference to it folds
  like any other (and a viewer may say "no longer in the adventure"). A pinned version is for
  readers: the fold matches nodes by id.
- For an OpenIzakaya module turned into a graph, node ids are the module's own ids: a clue's id is
  the note id the tavern's notebook already sends (`k_lease`, `o_ninth_pier`), so the tavern needs no
  change to be cited.

## 2. What Tabula 0.2 adds (SPEC §21)

### 2.1 `refs` on the envelope (SPEC §21.1)

An OPTIONAL field on an entry: `refs`, at most 32 references, each once, what the entry is about.
Not on `party.sync`, `key.publish`, `accept`, `reject`, `receipt`, `adventure.attach` or
`adventure.mark`, and not on a sealed `handout.send`.

```json
{"v": "tabula/0.2", "type": "handout.send", "to": ["table"], "refs": ["adv:crooked-milestone/handout-credits"],
 "body": {"title": "The Crooked Milestone — credits", "public": {"text": "..."}}}
```

- `handout.send` with refs **reveals** them to its recipients.
- Any other entry with refs (a `chat.message`, an `event.raise`) makes them **seen** by its
  recipients.
- The sequencer reads the envelope, so `refs` tell it which nodes an entry is about. For a sealed
  handout, put the refs **inside the sealed content** (`content.refs`): only its readers learn them.
- **Nothing GM-only reaches a player** (SPEC §21.3). A node with `visibility: gm` (the default) is
  cited only in entries addressed to `master` alone; a `pcs` node only in entries to the seats that
  hold those characters. **Check nodes are GM-only** (the skill and the DC are the master's), so a
  `roll.request` to the table does not cite its check node. The master's client sends the request
  without the check's ref (it may cite a players-visible node, such as the scene) and, to track
  the check, cites it in a mark to `master` alone. The request to the table, citing the scene
  `oduya-1` (`visibility: players`):

```json
{"v": "tabula/0.2", "type": "roll.request", "to": ["table"], "refs": ["adv:crooked-milestone/oduya-1"],
 "body": {"check": {"slot": "roll.insight", "label": "Wisdom (Insight)"}}}
```

  and the master's own note that the check was asked (`check-odu-insight`, `visibility: gm`):

```json
{"v": "tabula/0.2", "type": "adventure.mark", "to": ["master"],
 "body": {"refs": ["adv:crooked-milestone/check-odu-insight"], "state": "seen", "why": "asked for it"}}
```

  The skill and the DC stay in the graph and in the master's mark. A graph that wants a check
  shown to players makes that check node `players`; then a request to the table may cite it.

### 2.2 `adventure.attach` and `adventure.mark` (SPEC §21.2)

| Type | Body | Sent by | Folds into |
|---|---|---|---|
| `adventure.attach` | `adventure` {`id`, `version`, `format`, `uri`, `hash`, `sources[]` {`id`?, `productId`}} | master | the party plays this adventure; refs to it are resolved against it |
| `adventure.mark` | `refs[]`, `state` (seen, revealed, resolved), `seats[]`?, `current`?, `why`? | master; a player proposes for their own seats | node states |

```json
{"v": "tabula/0.2", "type": "adventure.attach", "to": ["table"],
 "body": {"adventure": {"id": "crooked-milestone", "version": "1", "format": "ofm-adventure/1",
   "uri": "https://example.org/adventures/crooked-milestone/adventure.json", "hash": "<sha-256 of that file>"}}}
```

- `version` is `adventure.version`, `format` `ofm-adventure/1`, `uri` where the graph is read and
  `hash` the SHA-256 of that file.
- **A commercial adventure** names each product it derives from in `sources[]`, by `productId`
  (`drivethrurpg:999001`) and optionally the source's `id` in the graph (`adventure.sources`), and
  by nothing else: no title, no text (the schema allows no other field). `uri` is then the service
  that serves the graph to callers whose purchases it verified (gm-central), never a copy:
  `"sources": [{"id": "lantern", "productId": "drivethrurpg:999001"}]`.
- `to` says who reads a mark and, without `seats`, for whom it is: `table` (or `*`), `seat:<id>`,
  or `master` only (the GM's own tracking: "I know they are close to this secret").
- `seats` narrows whose knowledge the mark is. **Every seat in `seats` must read the mark** (`to`
  has `table` or `*`, or that `seat:<id>`), so each seat's own fold agrees with the master's; a
  sequencer refuses a mark that breaks this. To keep a mark between the master and s2, address it
  to `master` and `seat:s2`.
- `current: true` marks the scene or act being played now; `current: false` closes it.
- A player **proposes** a mark whose `seats` name only their own seats, addressed to `master` and
  those seats; it takes effect at the master's `accept`, as every proposal does. A player does not
  mark for the table, another seat, or the master.

## 3. The fold

`adventure_graph.tabula.fold(entries, adventure=None, opened=None)`, in order of `seq`:

```json
{"format": "ofm-adventure-fold/1", "adventure": "crooked-milestone", "through": 14,
 "table": {"oduya-1": {"state": "resolved", "seq": 13}, "handout-credits": {"state": "revealed", "seq": 4}},
 "seats": {"s1": {"k_lease": {"state": "revealed", "seq": 7}}},
 "gm": {"secret-chiselled": {"state": "seen", "seq": 12}},
 "current": [], "foreign": []}
```

- States only go up: `seen` < `revealed` < `resolved`.
- `table` is what every player knows; `seats.<id>` what one seat knows beyond it; `gm` the master's
  own marks; `foreign` refs to other adventures; `through` the last `seq` read (stubs count).
- **The tavern, as it is today** (table-protocol `integrations/openizakaya.md` §2.4): a sealed
  `handout.send` caused by an `openizakaya/1` holding carries, once opened, the seat's notebook
  (`tavern.you.notes[].id`). The fold reads the holding's `init.params.module` (the adventure id) and
  marks each note id **revealed** for that seat. The master's device holds the opened contents
  (`opened`: entry id -> content); a player's device can fold its own.
- What a player sees is `known_to(fold, seat)`: the table's states plus their seat's. The players'
  view (`render players`), the players' vault, and player-central's endpoints are that, applied to
  the players-visible part of the graph (MODEL.md §2).

`adventures/crooked-milestone/examples/tabula-log.json` is an invented first evening (two seats);
`examples/fold.json` is its fold; `renders/players-view-s1-en.json` the players' view of seat s1.

## 4. How AOTM uses it

- **Prep**: AOTM opens the adventure through the library (or gm-central's API over it), never a copy.
- **At the table** the master's panel shows the graph with the fold over it: what each seat knows,
  which secrets have no clue left to give (the three clue rule, live), which scene is current.
  Sending a handout from a node puts its `ref` in `refs` (or in the sealed content); marking a scene
  played is one `adventure.mark`.
- **Players' screens** show the players' view of their seat: nothing GM-only is ever sent to them,
  because the view is computed from the players-visible part of the graph only.
- **Foundry, Obsidian, PDF** are renderers: Foundry pages carry `flags.adventure-graph.ref`, so a
  Foundry module (tabula-foundry) can send `adventure.mark` when the GM shares a page.

## 5. Honours given at the table

An adventure may suggest honours (MODEL.md §2.3). When the GM gives one at the end of the
adventure, the award is play, so it goes in the log, with **no new message type**: a public
`handout.send` from the master to `table`, which cites the honour's node when the players may see
it, and so reveals it to them (it then shows in the players' view):

```json
{"v": "tabula/0.2", "type": "handout.send", "to": ["table"], "refs": ["adv:crooked-milestone/h_low_road"],
 "body": {"title": "Table honour: Walked the Low Road",
          "public": {"text": "Marta gave Ana Cutter “Walked the Low Road” at the end of The Crooked Milestone: for keeping Oduya alive.",
                     "media": ["https://aotm-api.fantasymaps.org/api/honour-icons/boot.svg"]}}}
```

- One handout per honour; the title starts with the honour's name, the text names the character
  (never the player's account or agent code) and the GM's short note.
- A GM-only honour (`visibility: gm`) is given the same way, **without** `refs` (SPEC §21.3); a
  free-form honour the GM wrote at the table has no node, so no `refs` either.
- The log is the table's memory; the signed credential the player keeps is issued by the platform
  (AOTM signs it as an Open Badges award "given by the game master … at the table …"), which also
  keeps who may give one, the limits, and revocation. A revoked honour stays in the log as it
  happened; the credential's status says it was revoked.
