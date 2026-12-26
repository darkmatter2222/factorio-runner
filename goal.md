# Play Factorio autonomously, launch rockets, and keep improving the factory

This is the complete startup and continuing-play prompt for `/goal forever goal.md`.
Factorio is installed through Steam and may be closed. Do the setup and play;
do not ask the user to open a world, start a server, run RCON commands, or steer the character.

## First turn and every restart

1. Read AGENTS.md and `.opencode/skills/factorio/SKILL.md`.
2. First try `python runner.py attach` to reuse a healthy existing world.
   If it is not running, call `ensure_world_running(open_steam=false)` or
   `python runner.py start`. Wait for readiness. An existing startup lock may belong
   to a live startup process; inspect that process rather than deleting the lock.
3. Once the server is ready, explicitly run `python runner.py watch` through the shell.
   This is the viewer command the user confirmed works. Opening the visible Steam game
   is part of this goal, not an optional extra. Do not rely solely on `start --watch`.
   If the user already has the correct world open and connected, reuse that viewer.
   Do not relaunch Steam every turn.
4. Read hello, observe and recall. If MCP is unavailable, use
   `python runner.py call hello`, `python runner.py call observe`, and
   `python runner.py recall`. The CLI can perform the entire run without MCP.
   Reconcile inventory, current job, modules, research and launches with saved intent.
5. Check the server log for a current viewer join (and any subsequent disconnect).
   A successful watch command only means the launch was requested; RCON connectivity
   does not prove that the graphical client joined. If join evidence is unavailable,
   report that uncertainty and diagnose the viewer, rather than claiming it is visible.
6. Once any existing character job has completed, survey the immediate area and issue
   a short useful walk, approximately 3–6 tiles, to a reachable position. Record the
   starting position, use a stable action ID, poll the job, and observe the ending
   position. Require actual coordinate displacement before reporting that movement works.
   A same-position walk or an accepted command is not sufficient. If blocked, inspect
   and choose another nearby route; do not teleport or reset the world.
7. Tell the user the AI character's current coordinates so they can locate it in the
   viewer. The human's character and camera are separate from the AI character.
   After the viewer joins, run `python runner.py follow --player darkmatter2222` to track
   the AI character for up to 24 hours. Do not repeat while already following. If the
   user exits follow mode, respect that choice until asked to follow again.
   Continue ordinary visible walking, mining and building as the factory progresses.
8. Store a short current objective, next action IDs, layout decisions and measurements.
   CLI memory writes use `python runner.py remember KEY --value JSON`.
   On a timed-out action, query action_status and reuse only its original ID/arguments.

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
