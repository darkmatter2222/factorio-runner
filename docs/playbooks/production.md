# Production work orders

## Bootstrap

Survey charted resource groups once, inspect inventory, and choose one needed material.
Use hand mining for startup batches; convert buffers into drills, fuel supply, furnaces and
output collection as soon as live recipes/resources permit. Do not keep hand-mining forever
when a verified small automated cell can produce the bottleneck resource.

A smelting cell needs ore + compatible fuel + furnace + free output + collection. Feed
available inputs before doing a bounded lookup or independent task. Measure output and
fuel over ticks rather than guessing rates. Retain a fuel reserve for the next cycle.

## Crafting

Query live ingredients/products, check available inventory, and request a batch in craft
counts, not output-item counts. Read queued/requested/partial. Use step to wait for the
queue; if craft_pending remains true, wait before a dependent craft. Do not consume items
reserved for another critical prerequisite. Store only the short bill of materials needed now.

## Expand

Prioritize the current milestone's limiting input, not the most visible idle machine.
Build a small production cell, route input/output and power, measure throughput, then expand.
Choose ore processing -> sustainable power -> automated science -> prerequisite research ->
oil/intermediates -> advanced science/silo inputs according to the actual technology graph.
The list is a planning guide, not a substitute for version-specific prerequisites.

For fluids, inspect fluid contents and connection geometry; plan byproduct consumption
and avoid mixing incompatible fluids. For belts/inserters inspect direction and receiver
inventories. Record named module ports/dependencies/corridors after measured operation.
Protect registered modules and expand alongside them. A placed silo is not a rocket;
only a finished launch event from the bridge is launch evidence.
