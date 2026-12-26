---
name: factorio
description: Start Steam Factorio, control the runner character, observe production, and persist safe factory plans.
---

# Startup

First try `python runner.py attach`. Reuse a healthy existing world. If needed,
start it using ensure_world_running(open_steam=false) or `python runner.py start`,
then wait for readiness. Never delete a startup lock merely because another invocation
encounters it; the owner may still be running.

**Explicitly run `python runner.py watch` after readiness.** The user confirmed this
command opens the game successfully. Visible Steam viewing is required for this goal.
If already connected to the correct world, reuse the viewer. Do not open Steam every turn.
A launch request and RCON access do not establish that the viewer joined: inspect the
current server log for a join and subsequent disconnects. Diagnose viewer failures while
preserving the existing world. Do not claim visual confirmation from an API response.

Read hello, observe and recall before acting. After reconciling outstanding jobs, survey
a safe nearby destination and walk approximately 3–6 tiles using a stable action ID.
Poll job completion and compare before/after coordinates. Confirm real displacement,
not a same-position path or merely an accepted request. Continue normal mining/building
after this check. No teleport or save reset is permitted.

The AI has its own character, separate from the human's character and camera. Report its
coordinates so the user can find it. After the viewer joins, run `python runner.py follow --player darkmatter2222`.
This uses a camera cutscene targeting the AI entity, without taking control of it.
Follow lasts up to 24 hours by default; `python runner.py unfollow` restores normal
control. Do not repeatedly re-enable follow after the user exits it. Steam's render window connects to the local server, not the RCON port.

# CLI fallback (no package installation required)

If MCP tools are not registered, use OpenCode's shell tool. The standard-library CLI
has the same bridge and guards and can run the entire goal without installing MCP:

```sh
python runner.py start
python runner.py watch
python runner.py call observe
python runner.py call scan --args '{"radius":16,"name":"iron-ore"}'
python runner.py call walk --args '{"position":{"x":4,"y":2}}' --id survey-001
python runner.py call job
python runner.py recall
python runner.py remember current-task --value '{"objective":"survey iron"}'
```

These quoting examples work in bash and PowerShell; in cmd.exe use escaped double
quotes or invoke via PowerShell. On Windows `py -3` is an alternative if `python` is
unavailable. If both are absent, report the missing Python prerequisite. Do not keep
retrying the same missing command. `python runner.py call` accepts every read/action
listed below. CLI action IDs must be supplied with --id. For arithmetic use Python,
with observed recipes; persist plans through remember. No external scheduler is needed.

# Reads

Use game_read(operation, arguments). Positions are `{ "x": 0, "y": 0 }`.

| Operation | Arguments | Purpose |
|---|---|---|
| hello | {} | World, version, character, force, capabilities |
| observe | {} | Inventory, crafting queue, research, production counters, job, modules |
| scan | center?, radius:1..64, type?, name?, offset?, limit:1..500, tiles? | Charted entities; water tiles optional; follow next_offset |
| inspect | name, position, unit_number? | Status, inventories with indices, fluids, belt contents, recipe |
| placement | item, position, direction?, belt_to_ground_type? | Live reach/collision/module guard preflight |
| recipes | name?, enabled_only? | Live ingredients, products, crafting time |
| technology | name? | Prerequisites, science needs, researched state |
| job | {} | Poll bounded walk/mine job |
| modules | {} | Registered sections and declared dependencies |
| evidence | {} | Completed runner-built rocket-silo launches |
| action_status | id | Receipt for an uncertain mutation |

North=0, east=4, south=8, west=12 in Factorio 2.x. Coordinates must match entity grid:
even-size buildings generally use integer centers; odd-size buildings half-tile centers.
Use observed bounding/placement checks; do not guess terrain from missing scan results.
No pixel vision is needed. render_map writes a schematic; structured reads work on text models.

# Actions

Use game_action(operation, arguments, action_id). IDs must be stable and unique per intent,
e.g. `iron-cell-01/furnace/build`. Record intended IDs/args with remember before issuing them.
An error may occur after partial change; inspect state instead of blindly using a new ID.

| Operation | Arguments | Completion check |
|---|---|---|
| walk | position, max_ticks?:60..7200 | job done + observed location; target within 128 tiles |
| mine | name, position, unit_number?, ticks?:1..1800 | job ends + measured inventory/resource delta |
| craft | recipe, count?:1..1000 | Craft queue drains + inventory grows |
| build | item, position, direction?, belt_to_ground_type?:input/output | inspect entity; exact item consumed |
| transfer | name, position, unit_number?, inventory:index, direction:insert/extract, item, count | Returned moved quantity + inventories |
| set_recipe | name, position, unit_number?, recipe | inspect recipe; only new recipe-less assemblers |
| research | technology | observe research; technology.researched eventually true |
| rotate | name, position, unit_number?, reverse? | inspect direction; unregistered runner entities only |
| launch | name:rocket-silo, position, unit_number? | evidence contains new completed launch |
| cancel | {} | job is no longer running |
| register_module | id, purpose, bounds:[x1,y1,x2,y2], entities:[{name,position,unit_number}], depends_on?:[id], ports?:[] | modules + fresh operational measurements |
| checkpoint | {} | Asynchronous request; inspect runtime/server.log for finished save |

Mining uses simulation ticks, not instant extraction. Mine only resources, trees, rocks or
unregistered runner-built structures. One walk/mine job at a time. A mining time budget
ending proves elapsed work, not that the desired amount was acquired. Observe inventory.
All bridge transfers/builds use normal quality. Space Age, trains, combat, circuits and
advanced entity-specific configuration are outside this initial API. Start with base-game
peaceful production and simple belts/pipes/poles, which are sufficient building blocks
for a rocket. Full autonomous rocket capability remains to be demonstrated live.

# Build and diagnose

1. Survey resources and terrain. Observe inventory; query recipe/technology prerequisites.
2. Select a bounded objective. Calculate rates with calculate_production; store footprint,
   ports, bill of materials, dependencies and expansion corridor using remember.
3. Build only after placement passes. Walk near the target, then build one bounded step.
4. Route material/fuel, electricity and output. Inserters need power or fuel as appropriate.
5. Measure changes in production counters over real game ticks (60 ticks = one game second
   at normal speed). Counter deltas are force-wide; inspect local entity inputs/outputs too.
6. Register the module only after stable operation. Ports are declared metadata, not a
   proven connectivity graph. The tool protects its footprint; leave room to connect outside.
7. Request checkpoint and store the measurement, next objective and unresolved bottleneck.

For stalls inspect in this order: output blockage, fuel/electricity, inputs, recipe/research,
physical connections/direction. Compare inventories before and after a bounded wait.
For path failures inspect obstacles; try shorter intermediate positions. No teleport fallback.
After three failed attempts, replan with new evidence. Missing executable/version mismatch,
dead character or corrupt save are blockers; never auto-reset to hide them.

# Optional finite verification

Default goal.md uses forever mode and continues after launch. Only when a finite run is
requested, execute `python runner.py prepare-goal`, then `/goal start goals/active.md`.
Preparation captures a fresh baseline and locks the live-query verifier and dependencies.
Do not substitute a local "done" flag or a prior launch. /goal forever ignores contracts
as executable checks, so use finite mode when host-enforced completion is required.
