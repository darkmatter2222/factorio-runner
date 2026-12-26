> Revision 2 corrections (the original run notes are preserved below):
> Factorio 2.1 removed LuaEntity.fluidbox; use fluids_count/get_fluid.
> Technology effects belong to technology.prototype.effects.
> Empty exact-name recipe searches do not prove no recipe exists; use query/product.
> Inventory indices are entity-specific: use inspect's inventory names.
> Drills output at drop_position. Collect ground items with pickup or route to a chest.
> A failed inspection after a build does not mean the build failed. Revision 2 separates
> committed mutations from optional telemetry and returns inspection_warnings.

# Lessons Learned — Factorio Runner Autonomous Play

Durable notes from autonomous play in this repo's isolated local world. These are
intentions/observations, not authority: **live Factorio state is authoritative.**

## Environment

- Factorio **2.1.28**, base game, peaceful, seed `222222`.
- World id `7762d009-8bc8-46d6-9b90-5fff76286ff7`.
- Isolated local world under `runtime/`; server and viewer are managed by `runner.py`.
- Starter kit (first `observe`): `burner-mining-drill` ×1, `stone-furnace` ×1,
  `iron-plate` ×8. The drill item was placed as the coal drill.
- The AI character is `unit_number` 1. The human spectator is `unit_number` 2 —
  never conflate them. The camera does **not** auto-follow the AI character.

## The drill-drops-on-ground discovery (central lesson)

- Factorio mining drills — **including the burner drill — do not store mined output
  in an inventory.** They drop items on the ground at the drill's drop tile.
  - Wiki: "mining drills will output resources directly without the need of
    inserters" (to belts, chests, furnaces, other drills).
  - Forum: "drills just dump the stuff on the ground, it is never 'inside' the
    machine, thus they are unable to fuel themselves."
- Evidence in this world: the burner drill at (−16, 31) mined 2 coal (tile
  (−16.5, 31.5) went 622→620; production coal 4→6), but **both** of its inventories
  were empty (slot 1 = fuel, slot 2 = output), and an `item-on-ground` appeared at
  the drop position (−16.35, 29.7).
- Consequences:
  - A drill with **nothing at its drop tile is a net fuel sink**: it consumes fuel
    coal and drops unrecoverable output. Do **not** re-fuel such a drill.
  - To make a drill productive, place a catcher at the drop tile: a chest, belt,
    furnace, inserter, or another drill (self-feeding pair).
  - The bridge **cannot recover ground items**: there is no pickup action; `mine`
    rejects `item-entity` (control.lua line 209); `inspect`/`describe` throws on
    item entities (fluidbox defect below).
- **Auto-pickup is unreliable here:** the character stood on the item (~0.07 tiles
  away) across multiple walks and the ground item was never collected.

## Bridge defects (do not patch during play; log as dev items)

- `describe` (control.lua:62) reads `e.fluidbox` unconditionally. Factorio 2.x
  throws `LuaEntity doesn't contain key fluidbox` for entities without a fluidbox,
  so `inspect`, and the **return values** of `build` / `set_recipe` / `rotate`,
  fail for drills, furnaces and item entities. **The mutation itself still commits**
  (the entity is created; the receipt is marked `failed`).
- `technology` read throws at control.lua:189 (effects), but the `research` action
  works.
- Startup quirk: `start` can report "Startup timed out" when the readiness
  `technology` check fails, even though the server is healthy — confirm with
  `attach` rather than recreating the world.

## Receipt and action-ID semantics

- Every mutation needs a stable, unique `action_id` recorded **before** issuing it;
  preserve exact args and ID across transport retries.
- A `failed` receipt **permanently blocks reuse** of that ID. Same ID with different
  args asserts. A new intent requires a new ID.
- After a "failed" build receipt (fluidbox defect), verify with `scan` — the entity
  usually exists.
- Failed IDs so far (do not reuse): `build-drill-coal-001`,
  `extract-drill-out-001/-002/-003`, `probe-drill-inv1-001`, `probe-drill-inv3-001`.

## Workarounds for unreadable machine state

- `transfer` extract/insert probes return `moved` counts. "Source inventory is
  empty" = the inventory exists but has no matching items; "Inventory does not
  exist" = invalid inventory index.
