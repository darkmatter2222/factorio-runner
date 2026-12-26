# Launch rockets and keep improving the factory

Run this peaceful base-game world autonomously through `/goal forever goal.md`.
The Steam viewer must follow the AI character for the livestream. MasterGoal is the
only continuation loop. Make measured game progress, then choose the next useful task.

## Start once, resume intelligently

Read AGENTS.md and the Factorio skill once per fresh context. Run `python runner.py start`,
then explicitly `python runner.py watch`. This resumes/creates the isolated world and
confirms a connected spectator following the AI. Never repeat startup on every turn.
Read observe and recall; reconcile outstanding jobs/receipts before acting. Verify actual
movement with a short useful walk and changed coordinates. A camera connection is not
proof of rendered video. Keep playing with visible walking, mining and building.

## Action loop

Choose ONE measurable next objective. Prefer `game_step` (CLI: `python runner.py step`)
for actions: it waits for bounded walk/mine jobs and returns inventory/position together.
Use stable action IDs; persist intended ID/arguments before mutation. On timeout query
`action_status` and `job`; replay only identical ID/arguments. A running job is not failure.

Normally act within four targeted reads. Query `resources` once for charted patches;
query recipes by exact name, `query` substring or `product`. Do not conclude a recipe
is absent from a failed guessed name. Reuse observations until changed or contradicted.
Do not repeatedly reread source, debate known mechanics, or investigate working tools.
After three failures, use new evidence to replan or report a specific external blocker.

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
