# Credits: The Crooked Milestone, as an adventure graph

**The Crooked Milestone** (Il Miliario Storto), by Marco Montanari, licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/), from https://github.com/sirmmo/openizakaya
(`modules/milestone`, an OpenIzakaya module, version 1). Everything in it is original and made up:
the inn, the town of Wendle Cross, the Low Road, its people and its rumours.

**Changes made.** The module was converted to an `ofm-adventure/1` graph by
`adventure_graph.importers.openizakaya` (the evenings as acts, the regulars' beats and the
conversations as scenes, the notes as clues with their truth for the GM, hooks, levers, areas,
the floor plan as `ofm-scene/1` maps). `overlay.json` adds design work the module only implies,
written from the module's own text: the places, factions and things its notes name, the undercurrent
split into secrets, which clue points to which secret, where the hooks lead, who offers which lever,
and the SRD statblocks its rules hints name. The Italian of the added text follows the module's.

**Rules hints (optional).** This work includes material from the System Reference Document 5.2.1
("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1
is licensed under the Creative Commons Attribution 4.0 International License, available at
https://creativecommons.org/licenses/by/4.0/legalcode. The rules nodes (`ruleset`, `check`,
`statblock`, all `system: srd-5.2.1`) are optional; the adventure plays without them.
Compatible with fifth edition.

Nothing from any other OpenIzakaya module, and nothing that is not CC BY, is in this folder
(`tests/test_openizakaya.py` checks every node's provenance).
