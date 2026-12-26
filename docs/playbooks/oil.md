# Oil and fluid production

Query live recipes by desired product. Inspect research unlocks and categories. Identify
fluid ingredients, all outputs, expected temperature where relevant, and the compatible
machine. Do not apply fixed pre-2.0 or expansion ratios to a different running version.

Survey charted crude oil and water. Establish a powered extraction site, then a small
refining cell. Preserve walking access and distinct pipe corridors. Inspect `layout`
for rotated live prototype ports. The port position, facing, flow direction, connection
category and filter matter; the nearest side of the sprite is not necessarily a port.
Never join a water network to a steam input or assume adjacent machines exchange fluid.

After construction inspect `spatial` for actual fluid edges and `entity` for stored fluids,
recipe, status, power and inventories. A correct projected connection must still be
confirmed in the running engine. Missing telemetry is unknown, not connected or healthy.
Underground/linked ports are exposed but not certified by the current geometry validator.

An operating refinery can stop when any required output cannot drain. Provide a useful
consumer or bounded storage for every output of the chosen recipe. When advanced recipes
are available, choose cracking based on measured surplus and downstream demand; do not
blindly crack a fluid needed for another product. Chemicals and oil-derived solids require
powered compatible machines, actual fluid supply and output collection. Feed the immediate
science/rocket bottleneck before expanding unrelated capacity.

Acceptance: correct fluids reach each intended input, wrong fluids do not cross networks,
outputs increase over time, downstream consumers receive products, and production stays
healthy over several cycles. A fluid visible in one tank does not establish end-to-end flow.
A full live oil-chain acceptance run has not yet been completed by this refactor.

References: https://wiki.factorio.com/Fluid_system and
https://wiki.factorio.com/Oil_processing . Resolve exact recipes against the live API.
