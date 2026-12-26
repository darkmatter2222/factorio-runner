# Material transport and factory layout

Plan each module as input ports -> machines -> output ports with a measured purpose.
Reserve a walking corridor, expansion area, belt corridors and separate fluid corridors.
Use actual collision boxes and snapped positions, not sprite appearance or integer guesses.
Registered modules and their footprints are protected; expand alongside them.

For each inserter inspect pickup_position, drop_position, power/fuel and the actual source
and destination. For belts inspect directions, belt-neighbour edges, transport-line items
and a downstream receiver. Parallel lanes do not imply correct item routing. The drill
puts output at drop_position; do not repeatedly extract a nonexistent drill output inventory.
A ground item requires pickup. An underground belt needs a compatible input/output pair,
orientation and supported distance; ordinary adjacency validation cannot prove this.

For each machine ask: can input arrive, is the recipe enabled and supported, is power/fuel
available, and can every output leave? Inventory changes and actual output over ticks are
the acceptance evidence. A machine briefly working with hand-fed inputs proves a test batch,
not a sustainable automated line. Record that distinction in module notes.

Do not consume reserved science/power materials to build speculative buffers. Match capacity
to measured bottlenecks and use small controlled batches before replicating a layout.
Do not install a railway, circuit-controlled system or bot dependency unless the bridge
has explicit tools and acceptance checks for it. Those specialized tools are currently gaps.

References: https://wiki.factorio.com/Transport_belts and
https://wiki.factorio.com/Inserters . Live entity data determines connection geometry.
