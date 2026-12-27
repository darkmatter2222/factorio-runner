# Game mechanics and API audit

Reviewed against the official runtime API JSON identifying **Factorio 2.1.28**, retrieved
2026-12-26: https://lua-api.factorio.com/latest/runtime-api.json . The installed game
version remains pinned in runner.local.json. This record is a scoped audit, not a claim
that every page of the Factorio manual was read or that every mechanic has been tested.
The current whole-game objective is peaceful base-game rocket production.

| System | Official API reviewed | Controller consequence |
|---|---|---|
| Character actions | LuaControl inheritance, begin_crafting, crafting_queue, can_reach_entity | LuaEntity characters inherit controls; queued craft count can be partial; wait and verify inventory |
| Navigation | LuaSurface.request_path; on_script_path_request_finished | Asynchronous handle, missing path and busy retry must be distinguished; movement uses real walking state |
| Geometry | LuaEntityPrototype collision_box/tile dimensions; LuaFluidBoxPrototype; PipeConnectionDefinition | Read live snapped dimensions and cardinal port positions; never infer connectivity from sprites |
| Fluid systems | LuaEntity.fluids_count/get_fluid/fluidbox_neighbours | 2.1 storage access; actual network and fluid observations remain authoritative |
| Electricity | electric_network_id, electric_energy_source_prototype, pole supply/wire methods | Project pole coverage conservatively, then verify steam and working load on the live network |
| Recipes | LuaRecipe categories/ingredients/products | Use running categories, solid/fluid distinctions and actual yields; do not hardcode old recipe chains |
| Research | LuaTechnology prerequisites/prototype trigger; LuaForce.add_research | Compute live prerequisite frontier; trigger technology cannot be queued as science |
| Entity lookup | LuaGameScript.get_entity_by_unit_number restrictions | Retain references and recover unflagged buildings from receipts; no assumed global lookup |
| Launch | LuaEntity.launch_rocket; on_rocket_launched | Launch initiation is distinct from persisted launch-event evidence |

Official source definitions for boiler, engine and offshore pump were also inspected:
https://github.com/wube/factorio-data/blob/master/base/prototypes/entity/entities.lua .
That moving branch is an explanatory cross-check; projected layouts use live prototypes,
not copied dimensions or a presumed master-branch version.

## Checks added after the reported nonworking steam arrangement

- Read-only `layout` exposes actual rotated port geometry, flow, filter, connection category,
  collision bounds, snapped position, placement feasibility, and pole range.
- Every standalone construction cell preflights terrain and internal collisions.
- Steam-engine construction requires a complete projected source-to-load cell. Water and
  steam fluidboxes are separate graph nodes. Misaligned, incompatible, backwards and
  unsupported underground/linked connections are not certified as connected.
- Steam power completion requires actual steam, a working generator and working powered
  load on the same network, continuously observed for at least 120 game ticks. It does
  not establish long-term fuel sustainability or capacity margin.
- Generic work orders cannot construct entities, avoiding bypass of construction preflight.
  Legacy direct bridge clients remain primitive interfaces and must not run beside play.

## Remaining engine acceptance work

Projected geometry is conservative. Pole coverage checks entity centers (may reject a
valid edge-covered machine). Mirrored, linked and underground fluid routing are not solved.
Normal cardinal ports must be compared against a running engine, including all four
rotations, shorelines, machine recipe ports and both accepted and rejected connections.
A wrong or missing field must fail a cell, not silently authorize it.

The unowned character's trigger-research credit requires a live check; inventory success
alone is not trigger credit. Native player-related events documented as optional must not
be fabricated. A failure here blocks the affected progression until correctly resolved.

Required progression gates: bootstrap, sustained iron/copper/fuel, powered load, automated
science and actual unlock, oil extraction/refining with output drainage, advanced materials,
all required science, supplied silo and real launch; then save/restart and repeat. These
are **not yet all live passed**. Indexing rails, bots, circuits, combat or expansion mechanics
in the knowledge map does not implement those controllers. See playbooks/whole-game.md.

## Revision 8 interaction follow-up

LuaControl.reach_distance/resource_reach_distance and can_reach_entity are used to separate
an approach candidate from verified interaction reach. MineableProperties.products validates
the optional requested inventory target. The live failure demonstrated that a path endpoint
around 2.8 tiles from ore was not sufficient; path completion is no longer accepted as
interaction completion. Revision 8 emitted typed no-effect rejection only at the reach
guard; it is not inferred from arbitrary exception text. A second receipt check is required
before controller retry. Optional live mining canary and remaining limitations are documented
in STANDALONE_PLAYER.md and VALIDATION.md.


## Revision 11

The trigger path uses LuaEntity.associated_player while LuaControl.begin_crafting
runs on the AI character. LuaPlayer retains the cutscene. The bridge drops the
association on on_pre_player_left_game to avoid logging off the character with a
disconnecting viewer. Association is documented by the
[Factorio runtime API](https://lua-api.factorio.com/latest/classes/LuaEntity.html#associated_player).
The API does not promise that this grants credit for craft-item triggers. Verify
the live technology after crafting. Never synthesize events or modify research.

The shore survey uses LuaSurface.find_tiles_filtered, can_place_entity and
find_non_colliding_position. Only charted candidates are returned. These are
planning hints and normal build-distance and module checks still apply.
