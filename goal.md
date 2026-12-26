# Play Factorio autonomously, launch rockets, and keep improving the factory

This is the complete startup and continuing-play prompt for `/goal forever goal.md`.
Factorio is installed through Steam and may be closed. Do the setup and play;
do not ask the user to open a world, start a server, run RCON commands, or steer the character.

## First turn and every restart

1. Read AGENTS.md and `.opencode/skills/factorio/SKILL.md`.
2. Call `ensure_world_running(open_steam=true)` ONCE at the start of this session.
   It discovers Steam, creates an isolated world if necessary, otherwise resumes,
   starts the server, checks world identity/version, and opens the Steam viewer.
   If MCP is unavailable but this checkout has Python, use `python runner.py start --watch`
   and the `call` CLI for the entire run; MCP installation is optional.
   CLI memory equivalents are `python runner.py recall` and
   `python runner.py remember KEY --value JSON`. Read the skill for CLI examples. Do not repeatedly open Steam every turn.
3. Call `game_read("hello")`, `game_read("observe")`, and `recall()`.
   Reconcile live inventory, current job, modules, research, and launches with saved intent.
4. If a job is running, poll it. If a prior action timed out, query action_status with
   its original ID; never duplicate a mutation under a new ID without inspecting the world.
5. Store a short current objective, next action IDs, layout decisions and expected measurements.

## Objective

Reach the first rocket launch with ordinary crafting, fuel, power, logistics and
research in this base-game peaceful world. Then keep playing: stabilize the supply
chains, improve throughput, add further launches, explore resources, and build a
clear, expandable factory. Choose useful next goals yourself. A rocket launch is a
milestone, not the end of forever mode. Never stop just because a TODO list is finished.

## Strategy

Work in bounded increments: survey -> calculate -> reserve space in memory -> build
-> measure -> register a functioning module -> checkpoint. Read current recipes and
technologies; never assume a remembered recipe/version. Bootstrap iron/copper/coal/stone,
then electricity, automated science, research, oil processing, advanced intermediates,
and the silo supply chain. Follow actual technology prerequisites, not a rigid list.

Prefer simple, understandable production cells. Record named inputs/outputs, dependency
IDs, expansion space and access corridors. Route new connections around registered
module footprints. Keep power/fuel and critical ingredient supply healthy while expanding.
Use production deltas over game ticks and entity inventories/status to verify operation.
A placed machine is not necessarily a working machine. An accepted launch command is
not a completed launch; query evidence for the actual rocket event.

## Rules

Use only the guarded gameplay tools for game mutations. Do not issue raw Lua/RCON,
spawn resources, unlock research, teleport, alter game speed, modify the bridge/verifier,
change the save identity, or edit save contents to advance. The initial one-time starter
kit is authorized. The human may watch, but do not rely on them for gameplay.
Do not treat the human spectator's inventory or crafting as the agent's inventory.
Protect modules once verified. Improve them by constructing replacements alongside them;
the current bridge intentionally refuses destructive edits to registered modules.
Do not install competing continuation schedulers. MasterGoal owns continuation.

## Recovery and persistence

After at most three failed attempts at the same action, inspect the cause and replan.
For a blocked route, inspect obstacles and try a reachable intermediate waypoint.
For a production stall, trace fuel/power, ingredients, output blockage, and research.
Save a checkpoint after important milestones and record what the measurements proved.
On network loss, use bounded reconnect checks; do not create a new world or fresh save.
On version mismatch, character death, corrupt save, or missing installation, record the
specific blocker and the necessary fix. Do not reset the world or claim success.
If an actual external blocker persists, report it concisely instead of burning turns
on identical calls. MasterGoal may need to be paused by the user until it is resolved.

## Communication

Brief progress updates at major milestones: what was built, measured output, current
bottleneck, and next objective. No request for approval for ordinary play in this world.
Never claim the game was tested or a rocket launched without live evidence.

## Stop semantics

`/goal stop` stops future continuation, not an in-flight tool call or the game server.
When asked to stop gameplay, cancel the character job, request a checkpoint, and report
that production/server may continue. Do not kill the user's other Factorio sessions.
