# Checks: The Crooked Milestone

Written by `advgraph build`: every issue the checks find in the graph, as stored in the `.rl` file.
Warnings here are design feedback for the writer, not errors to hide.

**15 issues**: 8 info, 7 warning

| kind | severity | count | what it means |
|---|---|---:|---|
| `clue_no_target` | warning | 1 | A clue with no points_to (to a secret) and no leads_to (to a scene). |
| `npc_nowhere` | warning | 2 | The NPC appears in no scene or act. |
| `npc_offstage` | info | 6 | The NPC is offstage by design: it is only reached through what links to it. |
| `three_clue_rule` | warning | 4 | A discoverable secret (visibility players or pcs, no parts of its own) has fewer than three distinct clues leading to it (points_to, or reveals straight to it). |
| `three_clue_rule_rules` | info | 2 | The secret reaches three clues only by counting the optional rules checks. |

## Warnings

- **clue_no_target**: Clue The toll (Caravan factor) points to no secret and leads to no scene.
- **npc_nowhere**: NPC Tinker appears in no scene or act (linked from lever-tinker).
- **npc_nowhere**: NPC Drover appears in no scene or act and nothing links to them.
- **three_clue_rule**: Secret Pell’s secret has 1 clue leading to it (p_clerk); the three clue rule asks for at least 3.
- **three_clue_rule**: Secret Ama’s secret has 1 clue leading to it (a_widow); the three clue rule asks for at least 3.
- **three_clue_rule**: Secret The charter holds only while no other road crosses has 2 clues leading to it (k_tally, pell-4); the three clue rule asks for at least 3.
- **three_clue_rule**: Secret The ledger names the pier men has 2 clues leading to it (b_strongbox, b_oldpage); the three clue rule asks for at least 3.

## Infos

- **npc_offstage**: Edda Varrow is offstage (data.offstage): in no scene, reached only through hook-greyroot, toll-house.
- **npc_offstage**: Teodor Ilun is offstage (data.offstage): in no scene, reached only through hook-teodor, reed-cutters-hut.
- **npc_offstage**: Aldous Varrow is offstage (data.offstage): in no scene, and nothing links to them.
- **npc_offstage**: The reeve’s clerk is offstage (data.offstage): in no scene, and nothing links to them.
- **npc_offstage**: Corin Varrow is offstage (data.offstage): in no scene, reached only through toll-house.
- **npc_offstage**: Reeve Haskett is offstage (data.offstage): in no scene, reached only through wendle-cross.
- **three_clue_rule_rules**: Secret There is no beast has 3 clues (w_orders, check-wardens-insight, c_beast), but only 2 without the optional rules checks: a table playing without rules has 2. 1 of them a false rumour (c_beast).
- **three_clue_rule_rules**: Secret Oduya’s secret has 3 clues (o_ninth_pier, o_lastcaravan, check-odu-insight), but only 2 without the optional rules checks: a table playing without rules has 2.
