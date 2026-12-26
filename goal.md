# Launch rockets and keep improving the factory

[factorio-player]

Run this peaceful base-game world autonomously through `/goal forever goal.md`.
The Steam viewer must follow the AI character for the livestream. MasterGoal is the
only continuation loop. Make measured game progress, then choose the next useful task.

## Start once, resume intelligently

Use the factorio player agent and load the Factorio skill once per fresh context. Call
`ensure_world_running(open_steam=true)`; it performs startup and the watch connection. This resumes/creates the isolated world and
confirms a connected spectator following the AI. Never repeat startup on every turn.
Read game_brief (CLI: `python runner.py brief`); reconcile outstanding jobs/receipts before acting. Verify actual
movement with a short useful walk and changed coordinates. A camera connection is not
proof of rendered video. Keep playing with visible walking, mining and building.

## Action loop

Choose ONE measurable next objective. Prefer typed game tools and `game_execute_order` with measured postconditions
for actions: it waits for bounded walk/mine/craft jobs and returns inventory/position together.
Use stable action IDs; persist intended ID/arguments before mutation. On timeout query
`action_status` and `job`; replay only identical ID/arguments. A running job is not failure.

Keep one compact work-order: objective, next action, expected result, retry budget and
fallback. Use observe.diagnostics to resolve known prerequisites. Read the relevant index
playbook instead of tool implementation source. A no_power lab needs electricity; that is
separate from a craft-item trigger. Read technology.trigger rather than infer its rules.

Normally act within four targeted reads. Query `resources` once for charted patches;
query recipes by exact name, `query` substring or `product`. Do not conclude a recipe
is absent from a failed guessed name. Reuse observations until changed or contradicted.
Do not repeatedly reread source, debate known mechanics, or investigate working tools.
After two targeted diagnostic checks without new evidence, defer the hypothesis and act
on a known independent prerequisite. One initial web search plus one follow-up may resolve
a specific unknown; use version-matched primary sources and record the decisive test.
Do not repeat disproven theories after compaction. If harness.stalled is true, switch from
investigation to a productive work order or report a concrete blocker. This is advisory;
never generate pointless movement just to clear it.

Bootstrap sustainable fuel, iron, copper and stone; then power, automated science,
oil, advanced materials and the silo, following live research prerequisites. Keep modest
buffers. Inspect drill `drop_position` and its receiver; use `pickup` for ground stacks.
Use inventory names returned by inspect. Route fuel/materials and verify output deltas.
Measure one production cycle before redesigning. Record compact module layouts, ports,
dependencies and expansion space. Register only working modules; expand beside them.

After each milestone, checkpoint and remember only current objective, next actions,
coordinates/IDs, measured result and blocker. Report brief progress. A rocket counts only
when `evidence` records the launch. Continue improving production and launching rockets.

## Boundaries

Use guarded gameplay tools. No raw Lua, resource spawning, research grants, AI teleport,
speed changes, save reset, or bridge/verifier edits to advance. Never use the spectator's
inventory. Protect registered modules and ordinary Steam saves. If installation/version,
bridge or save is broken, report the exact error; do not burn turns on identical retries.
When stopped, cancel the job and request a checkpoint; production/server may continue.
`/goal stop` stops future continuation, not an in-flight tool call or the server.
