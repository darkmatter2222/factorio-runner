# Standalone bridge contracts

Prefer named skills. `work_order` actions use these bridge operations and exact argument
keys; no shell, Python, Lua, save manipulation or arbitrary API calls are accepted.
Character reach/collision/ownership are enforced in the bridge. A `ref` may substitute
for the identity fields when referencing an earlier bound build result.

Entity identity: `{unit_number:123}` or `{name:"stone-furnace",position:{x:1,y:2}}`.
Names, inventory labels, products and technology IDs must come from live inspection.

| Operation | Arguments and completion |
|---|---|
| approach | Entity identity, optional attempt (0..2), max_ticks; real job must finish |
| walk | position, max_ticks; prefer navigate skill for segmented paths |
| mine | Entity identity, ticks; ticks is not max_ticks; prefer gather skill |
| craft | recipe, count (recipe executions); prefer craft skill for actual output check |
| transfer | Entity identity, inventory (observed name/index), direction insert/extract, item, count; exact moved count required |
| set_recipe | Entity identity, recipe; currently an unconfigured, unprotected assembling-machine type only; cannot switch an existing recipe |
| research | technology; queues unlocked science research, not trigger research; research skill additionally waits for completion |
| rotate | Entity identity, optional reverse boolean; inspect actual orientation/connections afterward |
| pickup | Entity identity of ground item stack; measure inventory |
| launch | Entity identity of silo; launch skill waits for new launch evidence |
| register_module | id, purpose, bounds [left,top,right,bottom], entities (unit numbers), depends_on (module IDs), ports (metadata); members/footprint become protected |

Construction uses build_cell/power_cell/science_cell only. No raw build work-order escape
from geometry preflight. Cells are at most 24 entities; split large projects into verified
modules. A power cell must include its full source-to-working-load test fixture.

Read inspections: observe, resources (center/radius/name), recipes (name/query/product/
enabled_only), technology (name), entity (identity), scan (center/radius/name/type/tiles;
controller caps radius 32 and limit 64), spatial (entities list of identities), modules,
evidence, placement (item/position/direction), build_sites (item/center/radius/direction),
layout (entities list of item/position/direction), material_plan (item/count/reservations),
technology_frontier (target), playbook (name). Do not repeatedly query the complete graph
or all recipes when one product or entity can answer the question.

For cardinal construction: north 0, east 4, south 8, west 12. Layout returns normalized
positions; those can differ from requested coordinates. The bridge remains authoritative.

Bridge 8: mine additionally accepts optional item/count together. The item must be a live
mining product of the target; count is an inventory increase capped at 500. The gather skill
uses this to stop on actual inventory progress. Entity inspection reports reachable; a
completed approach must verify it. A typed no-effect reach rejection can be reapproached
only after its persistent failed receipt confirms that classification.
