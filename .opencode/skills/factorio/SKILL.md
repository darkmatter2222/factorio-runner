---
name: factorio
description: Start Steam Factorio, control the runner character, observe production, and persist safe factory plans.
---

# Game knowledge

Use the gameplay procedure below; docs/GAME_INDEX.md is the human/repair reference. `game_brief` / `python runner.py brief`
combines version-checked live state, known machine blockers, stall advice and compact intent.
Technology returns research_mode, trigger and missing_prerequisites; use these before web
search. A no_power lab blocks science work, not necessarily a craft-item trigger.

# Startup

Call ensure_world_running(open_steam=true) once per session (CLI equivalents: start then watch).
Start preserves the existing world; watch launches Steam only if no viewer is connected,
waits for the viewer to join, and verifies spectator-follow mode. The bridge automatically
follows the AI on join and renews the camera after cutscene expiry. Human viewers never
control the AI. `python runner.py unfollow` leaves a free spectator; `follow` resumes. Change camera magnification with `python runner.py follow --zoom 2`
(range 0.25..4; larger is closer). Add --player when multiple viewers are connected.
Zoom is saved per viewer and preserved across reconnects/renewal; omitting it preserves
the saved value. Query viewers for current zoom; checkpoint to persist it to disk.
Do not launch Steam every turn. If join fails, inspect the client/server log and retry
watch after fixing the connection; never reset the world. OS startup locks release on
process exit; a live legacy PID lock is deliberately not stolen.

Read observe/recall and reconcile outstanding jobs. Make one short useful walk, compare
coordinates, and proceed. API confirmation does not prove the video rendered on screen.

# CLI fallback (no package installation required)

If MCP tools are not registered, report the setup blocker. A human or explicitly selected repair agent can use the shell fallback. The standard-library CLI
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

For reliable Windows arguments, write JSON to `runtime/action.json` and use
`python runner.py step walk --args-file runtime/action.json --id survey-001`.
This avoids shell-specific JSON quoting; `call` also accepts `--args-file`. On Windows `py -3` is an alternative if `python` is
unavailable. If both are absent, report the missing Python prerequisite. Do not keep
retrying the same missing command. `python runner.py call` accepts every read/action
listed below. CLI action IDs must be supplied with --id. Memory JSON can use `remember KEY --value-file PATH`. For arithmetic use Python,
with observed recipes; persist plans through remember. No external scheduler is needed.

# Reads

Use game_read(operation, arguments). Positions are `{ "x": 0, "y": 0 }`.

| Operation | Arguments | Purpose |
|---|---|---|
| resources | center?, radius?:1..512, name? | Charted resource totals, bounds and five nearest tiles per type |
| viewers | {} | Connected players and confirmed follower state |
| hello | {} | World, version, character, force, capabilities |
| observe | {} | Inventory, crafting queue, research, production counters, job, modules |
| scan | center?, radius:1..64, type?, name?, offset?, limit:1..500, tiles? | Charted entities; water tiles optional; follow next_offset |
| inspect | name, position, unit_number? | Status, inventories with indices, fluids, belt contents, recipe |
| placement | item, position, direction?, belt_to_ground_type? | Live reach/collision/module guard preflight |
| recipes | name?, query?:substring, product?, enabled_only? | Live ingredients, products, crafting time |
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

In player mode prefer typed game_walk/mine/craft/build/transfer tools and game_execute_order.
Repair/CLI users can use game_step(operation, arguments, action_id), or CLI `step`, to submit once and
wait up to 40 seconds for walk/mine/craft, returning job plus observation. Check returned
status; a deadline leaves the job running and does not cancel it. Check craft_pending and receipt.partial before dependent crafts. game_action is available for nonblocking use. IDs must be stable and unique per intent,
e.g. `iron-cell-01/furnace/build`. Record intended IDs/args with remember before issuing them.
An error may occur after partial change; inspect state instead of blindly using a new ID.

| Operation | Arguments | Completion check |
|---|---|---|
| walk | position, max_ticks?:60..7200 | job done + observed location; target within 128 tiles |
| mine | name, position, unit_number?, ticks?:1..1800 | job ends + measured inventory/resource delta |
| craft | recipe, count?:1..1000 | Craft queue drains + inventory grows |
| build | item, position, direction?, belt_to_ground_type?:input/output | inspect entity; exact item consumed |
| transfer | name, position, unit_number?, inventory:index-or-name, direction:insert/extract, item, count | Returned moved quantity + inventories |
| set_recipe | name, position, unit_number?, recipe | inspect recipe; only new recipe-less assemblers |
| research | technology | observe research; technology.researched eventually true |
| rotate | name, position, unit_number?, reverse? | inspect direction; unregistered runner entities only |
| launch | name:rocket-silo, position, unit_number? | evidence contains new completed launch |
| pickup | name:item-on-ground, position, unit_number? | moved/remaining; actual pickup reach and inventory capacity |
| follow / unfollow | player?:connected-name, zoom?:0.25..4 (follow only) | Camera follow / free spectator, never AI control |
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

# Fast gameplay

Use resources before repeated small scans. Filter recipes by query="chest" or product
instead of guessing exact names. Drill output exits at drop_position into the receiver
or onto the ground; inspect the drop tile and use pickup, not transfer from a guessed
output inventory. Inspection warnings are partial telemetry, not failed placement.
A build receipt with committed=true must not be repeated under a fresh ID.
Use returned inventory names, e.g. fuel/chest/furnace_source, rather than guessing indices.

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

# Persistent execution

Use game_material_plan for dependency costs and reservations; it uses live recipes.
Use game_build_sites for bounded placement search. game_approach walks to a reachable
edge of a machine; do not target its occupied center. game_spatial returns actual
belt/fluid adjacency when available; missing metadata is unknown, not disconnected.

A work order has one immutable ID, objective, actions [{operation,arguments}] and
checks. Inventory check: {kind:"inventory",item:"iron-plate",minimum:20}; technology:
{kind:"technology",name:"automation"}; entity: {kind:"entity",entity:{unit_number:19},
status:"working"}. Use game_resume_order(order_id) to resume persisted waiting work; game_brief lists recent orders. Never change its
specification or create a second order while one is active. Blocked orders require
receipt reconciliation and a corrected new plan; cancellation does not undo work.
game_supply_machine and game_collect_machine combine approach, transfer and receipt
quantity verification. A supplied machine is not necessarily producing: inspect
status and measure output. Short transfers remain blocked rather than silently passing.

Publish game_public_status at task changes: public objective, current action, concrete
blocker and measured outcome. The spectator panel remains available during follow mode.
No hidden reasoning belongs in commentary. Use research, checkpoint, register_module
and cancel typed tools as appropriate. Stop means cancel + checkpoint, not kill servers.

# Live feedback and compact handoff

The player has 32 model steps per turn; continue acting instead of writing a retrospective
at every small step. End a turn with at most three short lines: measured delta, pending
order ID and next action. MasterGoal's repeated goal is intentionally short.
Work-order tools return compact results; full immutable plans and receipts remain on disk.
Resume by order ID. A bounded job can wait up to 30 seconds inside an order call without
another model round trip. For production, game_wait_for_change waits at most 10 seconds,
checking every half-second for inventory, position, health, job, research, launch or
force production changes. It returns immediately on a change. Production counters are
force-wide and do not prove which machine produced an item; inspect the relevant machine.
Do not use repeated mining or pointless walking merely to clear an investigation budget.
