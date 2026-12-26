# Whole-game operating model

Scope: the existing peaceful, normal-quality base-game world, from spawn through repeated
rocket launches. This is the full objective, not an early-game demonstration. Expansion
planets, combat, trains, circuits and robots are indexed below but their specialized
control is not implemented by this bridge. Never pretend that an indexed mechanic is an
executable or live-tested skill. Do not enable expansion mods or alter the save to match
this guide. Live recipes and technology triggers are authoritative for the installed version.

## Choose the next action

1. Observe character, active job, inventory, module health and production. Reconcile receipts.
2. Inspect technology_frontier for the actual target (normally rocket-silo). It traverses
   the live prerequisite graph, including trigger technologies. It does not assume a fixed
   sequence of science packs. Choose an unmet ready prerequisite and its material bottleneck.
3. Read only the relevant playbook. Use material_plan for solid-item accounting; its fluid
   shortages are requests for production infrastructure, not hand-crafting instructions.
4. Reuse working infrastructure. Reserve materials for one bounded cell and its fuel.
   A cell includes supply, transformation, output handling, power and character access.
5. Inspect layout before committing. Construction automatically checks projected placement
   and collisions. Steam cells additionally require compatible water/steam ports and a
   predicted pole connection to a real load. Predicted geometry is not operation evidence.
6. Execute, measure, diagnose one bottleneck, then expand. Completed placement and queued
   research never imply the objective succeeded. Store short measured module facts.

## Coverage and acceptance gates

| System | Required understanding and evidence | Executable support and limits |
|---|---|---|
| World/start/view | Correct save, mod revision, actor, follower, zoom, pause and checkpoint | Lifecycle and follower tools; Windows/Steam still needs live confirmation |
| Exploration/navigation | Charted terrain, water/cliffs, collisions, reach, accessible working positions | Native path requests, segmented walks, bounded detours; no universal obstacle clearing or landfill planner |
| Mining/fuel | Patch contents, drill output direction, receiver, fuel, depletion | Gather, build, supply, collect, pickup; verify output destination |
| Smelting/materials | Actual recipe, batch yield, furnace type, fuel, input/output buffers | Smelt and build cells; fuel starvation and output blockage are separate failures |
| Electricity | Source, water/fuel/steam, poles, supply area, demand and sustained generation | Steam layout preflight and sustained live power_supply check; no nuclear designer |
| Assembly | Machine recipe category, actual ingredients, direction, inserters, output capacity | Build cells, set_recipe, transfer; automated rates must be measured |
| Belts/inserters | Pickup/drop tiles, direction, lanes, downstream buffers, crossings | Existing entity inspection and belt edges; no general belt/underground routing solver |
| Research/science | Prerequisite DAG, trigger versus packs, lab power and consumption | Live technology_frontier, research, production cells; never synthesize trigger credit |
| Oil/fluids | Correct ports, filters, multiple products, blocked outputs, cracking and demand | Live fluid observations, projected ports, guarded construction; no universal fluid router |
| Advanced materials | Recipe categories, fluids, enabled unlocks, shared bottlenecks | Same production primitives and live dependency lookup, not hardcoded old recipe names |
| Rocket chain | Actual silo recipe, research, rocket-part inputs, power, payload/readiness | Supply/build/launch plus real launch-event evidence; never equate a silo with victory |
| Factory maintenance | Fuel/input exhaustion, blocked outputs, damaged entities, depleted patches | Diagnostics, module protection, bounded failure memory; no automatic module demolition |
| Rail/circuit/robots | Signals/schedules, network topology, circuit behavior, robot coverage | Specialized control APIs missing; do not claim support or use these as required dependencies |
| Combat/vehicles | Threat response, weapons, ammunition, driving and repair | Specialized control missing; existing objective uses peaceful world, damage pauses controller |
| Space Age/quality | Planet logistics, spoilage, quality, space platforms and victory conditions | Outside current base-game runtime; fail explicitly if a goal requires these capabilities |

The optional-system gaps do not justify declaring the required rocket path complete.
A complete acceptance run starts from a fresh supported save and records every milestone
through an actual launch, with no granted items/research beyond the documented starter kit.
Repeat against different resource/shoreline layouts and save/restart boundaries.

## Knowledge sources

Use the running game's recipe/technology/entity APIs first. Official runtime reference:
https://lua-api.factorio.com/latest/index-runtime.html . Official game data:
https://github.com/wube/factorio-data (match the installed version; master is illustrative,
not a compatibility pin). Official mechanics wiki: https://wiki.factorio.com/ .
Research is off the execution hot path: it must not hold a movement or production job open.
The standalone model currently retrieves local playbooks, not unrestricted web searches.