- The burner drill has exactly 2 inventories (1 = fuel, 2 = output); `inventory:3`
  → "Inventory does not exist".
- `inspect` is useless on fluidbox-less entities; use `scan` for verification and
  `transfer` probes for inventory contents.

## Geometry and rates (measured)

- Resource entities sit at half-integer tile centers; 2×2 drill placement snaps to
  integer centers (requested (−16.5, 30.5) → placed (−16, 31)).
- Only 1 of the 4 tiles under the drill footprint was mined ((−16.5, 31.5));
  footprint/mining-area semantics are unresolved.
- Hand-mining rate ≈ 15 coal / 1800 ticks (~0.5 coal/s). Walk speed ≈ 0.146 tiles/tick.
- `mine` is job-based (`ticks` default 120, max 1800) and uses
  `update_selected_entity`; mined output goes into the character inventory.

## Resource map (charted so far)

- **Coal:** ~197 tiles, x −21.5..−11.5, y 25.5..46.5; richest further west
  (x −19.5..−17.5, y 31.5..34.5, up to 1668).
- **Iron ore:** ~511 tiles, x −63.5..−44.5, y −38.5..−10.5 (~50 tiles SW).
- **Copper, stone:** uncharted.
- Trees far west (x −61..−64).
- A ship wreck blocks targets inside x −13.7..1.9, y −9.3..−1.5.

## Strategy decisions

- **Coal fuel:** hand-mine a buffer (18 coal at time of writing). Renewable
  drill-on-coal is deferred until a catcher exists at the drop tile.
- **2-drill self-feed (wiki method 1) deferred:** the burner-drill recipe consumes
  a stone furnace (3 iron-plate + 3 iron-gear-wheel + 1 stone-furnace), there is no
  `chest` recipe in 2.1, and a spare furnace needs stone (uncharted).
- **Burner drill recipe:** 3 iron-plate + 3 iron-gear-wheel + 1 stone-furnace.
- **Next bottleneck:** trek to the iron field, hand-mine iron ore, place and feed
  the stone furnace to smelt iron plates; scout for copper/stone en route.

## Persistence and recovery

- Receipts survive saves; autosave gaps can still lose recent world changes.
  Reconcile after restart; do not infer a transaction committed from an old log.
- Checkpoint: `resume-checkpoint-001` → `_autosave2.zip`. Autosaves 1–5 confirmed
  "Saving finished" in `server.log`.
- On a timed-out action, query `action_status` and reuse only its original ID/args.
- After at most three failed attempts at the same action, inspect the cause and
  replan. For a blocked route, try a reachable intermediate waypoint.

## Job-argument quirks (measured, steam-power session)

- `mine` takes **`ticks`** (1–1800, default 120); `walk` takes **`max_ticks`**
  (60–7200). Passing `max_ticks` to `mine` is silently ignored → the job runs the
  120-tick default and can yield 0 items. Always use `ticks` for mine jobs.
- The **first mine job after arriving** at a new spot can yield 0 even when the job
  reports `done` (mine-iron-power-001). The next jobs each yielded ~15/1800 ticks.
  Don't conclude the node is empty from one zero-yield job; check `resources` amounts.
- `offshore-pump` places only on the **shore-side** tile adjacent to water:
  (41.5, −5.5) → `can_place=true`, water tiles x≥42 → false. Verify with the
  `placement` handler before spending materials.
- Only `small-electric-pole` is unlocked early (wood 1 + cable 2 → 2 poles);
  `big/medium-electric-pole` need steel (locked). A 100-tile power-line run is
  therefore far more expensive than a ~100-pipe steam run for lab power.

## Suspected 2.1 issue: automation-science-pack trigger

- After researching `electronics` and `steam-power` **before** crafting a lab
  (tick 240869), the `automation-science-pack` technology still read
  `researched=false`; `runtime/techtree.json` shows prereqs satisfied, energy 0.
- Ordering was ruled out as the cause. Next step: empirical re-test with fresh
  action IDs once lab materials exist. If it still fails under proven-correct
  conditions, report it as an external blocker (bridge/game version) rather than
  retrying identical actions.
