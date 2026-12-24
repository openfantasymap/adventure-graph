# Tabula and AOTM: citing adventure nodes, and the fold that gives play state

The adventure file is the preparation, reusable by another group. What happened at **this** table
lives in the party's Tabula log (the table protocol, `openfantasymap/table-protocol`, SPEC.md). This
page says how log entries cite adventure nodes and how the log folds into play state. It is a
**proposal for the Tabula spec**: two small additions, written here so they can be reviewed and
moved into SPEC.md. Nothing in the table-protocol repository has been changed.

## 1. The reference

```
adv:<adventure-id>/<node-id>                e.g. adv:crooked-milestone/k_lease
adv:<adventure-id>@<version>/<node-id>      pinned to adventure.version, when it matters
```

- `<adventure-id>` is `adventure.id`; `<node-id>` a node's stable `id` (MODEL.md §2).
- Ids never change meaning. A node that is removed leaves its id unused; a reference to it folds
  into nothing (and a viewer may say "no longer in the adventure").
- For an OpenIzakaya module turned into a graph, node ids are the module's own ids: a clue's id is
  the note id the tavern's notebook already sends (`k_lease`, `o_ninth_pier`), so the tavern needs no
  change to be cited.

## 2. Proposed additions to Tabula

### 2.1 `refs` on the envelope (SPEC §5.1)

An OPTIONAL field on any entry: `refs`, at most 32 references, what the entry is about.

```json
{"type": "handout.send", "to": ["table"], "refs": ["adv:crooked-milestone/handout-credits"],
 "body": {"title": "The Crooked Milestone — credits", "public": {"text": "..."}}}
```

- `handout.send` with refs **reveals** them to its recipients.
- Any other entry with refs (a `chat.message`, a `roll.request` citing a check node, an
  `event.raise`) makes them **seen** by its recipients.
- The sequencer reads the envelope, so `refs` tell it which nodes an entry is about. For a sealed
  handout, put the refs **inside the sealed content** (`content.refs`): only its readers learn them.

### 2.2 `adventure.attach` and `adventure.mark` (SPEC §6)

| Type | Body | Sent by | Folds into |
|---|---|---|---|
| `adventure.attach` | `adventure` {id, version, format, uri, hash} | master | the party plays this adventure; refs to it are resolved against it |
| `adventure.mark` | `refs[]`, `state` (seen, revealed, resolved), `seats[]`?, `current`?, `why`? | master; a player proposes for their own seat | node states |

- `to` says for whom: `table` (master and players), `seat:<id>`, or `master` only (the GM's own
  tracking: "I know they are close to this secret"). `seats` narrows a mark to some seats.
- `current: true` marks the scene or act being played now; `current: false` closes it.
- A player's mark is a proposal and takes effect at the master's `accept`, as every proposal does.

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
